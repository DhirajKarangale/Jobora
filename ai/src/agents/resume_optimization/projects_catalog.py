"""Structured project catalog backed directly by `profile/core/projects.json` via `profile_store`."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Dict, List, Optional

from profile_store import load_profile_bundle


@dataclass(frozen=True)
class CatalogProject:
    title: str
    year: str
    url: str
    default_tech_stack: str
    summary: str
    highlights: List[str]
    inline_links: Dict[str, str] = field(default_factory=dict)
    tech_labels: List[str] = field(default_factory=list)
    skill_ids: List[str] = field(default_factory=list)
    metric_refs: List[str] = field(default_factory=list)
    priority: int = 99
    track_tags: List[str] = field(default_factory=list)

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


def get_project_catalog() -> Dict[str, CatalogProject]:
    """Return `{title_lower: CatalogProject}` built directly from `profile/core/projects.json`."""
    bundle = load_profile_bundle()
    catalog: Dict[str, CatalogProject] = {}
    for proj in sorted(bundle.projects.projects, key=lambda p: p.priority):
        primary_url = proj.urls.get(proj.primary_url_key) or (
            next(iter(proj.urls.values())) if proj.urls else ""
        )
        inline_links = {
            il.label: rf"\href{{{il.url}}}{{\textbf{{\underLine{{{il.label}}}}}}}"
            for il in proj.inline_links
        }
        catalog[proj.title.strip().lower()] = CatalogProject(
            title=proj.title,
            year=proj.year,
            url=primary_url,
            default_tech_stack=proj.default_tech_stack,
            summary=proj.summary,
            highlights=[h.text for h in proj.highlights],
            inline_links=inline_links,
            tech_labels=list(proj.tech_labels),
            skill_ids=list(proj.skill_ids),
            metric_refs=list(proj.metric_refs),
            priority=proj.priority,
            track_tags=list(proj.track_tags),
        )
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
        if (
            key in norm
            or norm in key
            or title_low == norm
            or (key_clean and (key_clean in norm_clean or norm_clean in key_clean))
        ):
            return proj
    return None


def build_project_catalog_prompt_payload() -> List[Dict[str, object]]:
    catalog = get_project_catalog()
    return [
        {
            "title": proj.title,
            "year": proj.year,
            "default_tech_stack": proj.default_tech_stack,
            "tech_labels": list(proj.tech_labels),
            "summary": proj.summary,
            "highlights": list(proj.highlights),
            "inline_links": list(proj.inline_links.keys()),
            "metric_refs": list(proj.metric_refs),
            "priority": proj.priority,
            "track_tags": list(proj.track_tags),
        }
        for proj in catalog.values()
    ]


def __getattr__(name: str):
    if name == "PROJECT_CATALOG":
        return get_project_catalog()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
