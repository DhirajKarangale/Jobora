import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class SkillSlot:
    label: str
    value: str
    prefix_raw: str = ""
    mbox_terms: List[str] = field(default_factory=list)


@dataclass
class ExperienceSlot:
    header_line: str
    company_line: str
    company_hint: str
    summary_prefix: str
    summary: str
    summary_suffix: str
    bullets: List[str]
    target_lengths: List[int] = field(default_factory=list)
    role_title: str = ""
    header_date_suffix: str = ""


@dataclass
class ProjectSlot:
    header_prefix: str  # e.g. "\subsection{\href{...}{\underLine{Customer 360}} \normalfont\small (2026) - "
    title: str
    year: str
    url: str
    tech_stack: str
    summary_prefix: str
    summary: str
    summary_suffix: str
    bullets: List[str]
    target_lengths: List[int] = field(default_factory=list)
    inline_links: Dict[str, str] = field(default_factory=dict)


@dataclass
class ResumeTemplate:
    profile_name: str
    raw_latex: str
    preamble: str
    headline_prefix: str
    headline: str
    headline_suffix: str
    contact_block: str
    skills_header: str
    skills_open: str
    skills: List[SkillSlot]
    skills_close: str
    experience_header: str
    experiences: List[ExperienceSlot]
    education_block: str
    achievements_header: str
    achievement_items: List[str]
    achievements_block: str
    projects_header: str
    projects: List[ProjectSlot]
    trailing: str
    achievement_plain_items: List[str] = field(default_factory=list)
    achievement_links: Dict[str, str] = field(default_factory=dict)
    section_order: List[str] = field(
        default_factory=lambda: ["SKILLS", "WORK EXPERIENCE", "EDUCATION", "ACHIEVEMENTS", "PROJECTS"]
    )


@dataclass
class ResumeContentSlots:
    headline: str
    skills: List[Tuple[str, str]]  # (label, plain value without trailing period)
    experiences: List[List[str]]   # bullet lists per experience
    projects: List[Dict[str, object]]  # 2-4 projects: [{"title", "tech_stack", "summary", "bullets", ...}]
    experience_summaries: Optional[List[str]] = None
    experience_roles: Optional[List[str]] = None
    experience_headers: Optional[List[Dict[str, str]]] = None
    achievements: Optional[List[str]] = None
    achievements_order: Optional[List[int]] = None
    section_order: Optional[List[str]] = None


_SECTION_RE = re.compile(r"^\\section\{([^}]+)\}\s*$", re.MULTILINE)


def _find_section_bounds(body: str) -> Dict[str, Tuple[int, int, str]]:
    """Return mapping SECTION_NAME_UPPER -> (section_start, content_end, header_line)."""
    matches = list(_SECTION_RE.finditer(body))
    bounds: Dict[str, Tuple[int, int, str]] = {}
    for idx, m in enumerate(matches):
        name = m.group(1).strip().upper()
        start = m.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else body.rfind(r"\end{document}")
        if end == -1:
            end = len(body)
        bounds[name] = (start, end, m.group(0).strip())
    return bounds


def _extract_itemize_items(block: str) -> List[str]:
    """Extract raw LaTeX text of each \\item inside a single itemize/skillslist block."""
    m = re.search(r"\\begin\{(?:itemize|skillslist)\}(.*?)\\end\{(?:itemize|skillslist)\}", block, flags=re.DOTALL)
    if not m:
        return []
    inner = m.group(1)
    parts = re.split(r"^\s*\\item\s+", inner, flags=re.MULTILINE)
    return [p.strip() for p in parts[1:] if p.strip()]


def _latex_inline_to_plain_bold(latex_frag: str) -> Tuple[str, Dict[str, str]]:
    """Convert inline LaTeX bullets into clean text with **bold** markers, capturing any \\href links."""
    links: Dict[str, str] = {}

    def _capture_href(m: re.Match) -> str:
        inner = m.group(2)
        plain_inner = re.sub(r"\\(?:textbf|underLine|underline)\{([^{}]+)\}", r"\1", inner)
        plain_inner = re.sub(r"\\(?:textbf|underLine|underline)\{([^{}]+)\}", r"\1", plain_inner)
        plain_inner = plain_inner.strip()
        if plain_inner:
            links[plain_inner] = m.group(0)
        return plain_inner

    text = re.sub(
        r"\\href\{([^}]+)\}\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}",
        _capture_href,
        latex_frag,
    )
    text = re.sub(r"\\textbf\{([^{}]+)\}", r"**\1**", text)
    text = re.sub(r"\\mbox\{([^{}]+)\}", r"\1", text)
    text = text.replace(r"\%", "%").replace(r"\&", "&")
    text = re.sub(r"\s+", " ", text).strip()
    return text, links


def _escape_latex_plain(text: str) -> str:
    """Escape ONLY allowed LaTeX symbols ('&' and '%') without emitting forbidden macros.

    Forbidden visible characters (like <, >, #, $, _, ^, ~, \\, {, }) are left unescaped
    so rule validation detects them and triggers clean LLM rephrasing instead of inserting
    forbidden macros (\\textless, \\textbackslash, etc.) or silently changing meaning.
    """
    return (text or "").replace("&", r"\&").replace("%", r"\%")


def _sanitize_plain_segment(text: str, *, allow_pipe: bool = False) -> str:
    """Deterministically normalize accidental forbidden characters emitted by LLMs."""
    s = str(text or "")
    if not s:
        return ""
    s = s.replace("->", " to ").replace("=>", " to ")
    s = re.sub(r"\b([CcFf])\s*#", lambda m: f"{m.group(1)}Sharp", s)
    s = re.sub(r"<\s*(\d+(?:\.\d+)?\s*ms)\b", r"sub-\1", s, flags=re.IGNORECASE)
    s = re.sub(r"<=\s*", "up to ", s)
    s = re.sub(r">=\s*", "over ", s)
    s = re.sub(r"<\s*", "under ", s)
    s = re.sub(r">\s*", "over ", s)
    s = re.sub(r"~\s*", "approx. ", s)
    s = s.replace("[", "(").replace("]", ")").replace("{", "(").replace("}", ")")
    s = s.replace('"', "'").replace("`", "")
    s = re.sub(r"\$\s*(\d)", r"USD \1", s)
    s = s.replace("$", "").replace("^", "").replace("?", "").replace("!", "")
    s = re.sub(r"\s*=\s*", " - ", s)
    s = re.sub(r"#\s*", "", s)
    s = s.replace("_", "-")
    if not allow_pipe:
        s = s.replace("|", "-")
    s = re.sub(r"\\+", " ", s)
    s = s.replace("*", "")
    return re.sub(r" {2,}", " ", s)


def markdown_inline_to_latex(
    text: str,
    restore_links: Optional[Dict[str, str]] = None,
    allow_bold: bool = True,
    mbox_terms: Optional[List[str]] = None,
    allow_pipe: bool = False,
) -> str:
    """Deterministically convert plain text (with optional **bold** markers) into rule-compliant LuaLaTeX."""
    cleaned = str(text or "")
    cleaned = cleaned.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    cleaned = cleaned.replace("\u2019", "'").replace("\u2018", "'")
    cleaned = cleaned.replace("\u201c", '"').replace("\u201d", '"')
    for dash_ch in ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2212"):
        cleaned = cleaned.replace(dash_ch, "-")
    cleaned = cleaned.replace("\u2044", "/").replace("\u00a0", " ")
    cleaned = re.sub(r"[\U00010000-\U0010ffff]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    # Unwrap accidental raw LaTeX formatting wrappers if leaked in slot JSON
    cleaned = re.sub(r"\\textbf\{([^{}]+)\}", r"**\1**", cleaned)
    cleaned = re.sub(r"\\(?:emph|underline|underLine|mbox)\{([^{}]+)\}", r"\1", cleaned)
    cleaned = cleaned.replace(r"\%", "%").replace(r"\&", "&")

    if allow_bold:
        segments = re.split(r"(\*\*[^*]+\*\*)", cleaned)
        rendered_parts: List[str] = []
        for seg in segments:
            if seg.startswith("**") and seg.endswith("**") and len(seg) > 4:
                inner = _sanitize_plain_segment(seg[2:-2], allow_pipe=allow_pipe).strip()
                if inner:
                    rendered_parts.append(r"\textbf{" + _escape_latex_plain(inner) + "}")
            elif seg:
                sanitized_seg = _sanitize_plain_segment(seg.replace("**", ""), allow_pipe=allow_pipe)
                if sanitized_seg:
                    rendered_parts.append(_escape_latex_plain(sanitized_seg))
        latex = re.sub(r" {2,}", " ", "".join(rendered_parts)).strip()
    else:
        latex = _escape_latex_plain(
            _sanitize_plain_segment(cleaned.replace("**", ""), allow_pipe=allow_pipe)
        ).strip()

    # Re-apply original \mbox{...} sparingly for hyphenated terms in SKILLS
    if mbox_terms:
        for term in mbox_terms:
            esc = _escape_latex_plain(term)
            if esc and esc in latex and (r"\mbox{" + esc + "}") not in latex:
                latex = latex.replace(esc, r"\mbox{" + esc + "}", 1)

    # Restore exact original inline hyperlinks safely in a single pass:
    # longest labels first, never matching inside an already-inserted \href{...}{...}.
    if restore_links:
        link_entries = [
            (_escape_latex_plain(plain_label), raw_href)
            for plain_label, raw_href in sorted(
                restore_links.items(),
                key=lambda kv: -len(kv[0]),
            )
            if plain_label and raw_href
        ]
        if link_entries:
            # Map both \textbf{label} and bare label -> raw_href in one alternation regex
            token_map: Dict[str, str] = {}
            alts: List[str] = []
            for esc_lbl, raw_href in link_entries:
                bold_lbl = r"\textbf{" + esc_lbl + "}"
                token_map[bold_lbl] = raw_href
                token_map[esc_lbl] = raw_href
                alts.append(re.escape(bold_lbl))
                alts.append(re.escape(esc_lbl))
            # Skip over any pre-existing \href{...}{...} atom verbatim before checking labels
            href_pat = r"\\href\{[^}]*\}\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}"
            combined_pat = re.compile(f"({href_pat})|(" + "|".join(alts) + ")")
            used_hrefs: set[str] = set()

            def _replace_once(m: re.Match) -> str:
                if m.group(1) is not None:
                    return m.group(1)
                matched = m.group(2)
                rep = token_map.get(matched)
                if not rep or rep in used_hrefs:
                    return matched
                used_hrefs.add(rep)
                return rep

            latex = combined_pat.sub(_replace_once, latex)

    return latex


def _plain_length(text: str) -> int:
    return len(re.sub(r"\*\*", "", text).strip())


def load_master_resume_template() -> str:
    """Load the standard reference LaTeX template from `profile/templates/resume/master_template.tex`."""
    from profile_store import get_master_resume_template_path

    master_path = get_master_resume_template_path()
    if not master_path.is_file():
        raise FileNotFoundError(f"Standard master resume template not found: {master_path}")
    return master_path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")


def extract_master_template_shell(master_latex: Optional[str] = None) -> Dict[str, str]:
    """Extract canonical preamble, header shell, contact block, locked education, and section headers."""
    raw = (master_latex if master_latex is not None else load_master_resume_template()).replace("\r\n", "\n").replace("\r", "\n")
    parsed = parse_resume_template("MASTER", raw)
    return {
        "preamble": parsed.preamble,
        "headline_prefix": parsed.headline_prefix,
        "headline_suffix": parsed.headline_suffix,
        "contact_block": parsed.contact_block,
        "skills_header": parsed.skills_header,
        "skills_open": parsed.skills_open,
        "skills_close": parsed.skills_close,
        "experience_header": parsed.experience_header,
        "education_block": parsed.education_block,
        "achievements_header": parsed.achievements_header,
        "projects_header": parsed.projects_header,
        "trailing": parsed.trailing,
        "exp_summary_suffix": parsed.experiences[0].summary_suffix if parsed.experiences else r"}\par\vspace{\ExpSummaryGap}",
        "proj_summary_suffix": parsed.projects[0].summary_suffix if parsed.projects else r"}\par\vspace{\ProjSummaryGap}",
    }


def apply_master_template_shell(latex_source: str, master_latex: Optional[str] = None) -> str:
    """Normalize any LaTeX resume onto the standard master template structure and formatting."""
    template = parse_resume_template("Resume", latex_source)
    if master_latex is not None:
        # Render directly against the provided master shell.
        return _render_template_latex_with_shell(
            template,
            ResumeContentSlots(
                headline=template.headline,
                skills=[(s.label, s.value.rstrip(".")) for s in template.skills],
                experiences=[list(e.bullets) for e in template.experiences],
                projects=[
                    {
                        "header_prefix": p.header_prefix,
                        "tech_stack": p.tech_stack,
                        "summary": p.summary,
                        "summary_prefix": p.summary_prefix,
                        "summary_suffix": p.summary_suffix,
                        "bullets": list(p.bullets),
                        "inline_links": dict(p.inline_links),
                    }
                    for p in template.projects
                ],
                experience_summaries=[e.summary for e in template.experiences],
                experience_roles=[e.role_title for e in template.experiences],
                experience_headers=[
                    {
                        "header_date_suffix": e.header_date_suffix,
                        "header_line": e.header_line,
                        "company_line": e.company_line,
                    }
                    for e in template.experiences
                ],
                achievements=list(template.achievement_plain_items) if template.achievement_plain_items else None,
                section_order=list(template.section_order),
            ),
            extract_master_template_shell(master_latex),
        )
    return render_template_latex(
        template,
        ResumeContentSlots(
            headline=template.headline,
            skills=[(s.label, s.value.rstrip(".")) for s in template.skills],
            experiences=[list(e.bullets) for e in template.experiences],
            projects=[
                {
                    "header_prefix": p.header_prefix,
                    "tech_stack": p.tech_stack,
                    "summary": p.summary,
                    "summary_prefix": p.summary_prefix,
                    "summary_suffix": p.summary_suffix,
                    "bullets": list(p.bullets),
                    "inline_links": dict(p.inline_links),
                }
                for p in template.projects
            ],
            experience_summaries=[e.summary for e in template.experiences],
            experience_roles=[e.role_title for e in template.experiences],
            experience_headers=[
                {
                    "header_date_suffix": e.header_date_suffix,
                    "header_line": e.header_line,
                    "company_line": e.company_line,
                }
                for e in template.experiences
            ],
            achievements=list(template.achievement_plain_items) if template.achievement_plain_items else None,
            section_order=list(template.section_order),
        ),
    )


def parse_resume_template(profile_name: str, raw_latex: str) -> ResumeTemplate:
    """Parse a base LaTeX resume following `profile/rules/resume_creation_rules.md` into strict structural slots."""
    raw_latex = raw_latex.replace("\r\n", "\n").replace("\r", "\n")
    begin_marker = r"\begin{document}"
    begin_idx = raw_latex.find(begin_marker)
    end_idx = raw_latex.rfind(r"\end{document}")
    if begin_idx == -1 or end_idx == -1 or end_idx <= begin_idx:
        raise ValueError(f"Template '{profile_name}' missing valid document boundaries.")

    preamble = raw_latex[: begin_idx + len(begin_marker)]
    body = raw_latex[begin_idx + len(begin_marker) : end_idx]
    trailing = raw_latex[end_idx:]

    bounds = _find_section_bounds(body)
    exp_key = "WORK EXPERIENCE" if "WORK EXPERIENCE" in bounds else "EXPERIENCE"
    for req in ("SKILLS", exp_key, "EDUCATION", "ACHIEVEMENTS", "PROJECTS"):
        if req not in bounds:
            raise ValueError(f"Template '{profile_name}' missing required section '{req}'.")

    section_order = [
        ("WORK EXPERIENCE" if k == "EXPERIENCE" else k)
        for k in sorted(bounds.keys(), key=lambda name: bounds[name][0])
        if k in ("SKILLS", exp_key, "EDUCATION", "ACHIEVEMENTS", "PROJECTS")
    ]
    first_sec_start = min(v[0] for v in bounds.values())

    # Header block (before earliest section) — preserves 3-line {\centering ... \par} verbatim
    header_raw = body[:first_sec_start]
    # Skip injected layout-tightening block (% JOBORA_COMPACT_START...END) which also uses \fontsize...\selectfont
    compact_match = re.search(
        r"\n?% JOBORA_COMPACT_START.*?% JOBORA_COMPACT_END\n?",
        header_raw,
        flags=re.DOTALL,
    )
    search_offset = compact_match.end() if compact_match else 0
    header_after_compact = header_raw[search_offset:]
    hl_match = re.search(
        r"^(.*?\\fontsize\{[^}]+\}\{[^}]+\}\\selectfont\s*)([^}]+)(\}.*)$",
        header_after_compact,
        flags=re.MULTILINE,
    )
    if not hl_match:
        raise ValueError(f"Template '{profile_name}' missing headline \\fontsize...\\selectfont line.")
    hl_line_start = search_offset + hl_match.start()
    hl_line_end = search_offset + hl_match.end()
    headline_prefix = header_raw[:hl_line_start] + hl_match.group(1)
    headline = hl_match.group(2).replace(r"\&", "&").replace(r"\%", "%").strip()
    headline_suffix = hl_match.group(3)
    contact_block = header_raw[hl_line_end:]

    # SKILLS block (exact slot count & bold labels, preserving any \mbox terms)
    skills_raw = body[bounds["SKILLS"][0] : bounds["SKILLS"][1]]
    skills_header = bounds["SKILLS"][2]
    skill_items_raw = _extract_itemize_items(skills_raw)
    skills: List[SkillSlot] = []
    for item in skill_items_raw:
        m = re.match(r"\\textbf\{([^}]+)\}\s*(.*)$", item, flags=re.DOTALL)
        if m:
            label = m.group(1).replace(r"\&", "&").replace(r"\%", "%").strip()
            raw_val = m.group(2)
            mbox_terms = [mt.strip() for mt in re.findall(r"\\mbox\{([^{}]+)\}", raw_val) if mt.strip()]
            val_plain, _ = _latex_inline_to_plain_bold(raw_val)
            skills.append(
                SkillSlot(
                    label=label,
                    value=val_plain.replace("**", ""),
                    prefix_raw=m.group(1),
                    mbox_terms=mbox_terms,
                )
            )
        else:
            mbox_terms = [mt.strip() for mt in re.findall(r"\\mbox\{([^{}]+)\}", item) if mt.strip()]
            val_plain, _ = _latex_inline_to_plain_bold(item)
            skills.append(
                SkillSlot(
                    label="",
                    value=val_plain.replace("**", ""),
                    prefix_raw="",
                    mbox_terms=mbox_terms,
                )
            )

    # WORK EXPERIENCE blocks (preserve title/date \subsection, company/location line, Summary line, and bullets)
    exp_raw = body[bounds[exp_key][0] : bounds[exp_key][1]]
    exp_header = bounds[exp_key][2]
    exp_matches = list(re.finditer(r"^\\subsection\{.*$", exp_raw, flags=re.MULTILINE))
    experiences: List[ExperienceSlot] = []
    for i, m in enumerate(exp_matches):
        sub_start = m.end()
        sub_end = exp_matches[i + 1].start() if i + 1 < len(exp_matches) else len(exp_raw)
        sub_block = exp_raw[sub_start:sub_end]
        header_line = m.group(0).strip()
        role_m = re.match(r"^\\subsection\{(.*?)(\\hfill\{.*)\}\s*$", header_line)
        if role_m:
            role_title = role_m.group(1).replace(r"\&", "&").replace(r"\%", "%").strip()
            header_date_suffix = role_m.group(2)
        else:
            role_title = ""
            header_date_suffix = ""

        comp_m = re.search(r"^\\noindent\\textbf\{.*$", sub_block, flags=re.MULTILINE)
        company_line = comp_m.group(0).strip() if comp_m else ""
        comp_name_m = re.search(r"\\textbf\{([^}]+)\}", company_line)
        company_hint = (
            comp_name_m.group(1).strip()
            if comp_name_m
            else re.sub(r"^\\subsection\{([^,\\]+).*$", r"\1", header_line).strip()
        )

        sum_m = re.search(r"^(\\noindent\{\\small\s*)(.*?)(\}\\par\\vspace\{[^}]+\})\s*$", sub_block, flags=re.MULTILINE)
        if sum_m:
            summary_prefix = sum_m.group(1)
            summary_plain, _ = _latex_inline_to_plain_bold(sum_m.group(2))
            summary = summary_plain.replace("**", "").strip()
            summary_suffix = sum_m.group(3)
        else:
            summary_prefix = r"\noindent{\small "
            summary = ""
            summary_suffix = r"}\par\vspace{\ExpSummaryGap}" if r"\ExpSummaryGap" in raw_latex else r"}\par\vspace{1.5pt}"

        items_raw = _extract_itemize_items(sub_block)
        bullets: List[str] = []
        lengths: List[int] = []
        for it in items_raw:
            plain_b, _ = _latex_inline_to_plain_bold(it)
            bullets.append(plain_b)
            lengths.append(_plain_length(plain_b))
        experiences.append(
            ExperienceSlot(
                header_line=header_line,
                company_line=company_line,
                company_hint=company_hint,
                summary_prefix=summary_prefix,
                summary=summary,
                summary_suffix=summary_suffix,
                bullets=bullets,
                target_lengths=lengths,
                role_title=role_title,
                header_date_suffix=header_date_suffix,
            )
        )

    # EDUCATION (kept 100% verbatim immediately after WORK EXPERIENCE)
    education_block = body[bounds["EDUCATION"][0] : bounds["EDUCATION"][1]].strip()
    education_block = re.sub(r"\n% --- [A-Z ]+ ---\s*$", "", education_block).strip()

    # ACHIEVEMENTS (editable wording & order while preserving verified \href links)
    achievements_raw = body[bounds["ACHIEVEMENTS"][0] : bounds["ACHIEVEMENTS"][1]].strip()
    achievements_block = re.sub(r"\n% --- [A-Z ]+ ---\s*$", "", achievements_raw).strip()
    achievements_header = bounds["ACHIEVEMENTS"][2]
    achievement_items = _extract_itemize_items(achievements_block)
    achievement_plain_items: List[str] = []
    achievement_links: Dict[str, str] = {}
    for ach_it in achievement_items:
        ach_plain, ach_it_links = _latex_inline_to_plain_bold(ach_it)
        achievement_plain_items.append(ach_plain)
        achievement_links.update(ach_it_links)

    # PROJECTS blocks (preserve count, \href/\underLine header, 1-line summary, and bullet counts)
    proj_raw = body[bounds["PROJECTS"][0] : bounds["PROJECTS"][1]]
    proj_header = bounds["PROJECTS"][2]
    proj_matches = list(re.finditer(r"^\\subsection\{.*$", proj_raw, flags=re.MULTILINE))
    projects: List[ProjectSlot] = []
    for i, m in enumerate(proj_matches):
        sub_start = m.end()
        sub_end = proj_matches[i + 1].start() if i + 1 < len(proj_matches) else len(proj_raw)
        sub_block = proj_raw[sub_start:sub_end]
        header_line = m.group(0).strip()
        role_m = re.match(r"^\\subsection\{(.*?)(\\hfill\{.*)\}\s*$", header_line)
        if role_m:
            role_title = role_m.group(1).replace(r"\&", "&").replace(r"\%", "%").strip()
            header_date_suffix = role_m.group(2)
        else:
            role_title = ""
            header_date_suffix = ""

        hm = re.match(r"^(\\subsection\{.*?\((\d{4})\)\s*-\s*)([^}]*)\}\s*$", header_line)
        if hm:
            header_prefix = hm.group(1)
            year = hm.group(2)
            tech_stack = hm.group(3).replace(r"\&", "&").replace(r"\%", "%").strip()
        else:
            header_prefix = header_line[:-1] if header_line.endswith("}") else header_line
            ym = re.search(r"\((\d{4})\)", header_line)
            year = ym.group(1) if ym else ""
            tech_stack = ""

        url_m = re.search(r"\\href\{([^}]+)\}", header_line)
        url = url_m.group(1).strip() if url_m else ""
        title_m = re.search(r"\\underLine\{([^}]+)\}", header_line)
        title = title_m.group(1).replace(r"\&", "&").strip() if title_m else f"Project {i + 1}"

        psum_m = re.search(r"^(\\noindent\{\\small\s*)(.*?)(\}\\par\\vspace\{[^}]+\})\s*$", sub_block, flags=re.MULTILINE)
        if psum_m:
            psum_prefix = psum_m.group(1)
            psum_plain, _ = _latex_inline_to_plain_bold(psum_m.group(2))
            psum = psum_plain.replace("**", "").strip()
            psum_suffix = psum_m.group(3)
        else:
            psum_prefix = r"\noindent{\small "
            psum = ""
            psum_suffix = r"}\par\vspace{\ProjSummaryGap}" if r"\ProjSummaryGap" in raw_latex else r"}\par\vspace{1pt}"

        items_raw = _extract_itemize_items(sub_block)
        bullets = []
        lengths = []
        inline_links: Dict[str, str] = {}
        for it in items_raw:
            plain_b, b_links = _latex_inline_to_plain_bold(it)
            bullets.append(plain_b)
            lengths.append(_plain_length(plain_b))
            inline_links.update(b_links)

        # Ensure project header prefix never leaves unbalanced braces after parsing
        open_diff = header_prefix.count("{") - header_prefix.count("}")
        if open_diff < 1:
            header_prefix = header_prefix.rstrip() + " " if header_prefix.endswith("-") else header_prefix

        projects.append(
            ProjectSlot(
                header_prefix=header_prefix,
                title=title,
                year=year,
                url=url,
                tech_stack=tech_stack,
                summary_prefix=psum_prefix,
                summary=psum,
                summary_suffix=psum_suffix,
                bullets=bullets,
                target_lengths=lengths,
                inline_links=inline_links,
            )
        )

    return ResumeTemplate(
        profile_name=profile_name,
        raw_latex=raw_latex,
        preamble=preamble,
        headline_prefix=headline_prefix,
        headline=headline,
        headline_suffix=headline_suffix,
        contact_block=contact_block,
        skills_header=skills_header,
        skills_open=r"\begin{skillslist}",
        skills=skills,
        skills_close=r"\end{skillslist}",
        experience_header=exp_header,
        experiences=experiences,
        education_block=education_block,
        achievements_header=achievements_header,
        achievement_items=achievement_items,
        achievements_block=achievements_block,
        projects_header=proj_header,
        projects=projects,
        trailing=trailing,
        achievement_plain_items=achievement_plain_items,
        achievement_links=achievement_links,
        section_order=section_order,
    )


def _normalize_summary_latex(raw_summary: str) -> str:
    """Normalize a summary line with mandatory 'Summary: ' prefix and trailing period."""
    clean = re.sub(r"\*\*", "", (raw_summary or "").strip()).strip()
    clean_body = re.sub(r"^summary:\s*", "", clean, flags=re.IGNORECASE).strip()
    if not clean_body:
        return ""
    prefixed = f"Summary: {clean_body}"
    if not prefixed.endswith("."):
        prefixed += "."
    return markdown_inline_to_latex(prefixed, allow_bold=False)


def _pdftitle_core_from_headline(headline_plain: str) -> str:
    from profile_store import load_profile_bundle

    bundle = load_profile_bundle()
    parts = [p.strip() for p in re.split(r"\s*\|\s*", headline_plain or "") if p.strip()]
    if len(parts) >= 3:
        last = parts[-1].lower()
        loc_tokens = {
            bundle.identity.current_location.city.lower(),
            bundle.identity.current_location.state.lower(),
            bundle.identity.current_location.country.lower(),
            "remote",
            *(c.lower() for c in bundle.preferences.locations.preferred_cities),
        }
        if any(loc and loc in last for loc in loc_tokens):
            parts = parts[:-1]
    base = " - ".join(parts) if parts else re.sub(r"\s*\|\s*", " - ", headline_plain or "").strip()
    base = re.sub(r"\s+", " ", base).strip(" -|:,")
    # Dynamic headroom: "<display_name> - <core> Resume" <= pdftitle_max_chars
    overhead = len(f"{bundle.identity.display_name} -  Resume")
    max_core_len = max(20, bundle.resume_layout_rules.bounds.pdftitle_max_chars - overhead)
    if len(base) > max_core_len:
        cut = base[:max_core_len].rsplit(" ", 1)[0].strip(" -,:;&")
        base = cut or base[:max_core_len].strip(" -,:;&")
    return base


def _render_template_latex_with_shell(
    template: ResumeTemplate,
    content: ResumeContentSlots,
    master_shell: Optional[Dict[str, str]],
) -> str:
    """Render updated text slots using the standard master template preamble, header, and formatting."""
    from profile_store import load_profile_bundle

    bundle = load_profile_bundle()
    bd = bundle.resume_layout_rules.bounds
    max_roles = max(1, len(bundle.experience.roles))
    if not (bd.skill_rows_min <= len(content.skills) <= bd.skill_rows_max):
        raise ValueError(
            f"Skills count out of range: expected {bd.skill_rows_min}-{bd.skill_rows_max}, got {len(content.skills)}."
        )
    if not (1 <= len(content.experiences) <= max_roles):
        raise ValueError(
            f"Experience block count out of range: expected 1-{max_roles}, got {len(content.experiences)}."
        )
    if not (bd.projects_min <= len(content.projects) <= bd.projects_max):
        raise ValueError(
            f"Project count out of range: expected {bd.projects_min}-{bd.projects_max}, got {len(content.projects)}."
        )

    headline_plain = (content.headline or template.headline).strip()
    headline_tex = markdown_inline_to_latex(headline_plain, allow_bold=False, allow_pipe=True)

    display_name = bundle.identity.display_name
    base_preamble = master_shell["preamble"] if master_shell else template.preamble
    # Sync pdftitle & pdfauthor in master preamble with role headline (guaranteed <= pdftitle_max_chars)
    title_core_tex = markdown_inline_to_latex(_pdftitle_core_from_headline(headline_plain), allow_bold=False)
    expected_pdftitle = f"{display_name} - {title_core_tex} Resume"
    preamble = re.sub(
        r"pdftitle=\{[^}]*\}",
        lambda _: f"pdftitle={{{expected_pdftitle}}}",
        base_preamble,
        count=1,
    )
    preamble = re.sub(
        r"pdfauthor=\{[^}]*\}",
        lambda _: f"pdfauthor={{{markdown_inline_to_latex(display_name, allow_bold=False)}}}",
        preamble,
        count=1,
    )

    hl_prefix = master_shell["headline_prefix"] if master_shell else template.headline_prefix
    hl_suffix = master_shell["headline_suffix"] if master_shell else template.headline_suffix
    contact_block = master_shell["contact_block"] if master_shell else template.contact_block
    header_part = f"{hl_prefix}{headline_tex}{hl_suffix}{contact_block}"

    # SKILLS (category labels and skill items both editable, 3-6 rows, no trailing period)
    skills_header = master_shell["skills_header"] if master_shell else template.skills_header
    skills_open = master_shell["skills_open"] if master_shell else template.skills_open
    skills_close = master_shell["skills_close"] if master_shell else template.skills_close
    skill_lines = [skills_header, skills_open]
    for idx, (new_label, new_val) in enumerate(content.skills):
        orig_slot = template.skills[idx] if idx < len(template.skills) else template.skills[-1]
        label_clean = (new_label or orig_slot.label or "").strip()
        if label_clean and not label_clean.endswith(":"):
            label_clean += ":"
        label_tex = markdown_inline_to_latex(label_clean, allow_bold=False) if label_clean else ""
        val_clean = (new_val or orig_slot.value).strip().rstrip(".")
        val_tex = markdown_inline_to_latex(
            val_clean,
            allow_bold=False,
            mbox_terms=orig_slot.mbox_terms or None,
        )
        if label_tex:
            skill_lines.append(f"    \\item \\textbf{{{label_tex}}} {val_tex}")
        else:
            skill_lines.append(f"    \\item {val_tex}")
    skill_lines.append(skills_close)
    skills_part = "\n".join(skill_lines)

    # WORK EXPERIENCE (primary role + optional internship; companies & dates preserved)
    exp_header = master_shell["experience_header"] if master_shell else template.experience_header
    exp_lines = [exp_header]
    exp_summaries = content.experience_summaries or []
    exp_roles = content.experience_roles or []
    exp_headers = content.experience_headers or []
    default_sum_prefix = template.experiences[0].summary_prefix if template.experiences else r"\noindent{\small "
    default_sum_suffix = (
        master_shell["exp_summary_suffix"]
        if master_shell
        else (template.experiences[0].summary_suffix if template.experiences else r"}\par\vspace{\ExpSummaryGap}")
    )
    for e_idx, new_bullets in enumerate(content.experiences):
        orig_exp = template.experiences[e_idx] if e_idx < len(template.experiences) else None
        meta_hdr = exp_headers[e_idx] if e_idx < len(exp_headers) else {}
        if not (1 <= len(new_bullets) <= 12):
            raise ValueError(
                f"Bullet count out of range for experience block {e_idx + 1}: "
                f"expected 1-12, got {len(new_bullets)}."
            )
        exp_lines.append("")
        new_role = (exp_roles[e_idx] if e_idx < len(exp_roles) else "").strip()
        date_suffix = meta_hdr.get("header_date_suffix") or (orig_exp.header_date_suffix if orig_exp else "")
        if new_role and date_suffix:
            exp_lines.append(
                f"\\subsection{{{markdown_inline_to_latex(new_role, allow_bold=False)}{date_suffix}}}"
            )
        elif meta_hdr.get("header_line"):
            exp_lines.append(meta_hdr["header_line"])
        elif orig_exp is not None:
            exp_lines.append(orig_exp.header_line)

        company_line = meta_hdr.get("company_line") or (orig_exp.company_line if orig_exp else "")
        if company_line:
            exp_lines.append(company_line)

        new_sum = (
            exp_summaries[e_idx]
            if e_idx < len(exp_summaries)
            else (orig_exp.summary if orig_exp else "")
        ).strip()
        if new_sum:
            sum_tex = _normalize_summary_latex(new_sum)
            if sum_tex:
                sp = orig_exp.summary_prefix if orig_exp else default_sum_prefix
                ss = default_sum_suffix if master_shell else (orig_exp.summary_suffix if orig_exp else default_sum_suffix)
                exp_lines.append(f"{sp}{sum_tex}{ss}")
        exp_lines.append(r"\begin{itemize}")
        for b in new_bullets:
            exp_lines.append(f"    \\item {markdown_inline_to_latex(b, allow_bold=True)}")
        exp_lines.append(r"\end{itemize}")
    exp_part = "\n".join(exp_lines)

    # ACHIEVEMENTS (editable wording, count 4-6, & order, preserving verified inline \href links)
    ach_min = bd.achievements_min
    ach_max = bd.achievements_max
    achievements_header = master_shell["achievements_header"] if master_shell else template.achievements_header
    if content.achievements and (ach_min <= len(content.achievements) <= ach_max):
        ach_lines = [achievements_header, r"\begin{itemize}"]
        for ach_text in content.achievements:
            ach_lines.append(
                f"    \\item {markdown_inline_to_latex(ach_text, restore_links=template.achievement_links, allow_bold=True)}"
            )
        ach_lines.append(r"\end{itemize}")
        achievements_part = "\n".join(ach_lines)
    elif (
        content.achievements_order
        and template.achievement_items
        and len(content.achievements_order) == len(template.achievement_items)
        and set(content.achievements_order) == set(range(len(template.achievement_items)))
    ):
        ach_lines = [achievements_header, r"\begin{itemize}"]
        for idx in content.achievements_order:
            ach_lines.append(f"    \\item {template.achievement_items[idx]}")
        ach_lines.append(r"\end{itemize}")
        achievements_part = "\n".join(ach_lines)
    else:
        achievements_part = template.achievements_block

    # PROJECTS (2-4 distinct projects, 2-6 bullets each)
    projects_header = master_shell["projects_header"] if master_shell else template.projects_header
    proj_lines = [projects_header]
    default_sum_prefix = template.projects[0].summary_prefix if template.projects else r"\noindent{\small "
    default_sum_suffix = (
        master_shell["proj_summary_suffix"]
        if master_shell
        else (template.projects[0].summary_suffix if template.projects else r"}\par\vspace{\ProjSummaryGap}")
    )
    for p_idx, new_proj in enumerate(content.projects):
        orig_proj = template.projects[p_idx] if p_idx < len(template.projects) else template.projects[-1]
        header_prefix = str(new_proj.get("header_prefix") or orig_proj.header_prefix).strip()
        if header_prefix.endswith("-"):
            header_prefix = header_prefix + " "
        new_tech = str(new_proj.get("tech_stack") or orig_proj.tech_stack).strip()
        new_summary = str(new_proj.get("summary") or orig_proj.summary or "").strip()
        new_bullets = list(new_proj.get("bullets") or [])
        sum_prefix = str(new_proj.get("summary_prefix") or default_sum_prefix)
        sum_suffix = default_sum_suffix if master_shell else str(new_proj.get("summary_suffix") or default_sum_suffix)
        inline_links = (
            dict(new_proj["inline_links"])
            if "inline_links" in new_proj and isinstance(new_proj["inline_links"], dict)
            else orig_proj.inline_links
        )
        if not (2 <= len(new_bullets) <= 6):
            raise ValueError(
                f"Bullet count out of range for project slot {p_idx + 1}: "
                f"expected 2-6, got {len(new_bullets)}."
            )
        proj_lines.append("")
        if new_tech or " - " in header_prefix:
            proj_lines.append(f"{header_prefix}{markdown_inline_to_latex(new_tech, allow_bold=False)}}}")
        else:
            proj_lines.append(header_prefix + "}")
        if new_summary:
            psum_tex = _normalize_summary_latex(new_summary)
            if psum_tex:
                proj_lines.append(f"{sum_prefix}{psum_tex}{sum_suffix}")
        proj_lines.append(r"\begin{itemize}")
        for b in new_bullets:
            proj_lines.append(
                f"    \\item {markdown_inline_to_latex(b, restore_links=inline_links, allow_bold=True)}"
            )
        proj_lines.append(r"\end{itemize}")
    proj_part = "\n".join(proj_lines)

    education_block = (
        master_shell["education_block"]
        if (master_shell and master_shell.get("education_block"))
        else template.education_block
    )
    section_blocks = {
        "SKILLS": skills_part,
        "WORK EXPERIENCE": f"% --- WORK EXPERIENCE ---\n{exp_part}",
        "EDUCATION": f"% --- EDUCATION ---\n{education_block}",
        "ACHIEVEMENTS": f"% --- ACHIEVEMENTS ---\n{achievements_part}",
        "PROJECTS": f"% --- PROJECTS ---\n{proj_part}",
    }
    ordered_names = content.section_order or template.section_order or list(section_blocks.keys())
    if set(ordered_names) != set(section_blocks.keys()) or len(ordered_names) != len(section_blocks):
        ordered_names = list(section_blocks.keys())

    trailing = master_shell["trailing"] if master_shell else template.trailing
    sections_joined = "\n\n".join(section_blocks[name] for name in ordered_names)
    return (
        f"{preamble}\n"
        f"{header_part}"
        f"{sections_joined}\n\n"
        f"{trailing}"
    )


def render_template_latex(template: ResumeTemplate, content: ResumeContentSlots) -> str:
    """Render updated text slots in clean LuaLaTeX inheriting the standard master template."""
    from profile_store import get_master_resume_template_path

    master_shell: Optional[Dict[str, str]] = None
    if get_master_resume_template_path().is_file():
        master_shell = extract_master_template_shell()
    return _render_template_latex_with_shell(template, content, master_shell)


def template_to_prompt_payload(template: ResumeTemplate) -> Dict[str, object]:
    """Serialize template slots into a compact JSON schema."""
    ach_texts = (
        template.achievement_plain_items
        if len(template.achievement_plain_items) == len(template.achievement_items)
        else [
            re.sub(r"\\href\{[^}]+\}\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}", r"\1", it)
            for it in template.achievement_items
        ]
    )
    return {
        "section_order": list(template.section_order),
        "headline": template.headline,
        "skills": [
            {"label": s.label, "value": s.value, "target_chars": len(s.value)}
            for s in template.skills
        ],
        "experience": [
            {
                "company": e.company_hint,
                "role": e.role_title,
                "summary": e.summary,
                "bullets": [
                    {"text": b, "target_chars": l}
                    for b, l in zip(e.bullets, e.target_lengths)
                ],
            }
            for e in template.experiences
        ],
        "achievements": [
            {"index": idx, "text": txt}
            for idx, txt in enumerate(ach_texts)
        ],
        "projects": [
            {
                "title": p.title,
                "year": p.year,
                "tech_stack": p.tech_stack,
                "summary": p.summary,
                "bullets": [
                    {"text": b, "target_chars": l}
                    for b, l in zip(p.bullets, p.target_lengths)
                ],
            }
            for p in template.projects
        ],
    }
