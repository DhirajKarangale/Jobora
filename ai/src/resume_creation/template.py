import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class SkillSlot:
    label: str
    value: str
    prefix_raw: str = ""  # exact raw prefix like "\item \textbf{Agentic AI:} "


@dataclass
class ExperienceSlot:
    header_line: str
    company_hint: str
    bullets: List[str]
    target_lengths: List[int] = field(default_factory=list)


@dataclass
class ProjectSlot:
    header_prefix: str  # e.g. "\subsection{\href{...}{\underLine{Customer 360}} \normalfont\small (2026) - "
    title: str
    tech_stack: str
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
    achievements_block: str
    projects_header: str
    projects: List[ProjectSlot]
    education_block: str
    trailing: str


@dataclass
class ResumeContentSlots:
    headline: str
    skills: List[Tuple[str, str]]  # (label, plain/markdown-bold value)
    experiences: List[List[str]]   # bullet lists matching template.experiences lengths
    projects: List[Dict[str, object]]  # [{"tech_stack": str, "bullets": list[str], optional "header_prefix": str, optional "inline_links": dict}]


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
        url = m.group(1)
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
    text = text.replace(r"\textless ", "<").replace(r"\textless", "<")
    text = text.replace(r"\textgreater ", ">").replace(r"\textgreater", ">")
    text = text.replace(r"\%", "%").replace(r"\&", "&").replace(r"\$", "$").replace(r"\_", "_").replace(r"\#", "#")
    text = re.sub(r"\s+", " ", text).strip()
    return text, links


def _escape_latex_plain(text: str) -> str:
    """Escape plain text characters safely for LuaLaTeX without breaking existing commands."""
    # Protect placeholders for textless/textgreater
    text = text.replace("<", "\x00LT\x00").replace(">", "\x00GT\x00")
    replacements = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    out = []
    for ch in text:
        out.append(replacements.get(ch, ch))
    res = "".join(out)
    res = res.replace("\x00LT\x00", r"\textless ").replace("\x00GT\x00", r"\textgreater ")
    return res


def markdown_inline_to_latex(
    text: str,
    restore_links: Optional[Dict[str, str]] = None,
    allow_bold: bool = True,
) -> str:
    """Deterministically convert plain text (with optional **bold** markers) into safe LuaLaTeX."""
    cleaned = str(text or "")
    cleaned = cleaned.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    cleaned = cleaned.replace("\u2019", "'").replace("\u2018", "'")
    cleaned = cleaned.replace("\u201c", '"').replace("\u201d", '"')
    cleaned = cleaned.replace("\u2013", "-").replace("\u2014", "-")
    cleaned = cleaned.replace("\u00a0", " ")
    cleaned = re.sub(r"[\U00010000-\U0010ffff]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    # Strip accidental raw LaTeX bold/href wrappers if an LLM leaked them despite instructions
    cleaned = re.sub(r"\\textbf\{([^{}]+)\}", r"**\1**", cleaned)
    cleaned = re.sub(r"\\(?:emph|underline|underLine|mbox)\{([^{}]+)\}", r"\1", cleaned)
    cleaned = cleaned.replace(r"\%", "%").replace(r"\&", "&").replace(r"\$", "$").replace(r"\_", "_").replace(r"\#", "#")
    cleaned = cleaned.replace(r"\textless ", "<").replace(r"\textless", "<")
    cleaned = cleaned.replace(r"\textgreater ", ">").replace(r"\textgreater", ">")

    # Convert **bold** segments safely
    if allow_bold:
        segments = re.split(r"(\*\*[^*]+\*\*)", cleaned)
        rendered_parts: List[str] = []
        for seg in segments:
            if seg.startswith("**") and seg.endswith("**") and len(seg) > 4:
                inner = seg[2:-2].strip()
                if inner:
                    rendered_parts.append(r"\textbf{" + _escape_latex_plain(inner) + "}")
            elif seg:
                rendered_parts.append(_escape_latex_plain(seg.replace("**", "")))
        latex = "".join(rendered_parts)
    else:
        latex = _escape_latex_plain(cleaned.replace("**", ""))

    # Restore exact original inline hyperlinks (e.g. satyamark-react npm link)
    if restore_links:
        for plain_label, raw_href in restore_links.items():
            escaped_label = _escape_latex_plain(plain_label)
            bold_label = r"\textbf{" + escaped_label + "}"
            if bold_label in latex:
                latex = latex.replace(bold_label, raw_href, 1)
            elif escaped_label in latex:
                latex = latex.replace(escaped_label, raw_href, 1)

    return latex


def _plain_length(text: str) -> int:
    return len(re.sub(r"\*\*", "", text).strip())


def parse_resume_template(profile_name: str, raw_latex: str) -> ResumeTemplate:
    """Parse one of the original LaTeX resume templates into strict structural slots."""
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
    for req in ("SKILLS", "EXPERIENCE", "ACHIEVEMENTS", "PROJECTS", "EDUCATION"):
        if req not in bounds:
            raise ValueError(f"Template '{profile_name}' missing required section '{req}'.")

    # Header block (before \section{SKILLS})
    header_raw = body[: bounds["SKILLS"][0]]
    hl_match = re.search(
        r"^(.*?\\fontsize\{[^}]+\}\{[^}]+\}\\selectfont\s*)([^}]+)(\}.*)$",
        header_raw,
        flags=re.MULTILINE,
    )
    if not hl_match:
        raise ValueError(f"Template '{profile_name}' missing headline \\fontsize...\\selectfont line.")
    hl_line_start = hl_match.start()
    hl_line_end = hl_match.end()
    headline_prefix = header_raw[:hl_line_start] + hl_match.group(1)
    headline = hl_match.group(2).replace(r"\&", "&").strip()
    headline_suffix = hl_match.group(3)
    contact_block = header_raw[hl_line_end:]

    # SKILLS block (exact slot count & bold labels)
    skills_raw = body[bounds["SKILLS"][0] : bounds["SKILLS"][1]]
    skills_header = bounds["SKILLS"][2]
    skill_items_raw = _extract_itemize_items(skills_raw)
    skills: List[SkillSlot] = []
    for item in skill_items_raw:
        m = re.match(r"\\textbf\{([^}]+)\}\s*(.*)$", item, flags=re.DOTALL)
        if m:
            label = m.group(1).replace(r"\&", "&").strip()
            val_plain, _ = _latex_inline_to_plain_bold(m.group(2))
            skills.append(SkillSlot(label=label, value=val_plain.replace("**", ""), prefix_raw=m.group(1)))
        else:
            val_plain, _ = _latex_inline_to_plain_bold(item)
            skills.append(SkillSlot(label="", value=val_plain.replace("**", ""), prefix_raw=""))

    # EXPERIENCE blocks (keep exact \subsection headers & exact bullet counts)
    exp_raw = body[bounds["EXPERIENCE"][0] : bounds["EXPERIENCE"][1]]
    exp_header = bounds["EXPERIENCE"][2]
    exp_matches = list(re.finditer(r"^\\subsection\{.*$", exp_raw, flags=re.MULTILINE))
    experiences: List[ExperienceSlot] = []
    for i, m in enumerate(exp_matches):
        sub_start = m.end()
        sub_end = exp_matches[i + 1].start() if i + 1 < len(exp_matches) else len(exp_raw)
        sub_block = exp_raw[sub_start:sub_end]
        header_line = m.group(0).strip()
        company_hint = re.sub(r"^\\subsection\{([^,\\]+).*$", r"\1", header_line).strip()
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
                company_hint=company_hint,
                bullets=bullets,
                target_lengths=lengths,
            )
        )

    # ACHIEVEMENTS (kept 100% verbatim)
    achievements_block = body[bounds["ACHIEVEMENTS"][0] : bounds["ACHIEVEMENTS"][1]].strip()

    # PROJECTS blocks (preserve exact count, \href/\underLine titles, and bullet counts)
    proj_raw = body[bounds["PROJECTS"][0] : bounds["PROJECTS"][1]]
    proj_header = bounds["PROJECTS"][2]
    proj_matches = list(re.finditer(r"^\\subsection\{.*$", proj_raw, flags=re.MULTILINE))
    projects: List[ProjectSlot] = []
    for i, m in enumerate(proj_matches):
        sub_start = m.end()
        sub_end = proj_matches[i + 1].start() if i + 1 < len(proj_matches) else len(proj_raw)
        sub_block = proj_raw[sub_start:sub_end]
        header_line = m.group(0).strip()

        # Split "\subsection{... (YYYY) - " + tech_stack + "}"
        hm = re.match(r"^(\\subsection\{.*?\(\d{4}\)\s*-\s*)([^}]*)\}\s*$", header_line)
        if hm:
            header_prefix = hm.group(1)
            tech_stack = hm.group(2).replace(r"\&", "&").strip()
        else:
            header_prefix = header_line[:-1] if header_line.endswith("}") else header_line
            tech_stack = ""

        title_m = re.search(r"\\underLine\{([^}]+)\}", header_line)
        title = title_m.group(1).replace(r"\&", "&").strip() if title_m else f"Project {i + 1}"

        items_raw = _extract_itemize_items(sub_block)
        bullets = []
        lengths = []
        inline_links: Dict[str, str] = {}
        for it in items_raw:
            plain_b, b_links = _latex_inline_to_plain_bold(it)
            bullets.append(plain_b)
            lengths.append(_plain_length(plain_b))
            inline_links.update(b_links)

        projects.append(
            ProjectSlot(
                header_prefix=header_prefix,
                title=title,
                tech_stack=tech_stack,
                bullets=bullets,
                target_lengths=lengths,
                inline_links=inline_links,
            )
        )

    # EDUCATION (kept 100% verbatim)
    education_block = body[bounds["EDUCATION"][0] : bounds["EDUCATION"][1]].strip()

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
        achievements_block=achievements_block,
        projects_header=proj_header,
        projects=projects,
        education_block=education_block,
        trailing=trailing,
    )


def render_template_latex(template: ResumeTemplate, content: ResumeContentSlots) -> str:
    """Render updated plain/bold text slots strictly inside the original LaTeX template format."""
    if len(content.skills) != len(template.skills):
        raise ValueError(
            f"Skills count mismatch: expected {len(template.skills)}, got {len(content.skills)}."
        )
    if len(content.experiences) != len(template.experiences):
        raise ValueError(
            f"Experience block count mismatch: expected {len(template.experiences)}, got {len(content.experiences)}."
        )
    if len(content.projects) != len(template.projects):
        raise ValueError(
            f"Project count mismatch: expected {len(template.projects)}, got {len(content.projects)}."
        )

    # Header (exact original layout & contact links)
    headline_tex = markdown_inline_to_latex(content.headline or template.headline, allow_bold=False)
    header_part = f"{template.headline_prefix}{headline_tex}{template.headline_suffix}{template.contact_block}"

    # SKILLS (exact count, strictly locked \textbf{Label:} formatting)
    skill_lines = [template.skills_header, template.skills_open]
    for orig_slot, (new_label, new_val) in zip(template.skills, content.skills):
        label_clean = (orig_slot.label or new_label or "").strip()
        if label_clean and not label_clean.endswith(":"):
            label_clean += ":"
        label_tex = _escape_latex_plain(label_clean) if label_clean else ""
        val_tex = markdown_inline_to_latex(new_val or orig_slot.value, allow_bold=False)
        if label_tex:
            skill_lines.append(f"    \\item \\textbf{{{label_tex}}} {val_tex}")
        else:
            skill_lines.append(f"    \\item {val_tex}")
    skill_lines.append(template.skills_close)
    skills_part = "\n".join(skill_lines)

    # EXPERIENCE (exact original \subsection headers & exact bullet count)
    exp_lines = [template.experience_header]
    for orig_exp, new_bullets in zip(template.experiences, content.experiences):
        if len(new_bullets) != len(orig_exp.bullets):
            raise ValueError(
                f"Bullet count mismatch for '{orig_exp.company_hint}': "
                f"expected {len(orig_exp.bullets)}, got {len(new_bullets)}."
            )
        exp_lines.append("")
        exp_lines.append(orig_exp.header_line)
        exp_lines.append(r"\begin{itemize}")
        for b in new_bullets:
            exp_lines.append(f"    \\item {markdown_inline_to_latex(b, allow_bold=True)}")
        exp_lines.append(r"\end{itemize}")
    exp_part = "\n".join(exp_lines)

    # PROJECTS (exact count, exact \href/\underLine header format, optional verified catalog swap, exact bullet count)
    proj_lines = [template.projects_header]
    for orig_proj, new_proj in zip(template.projects, content.projects):
        header_prefix = str(new_proj.get("header_prefix") or orig_proj.header_prefix).strip()
        new_tech = str(new_proj.get("tech_stack") or orig_proj.tech_stack).strip()
        new_bullets = list(new_proj.get("bullets") or [])
        inline_links = (
            dict(new_proj["inline_links"])
            if "inline_links" in new_proj and isinstance(new_proj["inline_links"], dict)
            else orig_proj.inline_links
        )
        if len(new_bullets) != len(orig_proj.bullets):
            raise ValueError(
                f"Bullet count mismatch for project '{orig_proj.title}': "
                f"expected {len(orig_proj.bullets)}, got {len(new_bullets)}."
            )
        proj_lines.append("")
        if new_tech or " - " in header_prefix:
            proj_lines.append(f"{header_prefix}{markdown_inline_to_latex(new_tech, allow_bold=False)}}}")
        else:
            proj_lines.append(header_prefix + "}")
        proj_lines.append(r"\begin{itemize}")
        for b in new_bullets:
            proj_lines.append(
                f"    \\item {markdown_inline_to_latex(b, restore_links=inline_links, allow_bold=True)}"
            )
        proj_lines.append(r"\end{itemize}")
    proj_part = "\n".join(proj_lines)

    return (
        f"{template.preamble}\n"
        f"{header_part}"
        f"{skills_part}\n\n"
        f"% --- EXPERIENCE ---\n{exp_part}\n\n"
        f"% --- ACHIEVEMENTS ---\n{template.achievements_block}\n\n"
        f"% --- PROJECTS ---\n{proj_part}\n\n"
        f"% --- EDUCATION ---\n{template.education_block}\n\n"
        f"{template.trailing}"
    )


def template_to_prompt_payload(template: ResumeTemplate) -> Dict[str, object]:
    """Serialize template slots into a compact JSON schema with exact length targets."""
    return {
        "headline": template.headline,
        "skills": [
            {"label": s.label, "value": s.value, "target_chars": len(s.value)}
            for s in template.skills
        ],
        "experience": [
            {
                "company": e.company_hint,
                "bullets": [
                    {"text": b, "target_chars": l}
                    for b, l in zip(e.bullets, e.target_lengths)
                ],
            }
            for e in template.experiences
        ],
        "projects": [
            {
                "title": p.title,
                "tech_stack": p.tech_stack,
                "bullets": [
                    {"text": b, "target_chars": l}
                    for b, l in zip(p.bullets, p.target_lengths)
                ],
            }
            for p in template.projects
        ],
    }
