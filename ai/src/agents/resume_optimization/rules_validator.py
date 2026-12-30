import os
import re
from pathlib import Path
from typing import Iterable, List, Optional, Set, Tuple, Union

from pypdf import PdfReader

from profile_store import get_master_resume_template_path, get_rules_dir, load_profile_bundle

RESUME_RULES_PATH = str(get_rules_dir() / "resume_creation_rules.md")

def get_required_section_order() -> Tuple[str, ...]:
    return tuple(load_profile_bundle().resume_layout_rules.required_section_order)


def get_forbidden_visible_chars() -> Set[str]:
    return set(load_profile_bundle().resume_layout_rules.safety.forbidden_visible_chars)


def get_forbidden_macros() -> Tuple[str, ...]:
    return tuple(load_profile_bundle().resume_layout_rules.safety.forbidden_macros)


REQUIRED_SECTION_ORDER: Tuple[str, ...] = get_required_section_order()
FORBIDDEN_VISIBLE_CHARS: Set[str] = get_forbidden_visible_chars()
FORBIDDEN_MACROS: Tuple[str, ...] = get_forbidden_macros()

_RAW_LATEX_LEAK_RE = re.compile(
    r"\\(?:textbf|emph|underLine|underline|href|section|subsection|begin|end|item|noindent|"
    r"vspace|hspace|fontsize|selectfont|normalfont|small|huge|bfseries|titlerule|par|"
    r"textless|textgreater|textbar|textquotedbl|textbackslash|textasciitilde|textasciicircum|"
    r"textunderscore|textbullet|mbox|pagestyle|raggedright|raggedbottom)\b"
)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

_RULES_CACHE: dict = {"path": None, "sig": None, "content": ""}


def load_resume_creation_rules(rules_path: Optional[str] = None) -> str:
    """Dynamically load `profile/rules/resume_creation_rules.md` verbatim (path + mtime_ns + size cached)."""
    default_target = str(get_rules_dir() / "resume_creation_rules.md")
    target = os.path.abspath(rules_path or default_target)
    if not os.path.isfile(target):
        raise FileNotFoundError(f"Resume creation rules file not found at: {target}")
    st = os.stat(target)
    sig = (st.st_mtime_ns, st.st_size)
    if rules_path is None and _RULES_CACHE["path"] == target and _RULES_CACHE["sig"] == sig and _RULES_CACHE["content"]:
        return _RULES_CACHE["content"]
    with open(target, "r", encoding="utf-8") as f:
        content = f.read().strip()
    if not content:
        raise ValueError(f"Resume creation rules file is empty: {target}")
    if rules_path is None:
        _RULES_CACHE["path"] = target
        _RULES_CACHE["sig"] = sig
        _RULES_CACHE["content"] = content
    return content


def _strip_latex_comments(text: str) -> str:
    lines: List[str] = []
    for line in (text or "").splitlines():
        if line.lstrip().startswith("%"):
            continue
        lines.append(re.sub(r"(?<!\\)%.*$", "", line))
    return "\n".join(lines)


def _check_balanced_braces(text: str) -> bool:
    code = _strip_latex_comments(text)
    depth = 0
    i = 0
    n = len(code)
    while i < n:
        ch = code[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def _check_balanced_environments(text: str) -> List[str]:
    code = _strip_latex_comments(text)
    stack: List[str] = []
    for m in re.finditer(r"\\(begin|end)\{([^}]+)\}", code):
        kind, env = m.group(1), m.group(2).strip()
        if kind == "begin":
            stack.append(env)
        else:
            if not stack or stack[-1] != env:
                return [
                    f"Mismatched \\end{{{env}}} (expected \\end{{{stack[-1]}}})."
                    if stack
                    else f"Unexpected \\end{{{env}}}."
                ]
            stack.pop()
    if stack:
        return [f"Unclosed LaTeX environment(s): {', '.join(stack)}."]
    return []


def _read_braced(text: str, start: int) -> Tuple[str, int]:
    depth = 0
    i = start
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1 : i], i + 1
        i += 1
    return text[start + 1 :], n


def latex_fragment_to_visible_text(latex_frag: str) -> str:
    """Convert a LaTeX body fragment into the exact visible text while keeping forbidden literals intact."""
    s = _strip_latex_comments(latex_frag or "")
    out: List[str] = []
    i = 0
    n = len(s)
    keep_arg1 = {"textbf", "emph", "underline", "underLine", "mbox", "texttt", "text"}
    drop_arg1 = {"vspace", "hspace", "fontsize", "color", "setlist", "setlength"}
    while i < n:
        ch = s[i]
        if ch == "\\":
            if i + 1 < n and s[i + 1] in ("&", "%"):
                out.append(s[i + 1])
                i += 2
                continue
            if i + 1 < n and s[i + 1] in ("$", "#", "_", "{", "}"):
                # Escaped forbidden visible chars remain visible in the PDF!
                out.append(s[i + 1])
                i += 2
                continue
            if i + 1 < n and s[i + 1] == "\\":
                out.append(" ")
                i += 2
                continue
            m = re.match(r"\\([a-zA-Z]+)\*?", s[i:])
            if m:
                cmd = m.group(1)
                j = i + m.end()
                if j < n and s[j] == "[":
                    cb = s.find("]", j)
                    if cb != -1:
                        j = cb + 1
                if cmd == "href" and j < n and s[j] == "{":
                    _, after_url = _read_braced(s, j)
                    if after_url < n and s[after_url] == "{":
                        lbl, end = _read_braced(s, after_url)
                        out.append(latex_fragment_to_visible_text(lbl))
                        i = end
                        continue
                    i = after_url
                    continue
                if cmd in keep_arg1 and j < n and s[j] == "{":
                    inner, end = _read_braced(s, j)
                    out.append(latex_fragment_to_visible_text(inner))
                    i = end
                    continue
                if cmd in drop_arg1:
                    k = j
                    while k < n and s[k] == "{":
                        _, k = _read_braced(s, k)
                        if cmd != "fontsize":
                            break
                    out.append(" ")
                    i = k
                    continue
                if cmd in ("section", "subsection") and j < n and s[j] == "{":
                    inner, end = _read_braced(s, j)
                    out.append(" " + latex_fragment_to_visible_text(inner) + " ")
                    i = end
                    continue
                if cmd in ("begin", "end") and j < n and s[j] == "{":
                    _, end = _read_braced(s, j)
                    out.append(" ")
                    i = end
                    continue
                if cmd in (
                    "textless", "textgreater", "textbar", "textquotedbl",
                    "textbackslash", "textasciitilde", "textasciicircum", "textunderscore",
                ):
                    out.append("\\" + cmd)
                    i = j
                    continue
                if cmd in (
                    "par", "hfill", "noindent", "normalfont", "small", "normalsize",
                    "large", "huge", "bfseries", "selectfont", "centering", "item",
                    "textbullet",
                ):
                    out.append(" ")
                    i = j
                    continue
                out.append(" ")
                i = j
                continue
        if ch in ("{", "}"):
            out.append(" ")
            i += 1
            continue
        out.append(ch)
        i += 1
    return re.sub(r"\s+", " ", "".join(out)).strip()


def validate_visible_text(
    text: str,
    context: str,
    *,
    allow_email_at: bool = False,
    allow_bullet_glyph: bool = False,
    allow_pipe: bool = False,
) -> List[str]:
    """Check visible resume text against `profile/rules/resume_creation_rules.md` character constraints."""
    issues: List[str] = []
    if not text:
        return issues

    scrubbed = _EMAIL_RE.sub(" ", text) if allow_email_at else text

    forb_chars = get_forbidden_visible_chars()
    forbidden_set = forb_chars - {"|"} if allow_pipe else forb_chars
    bad_chars = sorted({ch for ch in scrubbed if ch in forbidden_set})
    if bad_chars:
        issues.append(f"{context}: contains forbidden character(s) {bad_chars}.")

    if "@" in scrubbed:
        issues.append(f"{context}: '@' is only allowed inside the contact email address.")

    bad_non_ascii = sorted({
        ch
        for ch in scrubbed
        if ord(ch) > 127 and not (allow_bullet_glyph and ch == "\u2022")
    })
    if bad_non_ascii:
        formatted = [f"{ch!r}(U+{ord(ch):04X})" for ch in bad_non_ascii[:8]]
        issues.append(f"{context}: contains forbidden non-ASCII/Unicode character(s) {formatted}.")

    if "**" in scrubbed or re.search(r"(^|\s)#\s", scrubbed):
        issues.append(f"{context}: contains Markdown syntax.")

    return issues


def extract_href_urls(latex_source: str) -> List[str]:
    code = _strip_latex_comments(latex_source or "")
    return [m.group(1).strip() for m in re.finditer(r"\\href\{([^}]+)\}", code)]


def _extract_section_bounds(body: str) -> Tuple[List[str], dict]:
    sec_re = re.compile(r"^\\section\{([^}]+)\}\s*$", re.MULTILINE)
    matches = list(sec_re.finditer(body))
    order: List[str] = []
    bounds: dict = {}
    for idx, m in enumerate(matches):
        name = m.group(1).strip().upper()
        order.append(name)
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
        bounds[name] = (m.start(), end, m.group(0).strip())
    return order, bounds


def _extract_list_items(block: str) -> List[str]:
    m = re.search(r"\\begin\{(?:itemize|skillslist)\}(.*?)\\end\{(?:itemize|skillslist)\}", block, flags=re.DOTALL)
    if not m:
        return []
    parts = re.split(r"^\s*\\item\s+", m.group(1), flags=re.MULTILINE)
    return [p.strip() for p in parts[1:] if p.strip()]


def _validate_summary_text(sum_vis: str, label: str) -> List[str]:
    """Validate mandatory 'Summary: ' prefix, trailing period, A8 max length, and character rules."""
    max_len = load_profile_bundle().resume_layout_rules.bounds.summary_max_chars
    issues: List[str] = []
    if not sum_vis.startswith("Summary: "):
        issues.append(f"{label} must start with 'Summary: '.")
    if not sum_vis.endswith("."):
        issues.append(f"{label} must end with a period.")
    if len(sum_vis) > max_len:
        issues.append(f"{label} exceeds {max_len} visible chars ({len(sum_vis)}).")
    issues.extend(validate_visible_text(sum_vis, label))
    return issues


def extract_formatting_skeleton(latex_source: str) -> str:
    """Normalize a LaTeX document preamble for exact formatting parity against `master_template.tex`."""
    pre = (latex_source or "").replace("\r\n", "\n").replace("\r", "\n").split(r"\begin{document}")[0]
    pre = re.sub(r"pdftitle=\{[^}]*\}", "pdftitle={}", pre)
    pre = re.sub(r"pdfauthor=\{[^}]*\}", "pdfauthor={}", pre)
    pre = re.sub(r"^%.*$", "", pre, flags=re.MULTILINE)
    return re.sub(r"\s+", " ", pre).strip()


def _has_required_margins(preamble: str, *, allow_layout_override: bool = False) -> bool:
    if allow_layout_override and r"\geometry" in preamble:
        return True
    dl = load_profile_bundle().resume_layout_rules.default_lengths or {}
    mx = dl.get("PageMarginX", "0.35in")
    my = dl.get("PageMarginY", "0.2in")
    literal_ok = all(
        m in preamble
        for m in (f"left={mx}", f"right={mx}", f"top={my}", f"bottom={my}")
    )
    var_ok = all(
        m in preamble
        for m in (
            r"\PageMarginX",
            mx,
            r"\PageMarginY",
            my,
            r"left=\PageMarginX",
            r"right=\PageMarginX",
            r"top=\PageMarginY",
            r"bottom=\PageMarginY",
        )
    )
    return literal_ok or var_ok


def _has_required_list_spacing(preamble: str, *, allow_layout_override: bool = False) -> bool:
    if allow_layout_override and (r"\setlist[" in preamble):
        return True
    dl = load_profile_bundle().resume_layout_rules.default_lengths or {}
    itemsep = dl.get("ListItemSep", "1.6pt")
    topsep = dl.get("ListTopSep", "1.4pt")
    literal_ok = f"itemsep={itemsep}" in preamble and f"topsep={topsep}" in preamble
    var_ok = all(
        m in preamble
        for m in (
            r"\ListItemSep",
            r"\ListTopSep",
            r"itemsep=\ListItemSep",
            r"topsep=\ListTopSep",
        )
    )
    return literal_ok or var_ok


def _pdftitle_matches_headline(pt_vis: str, headline_vis: str) -> bool:
    norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()
    display_name = norm(load_profile_bundle().identity.display_name)
    pt_norm = norm(pt_vis)
    if not pt_norm.startswith(f"{display_name} - ") or not pt_norm.endswith(" resume"):
        return False
    parts = [p.strip() for p in re.split(r"\s*\|\s*", headline_vis) if p.strip()]
    first_role = norm(parts[0]) if parts else norm(headline_vis)
    return bool(first_role and first_role in pt_norm) or norm(headline_vis) in pt_norm


def validate_latex_against_rules(
    latex_source: str,
    reference_latex: str = "",
    allowed_urls: Optional[Iterable[str]] = None,
) -> Tuple[bool, List[str]]:
    """Validate LaTeX resume strictly against `profile/rules/resume_creation_rules.md`."""
    issues: List[str] = []
    src = (latex_source or "").replace("\r\n", "\n").replace("\r", "\n")
    if not src.strip():
        return False, ["Empty LaTeX source."]

    if r"\documentclass" not in src:
        issues.append("Missing \\documentclass declaration.")
    if src.count(r"\begin{document}") != 1:
        issues.append("Document must contain exactly one \\begin{document}.")
    if src.count(r"\end{document}") != 1:
        issues.append("Document must contain exactly one \\end{document}.")
    if not _check_balanced_braces(src):
        issues.append("Unbalanced LaTeX braces detected.")
    issues.extend(_check_balanced_environments(src))

    code = _strip_latex_comments(src)

    # Disallowed layout commands and forbidden macros
    layout_override_used = "% JOBORA_COMPACT_START" in src
    if r"\begin{center}" in code or r"\end{center}" in code:
        issues.append("Forbidden \\begin{center} used; use {\\centering ... \\par}.")
    if r"\linespread" in code and not layout_override_used:
        issues.append("Forbidden \\linespread override detected.")
    if r"\hspace*{" in code:
        issues.append("Forbidden stray \\hspace*{...} detected.")

    for macro in get_forbidden_macros():
        if re.search(re.escape(macro) + r"(?![A-Za-z])", code):
            issues.append(f"Forbidden LaTeX macro '{macro}' detected.")

    begin_idx = src.find(r"\begin{document}")
    end_idx = src.rfind(r"\end{document}")
    if begin_idx == -1 or end_idx == -1 or end_idx <= begin_idx:
        return False, issues

    preamble = src[: begin_idx + len(r"\begin{document}")]
    body = src[begin_idx + len(r"\begin{document}") : end_idx]

    # Preamble invariants (supports layout tightening fallback when needed for 1-page fit)
    for marker, desc in (
        (r"letterpaper", "letterpaper option"),
        (r"10pt", "10pt font size"),
        ("Ligatures={NoCommon,TeXOff}", "Ligatures={NoCommon,TeXOff}"),
        (r"\pagestyle{empty}", "\\pagestyle{empty}"),
        (r"\raggedright", "\\raggedright"),
        (r"\raggedbottom", "\\raggedbottom"),
    ):
        if marker not in preamble:
            issues.append(f"Preamble missing required setting: {desc}.")
    if not _has_required_margins(preamble, allow_layout_override=layout_override_used):
        issues.append("Preamble missing required margins.")
    if not _has_required_list_spacing(preamble, allow_layout_override=layout_override_used):
        issues.append("Preamble missing required list spacing.")

    # Enforce parity with the standard master resume template (allowing spacing overrides only when
    # progressive 1-page tightening is active via JOBORA_COMPACT_START).
    master_path = get_master_resume_template_path()
    if master_path.is_file():
        master_src = master_path.read_text(encoding="utf-8")
        if not layout_override_used:
            if extract_formatting_skeleton(preamble) != extract_formatting_skeleton(master_src):
                issues.append(
                    f"Preamble/formatting deviates from standard master template '{master_path.name}'."
                )
        else:
            for invariant, desc in (
                (r"\setmainfont{TeX Gyre Termes}", "TeX Gyre Termes font"),
                (r"\newlist{skillslist}{itemize}{1}", "skillslist environment definition"),
                (r"\titleformat{\section}", "section title format"),
                (r"\titleformat{\subsection}", "subsection title format"),
                (r"\PageMarginX", "\\PageMarginX layout variable"),
                (r"\ListItemSep", "\\ListItemSep layout variable"),
            ):
                if invariant in master_src and invariant not in preamble:
                    issues.append(f"Tightened preamble dropped master template invariant: {desc}.")

    # Section presence (allow LLM reordering across all 5 core sections)
    req_sections = get_required_section_order()
    sec_order, bounds = _extract_section_bounds(body)
    if set(sec_order) != set(req_sections) or len(sec_order) != len(req_sections):
        issues.append(
            f"Missing or duplicate sections: expected {list(req_sections)}, got {sec_order}."
        )
        return False, issues

    # Header / pdftitle / headline checks
    first_sec_pos = min(bounds[s][0] for s in sec_order)
    header_raw = body[:first_sec_pos]
    header_clean = re.sub(r"% JOBORA_COMPACT_START.*?% JOBORA_COMPACT_END", "", header_raw, flags=re.DOTALL)
    if r"{\centering" not in header_clean or r"\par}" not in header_clean:
        issues.append("Header must use the 3-line {\\centering ... \\par} layout.")

    center_idx = header_clean.find(r"{\centering")
    header_center = header_clean[center_idx:] if center_idx != -1 else header_clean
    hl_match = re.search(r"\\fontsize\{[^}]+\}\{[^}]+\}\\selectfont\s*([^}]+)\}", header_center)
    if not hl_match:
        issues.append("Missing role headline line (\\fontsize...\\selectfont).")
    else:
        bounds_cfg = load_profile_bundle().resume_layout_rules.bounds
        headline_vis = latex_fragment_to_visible_text(hl_match.group(1))
        if len(headline_vis) > bounds_cfg.headline_max_chars:
            issues.append(f"Role headline exceeds {bounds_cfg.headline_max_chars} chars ({len(headline_vis)}): '{headline_vis}'.")
        issues.extend(validate_visible_text(headline_vis, "Headline", allow_pipe=True))

        pt_match = re.search(r"pdftitle=\{([^}]+)\}", preamble)
        if not pt_match:
            issues.append("Preamble missing pdftitle={...}.")
        else:
            pt_vis = latex_fragment_to_visible_text(pt_match.group(1))
            if len(pt_vis) > bounds_cfg.pdftitle_max_chars:
                issues.append(f"pdftitle exceeds {bounds_cfg.pdftitle_max_chars} chars ({len(pt_vis)}): '{pt_vis}'.")
            if not _pdftitle_matches_headline(pt_vis, headline_vis):
                issues.append(
                    f"pdftitle '{pt_vis}' does not sync with headline '{headline_vis}'."
                )

    header_vis = latex_fragment_to_visible_text(header_clean)
    issues.extend(validate_visible_text(header_vis, "Header", allow_email_at=True, allow_pipe=True))

    # URL integrity checks
    cur_urls = extract_href_urls(src)
    for url in cur_urls:
        if "#" in url or "%" in url:
            issues.append(f"Raw '#' or '%' found inside \\href URL: '{url}'.")

    if reference_latex:
        ref_email = re.search(r"mailto:([^}\s]+)", reference_latex)
        if ref_email and ref_email.group(1).lower() not in src.lower():
            issues.append(f"Contact email '{ref_email.group(1)}' was dropped.")

        ref_begin = reference_latex.find(r"\begin{document}")
        ref_end = reference_latex.rfind(r"\end{document}")
        if ref_begin != -1 and ref_end > ref_begin:
            ref_body = reference_latex[ref_begin:ref_end]
            _, ref_bounds = _extract_section_bounds(ref_body)
            # Contact & Education URLs must always stay intact; any URL anywhere must come from reference or catalog
            if "SKILLS" in ref_bounds:
                for u in extract_href_urls(ref_body[: ref_bounds["SKILLS"][0]]):
                    if u not in cur_urls:
                        issues.append(f"Contact URL dropped/altered: '{u}'.")
            if "EDUCATION" in ref_bounds:
                for u in extract_href_urls(ref_body[ref_bounds["EDUCATION"][0] : ref_bounds["EDUCATION"][1]]):
                    if u not in cur_urls:
                        issues.append(f"Education URL dropped/altered: '{u}'.")

        allowed_set = set(extract_href_urls(reference_latex)) | set(allowed_urls or ())
        for u in cur_urls:
            if u not in allowed_set:
                issues.append(f"Unverified/invented URL in \\href: '{u}'.")

    # SKILLS checks (bounds loaded live from resume_layout_rules.json)
    bounds_cfg = load_profile_bundle().resume_layout_rules.bounds
    skills_blk = body[bounds["SKILLS"][0] : bounds["SKILLS"][1]]
    if r"\begin{skillslist}" not in skills_blk or r"\end{skillslist}" not in skills_blk:
        issues.append("SKILLS section must use skillslist environment.")
    skill_items = _extract_list_items(skills_blk)
    if not (bounds_cfg.skill_rows_min <= len(skill_items) <= bounds_cfg.skill_rows_max):
        issues.append(f"SKILLS must have {bounds_cfg.skill_rows_min}-{bounds_cfg.skill_rows_max} rows, got {len(skill_items)}.")
    for idx, it in enumerate(skill_items, 1):
        if not re.match(r"\\textbf\{[^}]+:\}", it):
            issues.append(f"SKILLS row {idx} must start with \\textbf{{Category:}}.")
        vis = latex_fragment_to_visible_text(it)
        if vis.endswith("."):
            issues.append(f"SKILLS row {idx} must NOT end with a period.")
        if len(vis) < 25 or len(vis) > 450:
            issues.append(f"SKILLS row {idx} length out of range ({len(vis)} chars, bounds 25..450).")
        issues.extend(validate_visible_text(vis, f"SKILLS row {idx}"))

    # WORK EXPERIENCE checks (primary full-time role + optional internship)
    exp_blk = body[bounds["WORK EXPERIENCE"][0] : bounds["WORK EXPERIENCE"][1]]
    exp_subs = list(re.finditer(r"^\\subsection\{.*$", exp_blk, flags=re.MULTILINE))
    if not (1 <= len(exp_subs) <= 2):
        issues.append(f"WORK EXPERIENCE must have 1-2 roles, got {len(exp_subs)}.")
    for idx_e, sm in enumerate(exp_subs):
        e_end = exp_subs[idx_e + 1].start() if idx_e + 1 < len(exp_subs) else len(exp_blk)
        e_sub_blk = exp_blk[sm.start() : e_end]
        if not re.search(r"\\subsection\{.*\\hfill\{\\normalfont\\small\s+[A-Z][a-z]{2}\s+\d{4}\s*-\s*(?:[A-Z][a-z]{2}\s+\d{4}|Present)\}\}", e_sub_blk):
            issues.append(f"WORK EXPERIENCE block {idx_e + 1} header must preserve \\hfill{{\\normalfont\\small Mon YYYY - Mon YYYY/Present}}.")
        if not re.search(r"\\noindent\\textbf\{[^}]+\}\\hfill\{\\small\s+[^}]+\}\\par\\vspace\{(?:2pt|\\CompanyGap)\}", e_sub_blk):
            issues.append(f"WORK EXPERIENCE block {idx_e + 1} company/location line format was altered.")
        exp_sum_m = re.search(r"\\noindent\{\\small\s*(.*?)\}\\par\\vspace\{(?:1\.5pt|\\ExpSummaryGap)\}", e_sub_blk)
        if not exp_sum_m:
            issues.append(f"WORK EXPERIENCE block {idx_e + 1} missing mandatory Summary line.")
        else:
            sum_vis = latex_fragment_to_visible_text(exp_sum_m.group(1))
            issues.extend(_validate_summary_text(sum_vis, f"WORK EXPERIENCE block {idx_e + 1} summary"))
        e_bullets = _extract_list_items(e_sub_blk)
        if len(e_bullets) == 0 or len(e_bullets) > 12:
            issues.append(f"WORK EXPERIENCE block {idx_e + 1} must have 1-12 bullets, got {len(e_bullets)}.")
        for b_idx, it in enumerate(e_bullets, 1):
            vis = latex_fragment_to_visible_text(it)
            if not vis.endswith("."):
                issues.append(f"WORK EXPERIENCE block {idx_e + 1} bullet {b_idx} must end with a period.")
            if len(vis) > 225:
                issues.append(f"WORK EXPERIENCE block {idx_e + 1} bullet {b_idx} exceeds 225 visible chars ({len(vis)}).")
            issues.extend(validate_visible_text(vis, f"WORK EXPERIENCE block {idx_e + 1} bullet {b_idx}"))

    # EDUCATION checks
    edu_blk = body[bounds["EDUCATION"][0] : bounds["EDUCATION"][1]]
    if r"\normalfont\small" not in edu_blk or r"\hfill" not in edu_blk:
        issues.append("EDUCATION must stay as a single \\normalfont\\small line with \\hfill dates.")
    issues.extend(validate_visible_text(latex_fragment_to_visible_text(edu_blk), "EDUCATION"))

    # ACHIEVEMENTS checks (bounds loaded live from resume_layout_rules.json)
    ach_blk = body[bounds["ACHIEVEMENTS"][0] : bounds["ACHIEVEMENTS"][1]]
    ach_bullets = _extract_list_items(ach_blk)
    if not (bounds_cfg.achievements_min <= len(ach_bullets) <= bounds_cfg.achievements_max):
        issues.append(f"ACHIEVEMENTS must have {bounds_cfg.achievements_min}-{bounds_cfg.achievements_max} bullets, got {len(ach_bullets)}.")
    for idx, it in enumerate(ach_bullets, 1):
        vis = latex_fragment_to_visible_text(it)
        if not vis.endswith("."):
            issues.append(f"ACHIEVEMENTS bullet {idx} must end with a period.")
        ach_max = load_profile_bundle().resume_layout_rules.bounds.achievement_max_chars
        if len(vis) > ach_max:
            issues.append(f"ACHIEVEMENTS bullet {idx} exceeds {ach_max} visible chars ({len(vis)}).")
        issues.extend(validate_visible_text(vis, f"ACHIEVEMENTS bullet {idx}"))

    # PROJECTS checks (bounds loaded live from resume_layout_rules.json)
    proj_blk = body[bounds["PROJECTS"][0] : bounds["PROJECTS"][1]]
    proj_subs = list(re.finditer(r"^\\subsection\{.*$", proj_blk, flags=re.MULTILINE))
    if not (bounds_cfg.projects_min <= len(proj_subs) <= bounds_cfg.projects_max):
        issues.append(f"PROJECTS must have {bounds_cfg.projects_min}-{bounds_cfg.projects_max} distinct projects, got {len(proj_subs)}.")
    seen_titles: Set[str] = set()
    for p_idx, sm in enumerate(proj_subs):
        header_line = sm.group(0).strip()
        p_end = proj_subs[p_idx + 1].start() if p_idx + 1 < len(proj_subs) else len(proj_blk)
        p_body = proj_blk[sm.end() : p_end]

        hm = re.match(
            r"^\\subsection\{\\(?:href\{[^}]+\}\{\\underLine\{([^}]+)\}\}|textbf\{([^}]+)\})\s+\\normalfont\\small\s+\((\d{4})\)\s*-\s*([^}]*)\}\s*$",
            header_line,
        )
        if not hm:
            issues.append(f"Project {p_idx + 1} header does not match required format: '{header_line}'.")
        else:
            raw_title = hm.group(1) or hm.group(2) or ""
            p_title_vis = latex_fragment_to_visible_text(raw_title)
            p_year = hm.group(3)
            p_stack_vis = latex_fragment_to_visible_text(hm.group(4))
            if p_title_vis.lower() in seen_titles:
                issues.append(f"Duplicate project title '{p_title_vis}'.")
            seen_titles.add(p_title_vis.lower())
            vis_header = f"{p_title_vis} ({p_year}) - {p_stack_vis}"
            stack_max = load_profile_bundle().resume_layout_rules.bounds.tech_stack_max_chars
            if len(p_stack_vis) > stack_max:
                issues.append(f"Project '{p_title_vis}' tech stack exceeds {stack_max} chars ({len(p_stack_vis)}).")
            issues.extend(validate_visible_text(vis_header, f"Project {p_idx + 1} header"))

        psum_m = re.search(r"\\noindent\{\\small\s*(.*?)\}\\par\\vspace\{(?:1pt|\\ProjSummaryGap)\}", p_body)
        if not psum_m:
            issues.append(f"Project {p_idx + 1} missing summary (\\noindent{{\\small ...}}\\par\\vspace{{\\ProjSummaryGap}}).")
        else:
            psum_vis = latex_fragment_to_visible_text(psum_m.group(1))
            issues.extend(_validate_summary_text(psum_vis, f"Project {p_idx + 1} summary"))

        p_bullets = _extract_list_items(p_body)
        if not (bounds_cfg.project_bullets_min <= len(p_bullets) <= bounds_cfg.project_bullets_max):
            issues.append(f"Project {p_idx + 1} must have {bounds_cfg.project_bullets_min}-{bounds_cfg.project_bullets_max} bullets, got {len(p_bullets)}.")
        for b_idx, it in enumerate(p_bullets, 1):
            vis = latex_fragment_to_visible_text(it)
            if not vis.endswith("."):
                issues.append(f"Project {p_idx + 1} bullet {b_idx} must end with a period.")
            if len(vis) > 225:
                issues.append(f"Project {p_idx + 1} bullet {b_idx} exceeds 225 visible chars ({len(vis)}).")
            issues.extend(validate_visible_text(vis, f"Project {p_idx + 1} bullet {b_idx}"))

    return len(issues) == 0, issues


def extract_pdf_text(pdf_source: Union[str, Path, bytes]) -> Tuple[int, str]:
    """Return (page_count, extracted_text) from a PDF file path or raw bytes."""
    import io

    if isinstance(pdf_source, (bytes, bytearray)):
        reader = PdfReader(io.BytesIO(bytes(pdf_source)))
    else:
        reader = PdfReader(str(pdf_source))
    page_count = len(reader.pages)
    text = "\n".join((page.extract_text() or "") for page in reader.pages)
    return page_count, text


def validate_pdf_against_rules(
    pdf_source: Union[str, Path, bytes],
    reference_latex: str = "",
) -> Tuple[bool, List[str], int, str]:
    """Verify the generated PDF is strictly 1 page and its extracted text obeys `profile/rules/resume_creation_rules.md`."""
    issues: List[str] = []
    page_count, text = extract_pdf_text(pdf_source)

    if page_count != 1:
        issues.append(f"PDF must be strictly 1 page, got {page_count} page(s).")

    stripped = (text or "").strip()
    if len(stripped) < 400:
        issues.append("Extracted PDF text is empty or suspiciously short (ATS readability check failed).")
        return False, issues, page_count, stripped

    # Section order check in actual extracted PDF text (verify all 5 required sections appear)
    positions: List[Tuple[str, int]] = []
    req_sections = get_required_section_order()
    for sec in req_sections:
        m = re.search(rf"(?m)^\s*{re.escape(sec)}\s*$", stripped)
        if not m:
            m = re.search(rf"\b{re.escape(sec)}\b", stripped)
        if not m:
            issues.append(f"Extracted PDF text is missing required section '{sec}'.")
        else:
            positions.append((sec, m.start()))

    if "Summary: Summary:" in stripped:
        issues.append("Extracted PDF text contains duplicate 'Summary: Summary:' prefix.")

    summary_count = stripped.count("Summary:")
    if summary_count < 3:
        issues.append(
            f"Extracted PDF text has only {summary_count} mandatory 'Summary:' prefixes (expected >= 3: WORK EXPERIENCE + PROJECTS)."
        )
    elif len(positions) == len(req_sections):
        ordered_pos = sorted(positions, key=lambda x: x[1])
        section_slices = {}
        for idx_s, (sname, sstart) in enumerate(ordered_pos):
            send = ordered_pos[idx_s + 1][1] if idx_s + 1 < len(ordered_pos) else len(stripped)
            section_slices[sname] = stripped[sstart:send]
        if section_slices.get("WORK EXPERIENCE", "").count("Summary:") < 1:
            issues.append("Extracted PDF text WORK EXPERIENCE section is missing mandatory 'Summary:' prefix.")
        proj_sum_cnt = section_slices.get("PROJECTS", "").count("Summary:")
        if not (2 <= proj_sum_cnt <= 4):
            issues.append(
                f"Extracted PDF text PROJECTS section must contain 2-4 'Summary:' prefixes, found {proj_sum_cnt}."
            )

    if reference_latex:
        ref_email = re.search(r"mailto:([^}\s]+)", reference_latex)
        if ref_email and ref_email.group(1).lower() not in stripped.lower():
            issues.append(f"Extracted PDF text is missing contact email '{ref_email.group(1)}'.")

    # Raw LaTeX leakage check
    leaks = sorted(set(_RAW_LATEX_LEAK_RE.findall(stripped)))
    if leaks:
        issues.append(f"Extracted PDF text contains leaked LaTeX commands: {leaks[:8]}.")

    # Character / Unicode / Markdown check (allow '|' ONLY in header before earliest section, and U+2022 bullet)
    if positions:
        earliest_sec_pos = min(p[1] for p in positions)
        header_pdf = stripped[:earliest_sec_pos]
        body_pdf = stripped[earliest_sec_pos:]
        issues.extend(
            validate_visible_text(
                header_pdf,
                "Extracted PDF header",
                allow_email_at=True,
                allow_bullet_glyph=True,
                allow_pipe=True,
            )
        )
        issues.extend(
            validate_visible_text(
                body_pdf,
                "Extracted PDF body",
                allow_email_at=False,
                allow_bullet_glyph=True,
                allow_pipe=False,
            )
        )
    else:
        issues.extend(
            validate_visible_text(
                stripped,
                "Extracted PDF text",
                allow_email_at=True,
                allow_bullet_glyph=True,
                allow_pipe=True,
            )
        )

    return len(issues) == 0, issues, page_count, stripped
