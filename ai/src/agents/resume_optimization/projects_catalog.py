from dataclasses import dataclass, field
import os
import re
from typing import Dict, List, Optional, Tuple

from agents.resume_optimization.template import parse_resume_template
from utils.profile_parser import PROFILE_DIR, PROFILE_PATH, get_verified_resume_files


@dataclass(frozen=True)
class CatalogProject:
    title: str
    year: str
    url: str
    default_tech_stack: str
    summary: str
    highlights: List[str]
    inline_links: Dict[str, str] = field(default_factory=dict)

    @property
    def header_prefix(self) -> str:
        safe_title = (
            self.title.replace("&", r"\&")
            .replace("%", r"\%")
            .replace("$", r"\$")
            .replace("#", r"\#")
            .replace("_", r"\_")
        )
        year_part = f"({self.year}) - " if self.year else "- "
        return (
            rf"\subsection{{\href{{{self.url}}}{{\underLine{{{safe_title}}}}} "
            rf"\normalfont\small {year_part}"
        )


_CATALOG_CACHE: Dict[str, object] = {
    "signature": None,
    "catalog": None,
}


def _get_source_signature() -> Tuple[Tuple[str, float], ...]:
    resume_files = get_verified_resume_files()
    paths = [PROFILE_PATH] + [
        os.path.join(PROFILE_DIR, fn) for fn, _ in resume_files.values()
    ]
    sig: List[Tuple[str, float]] = []
    for p in paths:
        try:
            sig.append((p, os.path.getmtime(p)))
        except OSError:
            sig.append((p, -1.0))
    return tuple(sig)


def _split_outside_parens(text: str, sep: str = ",") -> List[str]:
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and ch == sep:
            token = "".join(buf).strip()
            if token:
                parts.append(token)
            buf = []
            continue
        buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _build_compact_tech_stack(raw_tech: str, max_len: int = 90) -> str:
    cleaned = raw_tech.strip().rstrip(".")
    if len(cleaned) <= max_len:
        return cleaned
    items = _split_outside_parens(cleaned, ",")
    if not items:
        return cleaned[:max_len].rstrip(", ")
    picked: List[str] = []
    cur_len = 0
    for item in items:
        add_len = len(item) + (2 if picked else 0)
        if picked and cur_len + add_len > max_len:
            break
        picked.append(item)
        cur_len += add_len
    return ", ".join(picked) if picked else items[0][:max_len]


def _extract_links(links_line: str) -> Tuple[str, Dict[str, str]]:
    """Extract primary URL (preferring Live, then GitHub, then first link) and npm inline links."""
    found = re.findall(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", links_line or "")
    primary_url = ""
    inline_links: Dict[str, str] = {}

    for label, url in found:
        lbl_low = label.strip().lower()
        if "live" in lbl_low and not primary_url:
            primary_url = url.strip()
        pkg_match = re.search(r"npmjs\.com/package/([^/?#)\s]+)", url, flags=re.IGNORECASE)
        if pkg_match:
            pkg_name = pkg_match.group(1).strip()
            if pkg_name:
                inline_links[pkg_name] = (
                    rf"\href{{{url.strip()}}}{{\textbf{{\underLine{{{pkg_name}}}}}}}"
                )

    if not primary_url:
        for label, url in found:
            if "github" in label.strip().lower():
                primary_url = url.strip()
                break
    if not primary_url and found:
        primary_url = found[0][1].strip()

    return primary_url, inline_links


def _load_template_project_overrides() -> Dict[str, Dict[str, object]]:
    """Collect any project metadata (URL, year, inline links) directly from the base LaTeX resumes."""
    overrides: Dict[str, Dict[str, object]] = {}
    resume_files = get_verified_resume_files()
    for profile_name, (filename, _) in resume_files.items():
        fp = os.path.join(PROFILE_DIR, filename)
        if not os.path.exists(fp):
            continue
        try:
            with open(fp, "r", encoding="utf-8") as f:
                raw = f.read()
            tpl = parse_resume_template(profile_name, raw)
        except Exception:
            continue
        for proj in tpl.projects:
            key = proj.title.strip().lower()
            entry = overrides.setdefault(key, {"inline_links": {}, "url": "", "year": ""})
            links_map = entry["inline_links"]
            if isinstance(links_map, dict) and proj.inline_links:
                for lk, lv in proj.inline_links.items():
                    links_map.setdefault(lk, lv)
            if not entry["url"]:
                um = re.search(r"\\href\{([^}]+)\}", proj.header_prefix)
                if um:
                    entry["url"] = um.group(1).strip()
            if not entry["year"]:
                ym = re.search(r"\((\d{4})\)", proj.header_prefix)
                if ym:
                    entry["year"] = ym.group(1).strip()
    return overrides


def _parse_projects_from_profile_markdown() -> Dict[str, CatalogProject]:
    """Dynamically parse all projects from Dhiraj_Karangale_Profile.md and base resume templates."""
    if not os.path.exists(PROFILE_PATH):
        return {}

    with open(PROFILE_PATH, "r", encoding="utf-8") as f:
        text = f.read()

    lines = text.splitlines()
    proj_lines: List[str] = []
    in_projects = False
    for line in lines:
        s = line.strip()
        if s.startswith("## "):
            if "project" in s.lower():
                in_projects = True
                continue
            elif in_projects:
                break
        if in_projects:
            proj_lines.append(line)

    # Split into ### project blocks
    blocks: List[Tuple[str, List[str]]] = []
    cur_header = ""
    cur_body: List[str] = []
    for line in proj_lines:
        s = line.strip()
        if s.startswith("### "):
            if cur_header:
                blocks.append((cur_header, cur_body))
            cur_header = s[4:].strip()
            cur_body = []
        elif cur_header:
            cur_body.append(line)
    if cur_header:
        blocks.append((cur_header, cur_body))

    tpl_overrides = _load_template_project_overrides()
    catalog: Dict[str, CatalogProject] = {}

    for header, body in blocks:
        # Format: "Title — Subtitle (Date)" or "Title - Subtitle (Date)"
        year = ""
        ym = re.search(r"\(([^)]*(?:19|20)\d{2}[^)]*)\)\s*$", header)
        if ym:
            y_digits = re.findall(r"(?:19|20)\d{2}", ym.group(1))
            if y_digits:
                year = y_digits[-1]
            header_no_date = header[: ym.start()].strip()
        else:
            header_no_date = header

        title = re.split(r"\s+[\u2014\u2013-]\s+", header_no_date, maxsplit=1)[0].strip()
        if not title:
            continue

        summary_parts: List[str] = []
        highlights: List[str] = []
        tech_raw = ""
        links_line = ""
        mode = "summary"

        for raw_ln in body:
            s = raw_ln.strip()
            if not s or s == "---":
                continue
            s_low = s.lower()
            if s_low.startswith("**highlights:**"):
                mode = "highlights"
                rest = s[len("**highlights:**") :].strip()
                if rest:
                    highlights.append(rest.rstrip("\\").strip())
                continue
            if s_low.startswith("**tech:**") or s_low.startswith("**tech stack:**"):
                mode = "tech"
                tech_raw = re.sub(r"^\*\*tech(?:\s+stack)?:\*\*\s*", "", s, flags=re.IGNORECASE).strip()
                continue
            if s_low.startswith("**links:**"):
                mode = "links"
                links_line += " " + s
                continue

            if mode == "summary":
                if not s.startswith(("-", "*")):
                    summary_parts.append(s.rstrip("\\").strip())
            elif mode == "highlights":
                if s.startswith(("-", "*")):
                    bullet = re.sub(r"^[-*]\s+", "", s).rstrip("\\").strip()
                    if bullet:
                        highlights.append(bullet)
            elif mode == "tech":
                tech_raw = f"{tech_raw} {s}".strip()
            elif mode == "links":
                links_line += " " + s

        summary = re.sub(r"\s+", " ", " ".join(summary_parts)).strip()
        primary_url, inline_links = _extract_links(links_line)

        key = title.lower()
        override = tpl_overrides.get(key)
        if override:
            if not primary_url and override.get("url"):
                primary_url = str(override["url"])
            if not year and override.get("year"):
                year = str(override["year"])
            ov_links = override.get("inline_links")
            if isinstance(ov_links, dict):
                for lk, lv in ov_links.items():
                    inline_links.setdefault(lk, lv)

        default_tech = _build_compact_tech_stack(tech_raw, max_len=86) if tech_raw else ""
        if not highlights and summary:
            highlights = [summary]

        catalog[key] = CatalogProject(
            title=title,
            year=year,
            url=primary_url,
            default_tech_stack=default_tech,
            summary=summary or (highlights[0] if highlights else ""),
            highlights=highlights,
            inline_links=inline_links,
        )

    return catalog


def get_project_catalog() -> Dict[str, CatalogProject]:
    sig = _get_source_signature()
    if _CATALOG_CACHE["signature"] == sig and isinstance(_CATALOG_CACHE["catalog"], dict):
        return _CATALOG_CACHE["catalog"]
    catalog = _parse_projects_from_profile_markdown()
    _CATALOG_CACHE["signature"] = sig
    _CATALOG_CACHE["catalog"] = catalog
    return catalog


def lookup_catalog_project(name: str) -> Optional[CatalogProject]:
    catalog = get_project_catalog()
    norm = (name or "").replace(r"\&", "&").replace(r"\%", "%").replace(r"\_", "_").strip().lower()
    if not norm:
        return None
    if norm in catalog:
        return catalog[norm]
    norm_clean = re.sub(r"[^a-z0-9]+", " ", norm.replace("&", " and ")).strip()
    for key, proj in catalog.items():
        title_low = proj.title.lower()
        key_clean = re.sub(r"[^a-z0-9]+", " ", title_low.replace("&", " and ")).strip()
        if key in norm or norm in key or title_low == norm or (key_clean and (key_clean in norm_clean or norm_clean in key_clean)):
            return proj
    return None


def build_project_catalog_prompt_payload() -> List[Dict[str, object]]:
    catalog = get_project_catalog()
    return [
        {
            "title": proj.title,
            "year": proj.year,
            "default_tech_stack": proj.default_tech_stack,
            "summary": proj.summary,
            "highlights": list(proj.highlights),
            "inline_links": list(proj.inline_links.keys()),
        }
        for proj in catalog.values()
    ]


def __getattr__(name: str):
    if name == "PROJECT_CATALOG":
        return get_project_catalog()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
