import logging
import os
import re
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Iterable, List, Optional

import pytinytex
from pypdf import PdfReader

from llm import AllTokensExhaustedException
from shared.resume_models import PdfBuildResult
from agents.resume_optimization.rules_validator import validate_latex_against_rules, validate_pdf_against_rules

logger = logging.getLogger(__name__)

_DEFAULT_ENGINE = "lualatex"
_MAX_LLM_TIGHTEN_ROUNDS = 1
_MAX_RULE_REPAIR_ROUNDS = 1
_REQUIRED_TINYTEX_PACKAGES = (
    "tex-gyre",
    "lua-ul",
    "titlesec",
    "enumitem",
    "babel-english",
    "fontspec",
    "xcolor",
    "geometry",
    "hyperref",
    "luatexbase",
    "luaotfload",
)
_LOCK_FILE = Path.home() / ".pytinytex.install.lock"
_TINYTEX_THREAD_LOCK = threading.Lock()
_packages_verified = False
_COMPACT_BLOCK_RE = re.compile(
    r"\n?% JOBORA_COMPACT_START.*?% JOBORA_COMPACT_END\n?",
    flags=re.DOTALL,
)

from profile_store import load_profile_bundle

def _build_layout_levels():
    levels = []
    for lv in load_profile_bundle().resume_layout_rules.layout_tightening_levels:
        m = lv["margins"]
        geo = (
            "\\geometry{\n"
            "    letterpaper,\n"
            f"    left={m['left']},\n"
            f"    right={m['right']},\n"
            f"    top={m['top']},\n"
            f"    bottom={m['bottom']},\n"
            "    headheight=0pt,\n"
            "    headsep=0pt\n"
            "}"
        )
        levels.append({
            "name": lv["name"],
            "geometry": geo,
            "itemize_itemsep": lv["itemize_itemsep"],
            "itemize_topsep": lv["itemize_topsep"],
            "skills_itemsep": lv["skills_itemsep"],
            "skills_topsep": lv["skills_topsep"],
            "section_spacing": lv["section_spacing"],
            "subsection_spacing": lv["subsection_spacing"],
            "body_override": lv["body_override"],
        })
    return tuple(levels)


# Progressive, ATS-safe spacing overrides loaded from profile/rules/resume_layout_rules.json
_LAYOUT_LEVELS = _build_layout_levels()


def _acquire_install_lock(timeout_s: float = 300.0) -> Optional[int]:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            fd = os.open(str(_LOCK_FILE), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode("ascii", "ignore"))
            return fd
        except FileExistsError:
            # Break stale locks older than 15 minutes
            try:
                if time.time() - _LOCK_FILE.stat().st_mtime > 900:
                    _LOCK_FILE.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            time.sleep(1.0)
    return None


def _release_install_lock(fd: Optional[int]) -> None:
    if fd is not None:
        try:
            os.close(fd)
        except OSError:
            pass
    try:
        _LOCK_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def _ensure_required_packages() -> None:
    """Ensure font and LuaLaTeX packages not caught by .sty-only auto-install are present."""
    global _packages_verified
    if _packages_verified:
        return
    try:
        raw = pytinytex.list_installed()
        installed = {
            item["name"] if isinstance(item, dict) else str(item)
            for item in raw
        }
        missing = [pkg for pkg in _REQUIRED_TINYTEX_PACKAGES if pkg not in installed]
        for pkg in missing:
            logger.info("Installing required TinyTeX package: %s", pkg)
            pytinytex.install(pkg)
        _packages_verified = True
    except Exception as err:
        logger.warning("Could not pre-verify TinyTeX packages: %s", err)


def ensure_tinytex_ready(auto_download: bool = True) -> None:
    """Ensure TinyTeX and required LuaLaTeX font/layout packages are installed."""
    with _TINYTEX_THREAD_LOCK:
        try:
            pytinytex.ensure_tinytex_installed()
            if auto_download:
                _ensure_required_packages()
            return
        except Exception:
            if not auto_download:
                raise

        lock_fd = _acquire_install_lock()
        try:
            # Re-check in case another worker finished installing while waiting
            try:
                pytinytex.clear_path_cache()
                pytinytex.ensure_tinytex_installed()
                _ensure_required_packages()
                return
            except Exception:
                pass

            with tempfile.TemporaryDirectory() as download_dir:
                try:
                    logger.info("Downloading TinyTeX (latest, variation=1) via PyTinyTeX...")
                    pytinytex.download_tinytex(
                        version="latest",
                        variation=1,
                        download_folder=download_dir,
                    )
                except RuntimeError as err:
                    if "platform" not in str(err).lower():
                        raise
                    # PyTinyTeX 0.5.1 expects .zip on Windows; latest variation=1 moved to .exe,
                    # while latest variation=2 still ships as a full TeX Live .zip matching remote tlmgr.
                    logger.warning(
                        "Latest TinyTeX variation=1 asset incompatible with PyTinyTeX downloader (%s); "
                        "falling back to latest variation=2 zip.",
                        err,
                    )
                    pytinytex.download_tinytex(
                        version="latest",
                        variation=2,
                        download_folder=download_dir,
                    )

            pytinytex.clear_path_cache()
            pytinytex.ensure_tinytex_installed()
            _ensure_required_packages()
        finally:
            _release_install_lock(lock_fd)


def get_pdf_page_count(pdf_path: str) -> int:
    reader = PdfReader(pdf_path)
    return len(reader.pages)


def measure_pdf_vertical_fill(pdf_path: str) -> tuple[Optional[float], Optional[float]]:
    """Return (fill_pct, bottom_gap_inches) for page 1 of a rendered PDF."""
    try:
        reader = PdfReader(pdf_path)
        if not reader.pages:
            return None, None
        pg = reader.pages[0]
        height = float(pg.mediabox.height)
        if height <= 0:
            return None, None
        ys: List[float] = []

        def _visitor(text: str, _cm, tm, _fd, _fs) -> None:
            if text and text.strip():
                ys.append(float(tm[5]))

        pg.extract_text(visitor_text=_visitor)
        if not ys:
            return None, None
        top_y = max(ys)
        bot_y = min(ys)
        fill_pct = round(max(0.0, min(100.0, ((top_y - bot_y) / height) * 100.0)), 1)
        bottom_gap_in = round(max(0.0, bot_y / 72.0), 2)
        return fill_pct, bottom_gap_in
    except Exception:
        return None, None


def strip_layout_tightening(latex_source: str) -> str:
    """Restore canonical master_template.tex default margins/spacing by stripping compact overrides."""
    from agents.resume_optimization.template import load_master_resume_template

    updated = _COMPACT_BLOCK_RE.sub("\n", latex_source)
    try:
        master_src = load_master_resume_template()
        m_begin = master_src.find(r"\begin{document}")
        u_begin = updated.find(r"\begin{document}")
        if m_begin != -1 and u_begin != -1:
            master_pre = master_src[:m_begin]
            u_pre = updated[:u_begin]
            # Preserve tailored pdftitle/pdfauthor from updated preamble
            pt_m = re.search(r"pdftitle=\{[^}]*\}", u_pre)
            pa_m = re.search(r"pdfauthor=\{[^}]*\}", u_pre)
            restored_pre = master_pre
            if pt_m:
                restored_pre = re.sub(r"pdftitle=\{[^}]*\}", lambda _: pt_m.group(0), restored_pre, count=1)
            if pa_m:
                restored_pre = re.sub(r"pdfauthor=\{[^}]*\}", lambda _: pa_m.group(0), restored_pre, count=1)
            updated = restored_pre + updated[u_begin:]
    except Exception:
        pass
    return updated


def _replace_list_spacing(block: str, itemsep: str, topsep: str) -> str:
    block = re.sub(r"itemsep\s*=\s*(?:\\[A-Za-z]+|[-+]?\d*\.?\d+\s*[a-z]+)", f"itemsep={itemsep}", block)
    block = re.sub(r"topsep\s*=\s*(?:\\[A-Za-z]+|[-+]?\d*\.?\d+\s*[a-z]+)", f"topsep={topsep}", block)
    return block


def apply_layout_tightening(latex_source: str, level: int) -> str:
    """Apply deterministic spacing/margin adjustments without hiding or distorting text."""
    levels = _build_layout_levels()
    idx = max(0, min(level - 1, len(levels) - 1))
    cfg = levels[idx]

    updated = _COMPACT_BLOCK_RE.sub("\n", latex_source)

    # Replace \geometry{...} block if present
    updated = re.sub(
        r"\\geometry\s*\{[^}]*\}",
        lambda _: cfg["geometry"],
        updated,
        count=1,
        flags=re.DOTALL,
    )

    # Tighten itemize and skillslist spacing
    updated = re.sub(
        r"\\setlist\[itemize\]\s*\{[^}]*\}",
        lambda m: _replace_list_spacing(m.group(0), cfg["itemize_itemsep"], cfg["itemize_topsep"]),
        updated,
        count=1,
        flags=re.DOTALL,
    )
    updated = re.sub(
        r"\\setlist\[skillslist\]\s*\{[^}]*\}",
        lambda m: _replace_list_spacing(m.group(0), cfg["skills_itemsep"], cfg["skills_topsep"]),
        updated,
        count=1,
        flags=re.DOTALL,
    )

    # Tighten \titlespacing*{\section} and \titlespacing*{\subsection}
    updated = re.sub(
        r"\\titlespacing\*\{\\section\}\{[^}]*\}\{[^}]*\}\{[^}]*\}",
        lambda _: cfg["section_spacing"],
        updated,
        count=1,
    )
    updated = re.sub(
        r"\\titlespacing\*\{\\subsection\}\{[^}]*\}\{[^}]*\}\{[^}]*\}",
        lambda _: cfg["subsection_spacing"],
        updated,
        count=1,
    )

    # Inject compact body override right after \begin{document}
    marker = r"\begin{document}"
    pos = updated.find(marker)
    if pos != -1:
        compact_block = (
            "\n% JOBORA_COMPACT_START\n"
            f"{cfg['body_override']}\n"
            "% JOBORA_COMPACT_END\n"
        )
        updated = updated[: pos + len(marker)] + compact_block + updated[pos + len(marker) :]

    return updated


def _compile_once(
    latex_source: str,
    tmpdir: str,
    engine: str,
    auto_install: bool,
) -> tuple[bool, Optional[str], int, str]:
    tex_path = os.path.join(tmpdir, "resume.tex")
    with open(tex_path, "w", encoding="utf-8") as f:
        f.write(latex_source)

    compile_res = pytinytex.compile(
        tex_path,
        engine=engine,
        output_dir=tmpdir,
        num_runs=1,
        auto_install=auto_install,
        max_install_attempts=5,
        extra_args=["-interaction=nonstopmode", "-halt-on-error"],
    )

    if not compile_res.success or not compile_res.pdf_path or not os.path.exists(compile_res.pdf_path):
        err_lines = [f"{e.message} (line {e.line})" if e.line else e.message for e in compile_res.errors[:5]]
        err_msg = "; ".join(err_lines) or (compile_res.output[-600:] if compile_res.output else "Unknown LaTeX error.")
        return False, None, 0, err_msg

    page_count = get_pdf_page_count(compile_res.pdf_path)
    return True, compile_res.pdf_path, page_count, ""


def _write_bytes_atomic(target_path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(target_path)), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".resume_", suffix=".tmp", dir=os.path.dirname(os.path.abspath(target_path)))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp_path, target_path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def compile_latex_to_pdf(
    latex_source: str,
    output_pdf_path: Optional[str] = None,
    engine: str = _DEFAULT_ENGINE,
    auto_install: bool = True,
    llm_tighten_fn: Optional[Callable[[str, int], str]] = None,
    allow_layout_override: bool = True,
    reference_latex: str = "",
    verify_rules: bool = True,
    llm_repair_fn: Optional[Callable[[str, List[str]], str]] = None,
    allowed_urls: Optional[Iterable[str]] = None,
    deterministic_condense_fn: Optional[Callable[[str], Optional[str]]] = None,
) -> PdfBuildResult:
    """Compile LaTeX source to PDF via PyTinyTeX and enforce:
    1. Strictly 1-page output (layout locked by default; condenses wording via `llm_tighten_fn`).
    2. When `verify_rules=True`, extracted PDF text must satisfy `profile/rules/resume_creation_rules.md`
       (auto-corrected via `llm_repair_fn` + recompiled when violated).
    """
    if not latex_source or not latex_source.strip():
        return PdfBuildResult(success=False, error="Empty LaTeX source provided.")

    try:
        ensure_tinytex_ready(auto_download=auto_install)
    except Exception as err:
        return PdfBuildResult(success=False, latex_source=latex_source, error=f"TinyTeX unavailable: {err}")

    adjustments: List[str] = []
    current_latex = latex_source
    repair_rounds_used = 0

    def _finalize(
        pdf_path: str,
        page_count: int,
        final_latex: str,
        ok: bool,
        err: Optional[str] = None,
        rule_violations: Optional[List[str]] = None,
    ) -> PdfBuildResult:
        pdf_bytes = Path(pdf_path).read_bytes() if pdf_path and os.path.exists(pdf_path) else None
        saved_path = None
        if ok and output_pdf_path and pdf_bytes:
            _write_bytes_atomic(output_pdf_path, pdf_bytes)
            saved_path = os.path.abspath(output_pdf_path)
        return PdfBuildResult(
            success=ok,
            pdf_bytes=pdf_bytes,
            pdf_path=saved_path,
            page_count=page_count,
            latex_source=final_latex,
            layout_adjustments=adjustments,
            rule_violations=list(rule_violations or []),
            error=err,
        )

    def _try_repair(tex: str, violations: List[str]) -> Optional[str]:
        nonlocal repair_rounds_used
        if llm_repair_fn is None or repair_rounds_used >= _MAX_RULE_REPAIR_ROUNDS:
            return None
        repair_rounds_used += 1
        logger.info(
            "Running LLM rule repair round %d/%d for %d violation(s).",
            repair_rounds_used,
            _MAX_RULE_REPAIR_ROUNDS,
            len(violations),
        )
        try:
            repaired = llm_repair_fn(tex, violations)
        except AllTokensExhaustedException:
            raise
        except Exception as repair_err:
            logger.warning("LLM rule repair round %d failed: %s", repair_rounds_used, repair_err)
            return None
        adjustments.append(f"llm_rules_repair_round_{repair_rounds_used}")
        return repaired

    with tempfile.TemporaryDirectory(prefix="jobora_latex_") as tmpdir:
        # Step 1: Compile with the EXACT original template formatting (with optional compile-error repair)
        ok, pdf_path, pages, err = _compile_once(current_latex, tmpdir, engine=engine, auto_install=auto_install)
        while not ok:
            repaired = _try_repair(current_latex, [f"LuaLaTeX compilation error: {err}"])
            if not repaired:
                return PdfBuildResult(
                    success=False,
                    latex_source=current_latex,
                    layout_adjustments=adjustments,
                    rule_violations=[err],
                    error=err,
                )
            current_latex = repaired
            ok, pdf_path, pages, err = _compile_once(current_latex, tmpdir, engine=engine, auto_install=auto_install)

        last_pdf_path = pdf_path
        last_pages = pages

        # Step 2: Ensure 1-page fit (FREE deterministic layout/condense FIRST, LLM LAST) AND PDF/LaTeX rule compliance
        while True:
            # 2a. Try gentle layout tightening levels 1..N-1 first (zero tokens, preserves ALL verified content)
            live_levels = _build_layout_levels()
            ultra_idx = len(live_levels)  # 1-indexed last resort ultra-compact level
            if last_pages != 1 and allow_layout_override:
                for level in range(1, max(2, ultra_idx)):
                    if level > len(live_levels):
                        continue
                    tightened = apply_layout_tightening(current_latex, level)
                    ok_l, cand_pdf_l, cand_pages_l, cand_err_l = _compile_once(
                        tightened, tmpdir, engine=engine, auto_install=auto_install
                    )
                    if not ok_l:
                        logger.warning("Layout tightening level %d failed to compile: %s", level, cand_err_l)
                        continue
                    adjustments.append(live_levels[level - 1]["name"])
                    current_latex = tightened
                    last_pdf_path = cand_pdf_l
                    last_pages = cand_pages_l
                    if cand_pages_l == 1 and cand_pdf_l:
                        break

            # 2b. Free deterministic bullet/project condensation BEFORE spending LLM tokens
            condensed_any = False
            if last_pages != 1 and deterministic_condense_fn is not None:
                for d_rnd in range(1, 7):
                    try:
                        det_condensed = deterministic_condense_fn(current_latex)
                    except Exception as det_err:
                        logger.warning("Deterministic 1-page condense round %d failed: %s", d_rnd, det_err)
                        break
                    if not det_condensed or det_condensed == current_latex:
                        break
                    ok, cand_pdf, cand_pages, cand_err = _compile_once(
                        det_condensed, tmpdir, engine=engine, auto_install=auto_install
                    )
                    if not ok:
                        logger.warning("Deterministic condensed LaTeX round %d failed to compile: %s", d_rnd, cand_err)
                        break
                    adjustments.append(f"deterministic_condense_round_{d_rnd}")
                    current_latex = det_condensed
                    last_pdf_path = cand_pdf
                    last_pages = cand_pages
                    condensed_any = True
                    if cand_pages == 1 and cand_pdf:
                        break

            # 2c. Ultra-compact layout override (last zero-token layout level)
            if last_pages != 1 and allow_layout_override and len(live_levels) >= 3:
                tightened_last = apply_layout_tightening(current_latex, ultra_idx)
                ok_last, cand_pdf_last, cand_pages_last, cand_err_last = _compile_once(
                    tightened_last, tmpdir, engine=engine, auto_install=auto_install
                )
                if ok_last and cand_pdf_last:
                    adjustments.append(live_levels[ultra_idx - 1]["name"])
                    current_latex = tightened_last
                    last_pdf_path = cand_pdf_last
                    last_pages = cand_pages_last
                elif not ok_last:
                    logger.warning("Layout tightening level %d failed to compile: %s", ultra_idx, cand_err_last)

            # 2c-relax. Always relax back up to the MOST SPACIOUS readable layout (default -> L1 -> L2 -> L3)
            # that STILL fits strictly on 1 page, eliminating dead bottom whitespace!
            if condensed_any and last_pages == 1 and last_pdf_path and allow_layout_override:
                relax_candidates: List[tuple[str, str]] = [("relaxed_to_default", strip_layout_tightening(current_latex))]
                for r_lvl in range(1, ultra_idx):
                    relax_candidates.append((f"relaxed_to_{live_levels[r_lvl - 1]['name']}", apply_layout_tightening(current_latex, r_lvl)))
                for r_label, r_tex in relax_candidates:
                    if r_tex == current_latex:
                        continue
                    ok_r, pdf_r, pages_r, _err_r = _compile_once(
                        r_tex, tmpdir, engine=engine, auto_install=auto_install
                    )
                    if ok_r and pdf_r and pages_r == 1:
                        adjustments.append(r_label)
                        current_latex = r_tex
                        last_pdf_path = pdf_r
                        last_pages = pages_r
                        break

            # 2d. Last resort: at most 1 LLM wording-condense pass
            if last_pages != 1 and llm_tighten_fn is not None:
                llm_base_latex = current_latex
                for rnd in range(1, _MAX_LLM_TIGHTEN_ROUNDS + 1):
                    logger.info(
                        "Resume is %d pages after deterministic passes; condensing wording round %d.",
                        last_pages,
                        rnd,
                    )
                    try:
                        condensed_latex = llm_tighten_fn(llm_base_latex, last_pages)
                    except AllTokensExhaustedException:
                        raise
                    except Exception as llm_err:
                        logger.warning("LLM one-page wording condense round %d failed: %s", rnd, llm_err)
                        break

                    ok, cand_pdf, cand_pages, cand_err = _compile_once(
                        condensed_latex, tmpdir, engine=engine, auto_install=auto_install
                    )
                    if not ok:
                        logger.warning("Condensed LaTeX round %d failed to compile: %s", rnd, cand_err)
                        continue

                    adjustments.append(f"llm_content_condense_round_{rnd}")
                    llm_base_latex = condensed_latex
                    current_latex = condensed_latex
                    last_pdf_path = cand_pdf
                    last_pages = cand_pages
                    if cand_pages == 1 and cand_pdf:
                        break

            if last_pages != 1 or not last_pdf_path:
                err_msg = f"Resume still exceeds one page ({last_pages} pages) with original template format."
                return _finalize(
                    last_pdf_path or "",
                    last_pages,
                    current_latex,
                    ok=False,
                    err=err_msg,
                    rule_violations=[err_msg],
                )

            if not verify_rules:
                return _finalize(last_pdf_path, last_pages, current_latex, ok=True)

            # Verify BOTH final LaTeX rules (structure, pdftitle, lengths, macros) AND extracted PDF text
            pdf_ok, pdf_violations, verified_pages, _ = validate_pdf_against_rules(
                last_pdf_path,
                reference_latex=reference_latex or current_latex,
            )
            latex_ok, latex_violations = validate_latex_against_rules(
                current_latex,
                reference_latex=reference_latex or current_latex,
                allowed_urls=allowed_urls,
            )
            combined_violations = list(dict.fromkeys(list(pdf_violations) + list(latex_violations)))
            if pdf_ok and latex_ok and verified_pages == 1:
                return _finalize(last_pdf_path, verified_pages, current_latex, ok=True)

            logger.warning(
                "Generated PDF/LaTeX violated resume_creation_rules.md (%d issue(s)): %s",
                len(combined_violations),
                "; ".join(combined_violations[:6]),
            )
            repaired = _try_repair(current_latex, combined_violations)
            if not repaired:
                return _finalize(
                    last_pdf_path,
                    verified_pages,
                    current_latex,
                    ok=False,
                    err=f"PDF/LaTeX rule verification failed: {'; '.join(combined_violations[:5])}",
                    rule_violations=combined_violations,
                )

            ok, cand_pdf, cand_pages, cand_err = _compile_once(
                repaired, tmpdir, engine=engine, auto_install=auto_install
            )
            if not ok:
                logger.warning("Repaired LaTeX failed to compile: %s", cand_err)
                current_latex = repaired
                repaired2 = _try_repair(current_latex, [f"LuaLaTeX compilation error: {cand_err}"])
                if not repaired2:
                    return PdfBuildResult(
                        success=False,
                        latex_source=current_latex,
                        layout_adjustments=adjustments,
                        rule_violations=combined_violations + [cand_err],
                        error=f"Repaired LaTeX failed to compile: {cand_err}",
                    )
                ok2, cand_pdf2, cand_pages2, cand_err2 = _compile_once(
                    repaired2, tmpdir, engine=engine, auto_install=auto_install
                )
                if not ok2 or not cand_pdf2:
                    return PdfBuildResult(
                        success=False,
                        latex_source=repaired2,
                        layout_adjustments=adjustments,
                        rule_violations=combined_violations + [cand_err2],
                        error=f"Repaired LaTeX failed to compile: {cand_err2}",
                    )
                current_latex = repaired2
                last_pdf_path = cand_pdf2
                last_pages = cand_pages2
            else:
                current_latex = repaired
                last_pdf_path = cand_pdf
                last_pages = cand_pages
