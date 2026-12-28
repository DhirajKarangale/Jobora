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

# Progressive, ATS-safe spacing overrides (genuinely tighter than base 0.35in / 0.20in layout)
_LAYOUT_LEVELS = (
    {
        "name": "level_1_tight_margins",
        "geometry": (
            "\\geometry{\n"
            "    letterpaper,\n"
            "    left=0.29in,\n"
            "    right=0.29in,\n"
            "    top=0.17in,\n"
            "    bottom=0.15in,\n"
            "    headheight=0pt,\n"
            "    headsep=0pt\n"
            "}"
        ),
        "itemize_itemsep": "0.9pt",
        "itemize_topsep": "0.8pt",
        "skills_itemsep": "0.9pt",
        "skills_topsep": "0.8pt",
        "section_spacing": r"\titlespacing*{\section}{0pt}{3.2pt}{1.5pt}",
        "subsection_spacing": r"\titlespacing*{\subsection}{0pt}{2.0pt}{0.6pt}",
        "body_override": r"\linespread{0.97}\selectfont",
    },
    {
        "name": "level_2_compact_spacing",
        "geometry": (
            "\\geometry{\n"
            "    letterpaper,\n"
            "    left=0.26in,\n"
            "    right=0.26in,\n"
            "    top=0.15in,\n"
            "    bottom=0.14in,\n"
            "    headheight=0pt,\n"
            "    headsep=0pt\n"
            "}"
        ),
        "itemize_itemsep": "0.4pt",
        "itemize_topsep": "0.4pt",
        "skills_itemsep": "0.4pt",
        "skills_topsep": "0.4pt",
        "section_spacing": r"\titlespacing*{\section}{0pt}{2.2pt}{1.0pt}",
        "subsection_spacing": r"\titlespacing*{\subsection}{0pt}{1.4pt}{0.35pt}",
        "body_override": r"\fontsize{9.4}{10.7}\selectfont\linespread{0.95}\selectfont",
    },
    {
        "name": "level_3_ultra_compact_one_page",
        "geometry": (
            "\\geometry{\n"
            "    letterpaper,\n"
            "    left=0.23in,\n"
            "    right=0.23in,\n"
            "    top=0.14in,\n"
            "    bottom=0.13in,\n"
            "    headheight=0pt,\n"
            "    headsep=0pt\n"
            "}"
        ),
        "itemize_itemsep": "0.1pt",
        "itemize_topsep": "0.2pt",
        "skills_itemsep": "0.15pt",
        "skills_topsep": "0.2pt",
        "section_spacing": r"\titlespacing*{\section}{0pt}{1.5pt}{0.7pt}",
        "subsection_spacing": r"\titlespacing*{\subsection}{0pt}{1.0pt}{0.2pt}",
        "body_override": r"\fontsize{8.8}{10.0}\selectfont\linespread{0.92}\selectfont",
    },
)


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


def _replace_list_spacing(block: str, itemsep: str, topsep: str) -> str:
    block = re.sub(r"itemsep\s*=\s*(?:\\[A-Za-z]+|[-+]?\d*\.?\d+\s*[a-z]+)", f"itemsep={itemsep}", block)
    block = re.sub(r"topsep\s*=\s*(?:\\[A-Za-z]+|[-+]?\d*\.?\d+\s*[a-z]+)", f"topsep={topsep}", block)
    return block


def apply_layout_tightening(latex_source: str, level: int) -> str:
    """Apply deterministic spacing/margin adjustments without hiding or distorting text."""
    idx = max(0, min(level - 1, len(_LAYOUT_LEVELS) - 1))
    cfg = _LAYOUT_LEVELS[idx]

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
    2. When `verify_rules=True`, extracted PDF text must satisfy Resume_Creation_Rules.md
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
            # 2a. Try gentle layout tightening levels 1-2 first (zero tokens, keeps all keywords)
            if last_pages != 1 and allow_layout_override:
                for level in (1, 2):
                    if level > len(_LAYOUT_LEVELS):
                        continue
                    tightened = apply_layout_tightening(current_latex, level)
                    ok_l, cand_pdf_l, cand_pages_l, cand_err_l = _compile_once(
                        tightened, tmpdir, engine=engine, auto_install=auto_install
                    )
                    if not ok_l:
                        logger.warning("Layout tightening level %d failed to compile: %s", level, cand_err_l)
                        continue
                    adjustments.append(_LAYOUT_LEVELS[level - 1]["name"])
                    current_latex = tightened
                    last_pdf_path = cand_pdf_l
                    last_pages = cand_pages_l
                    if cand_pages_l == 1 and cand_pdf_l:
                        break

            # 2b. Free deterministic bullet/project condensation BEFORE spending LLM tokens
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
                    if cand_pages == 1 and cand_pdf:
                        break

            # 2c. Ultra-compact layout override level 3 (still zero tokens)
            if last_pages != 1 and allow_layout_override and len(_LAYOUT_LEVELS) >= 3:
                tightened_l3 = apply_layout_tightening(current_latex, 3)
                ok_l3, cand_pdf_l3, cand_pages_l3, cand_err_l3 = _compile_once(
                    tightened_l3, tmpdir, engine=engine, auto_install=auto_install
                )
                if ok_l3 and cand_pdf_l3:
                    adjustments.append(_LAYOUT_LEVELS[2]["name"])
                    current_latex = tightened_l3
                    last_pdf_path = cand_pdf_l3
                    last_pages = cand_pages_l3
                elif not ok_l3:
                    logger.warning("Layout tightening level 3 failed to compile: %s", cand_err_l3)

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
                "Generated PDF/LaTeX violated Resume_Creation_Rules.md (%d issue(s)): %s",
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
