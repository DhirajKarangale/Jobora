import os
import re
import json
from typing import Dict, Any, List, Set

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "rules_config.json")
PROFILE_PATH = os.path.abspath(
    os.path.join(BASE_DIR, "..", "..", "profile", "Dhiraj_Karangale_Profile.md")
)
PROFILE_DIR = os.path.abspath(
    os.path.join(BASE_DIR, "..", "..", "profile")
)

_NOISE_SKILL_TOKENS = {
    "--", "---", "and", "or", "with", "for", "the", "via", "using", "based",
    "tools", "tool", "apis", "api", "data", "flow", "boot", "face", "run",
    "sdk", "pub", "sub", "unit", "seed", "meta", "analyze", "o1", "17", "19", "21",
    "3.5", "3.7", "2.0", "012"
}


def load_rules_config() -> Dict[str, Any]:
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def load_candidate_profile_text() -> str:
    if os.path.exists(PROFILE_PATH):
        with open(PROFILE_PATH, "r", encoding="utf-8") as f:
            return f.read()
    return ""


def _extract_section_lines(lines: List[str], section_header: str) -> List[str]:
    """Extract all content lines under a ## section header until the next ## section."""
    result = []
    in_section = False
    for line in lines:
        line_s = line.strip()
        if line_s.startswith("## ") and section_header.lower() in line_s.lower():
            in_section = True
            continue
        elif line_s.startswith("## ") and in_section:
            break
        if in_section:
            result.append(line)
    return result


def _extract_bullet_items(lines: List[str]) -> List[str]:
    """Extract bullet point items from lines (lines starting with - or *)."""
    items = []
    for line in lines:
        line_s = line.strip()
        if line_s.startswith("-") or line_s.startswith("*"):
            text = line_s.lstrip("-* ").strip()
            if text:
                items.append(text)
    return items


def _extract_experience_evidence(profile_text: str) -> List[str]:
    """Extract professional experience bullet points as evidence of what the candidate has done."""
    lines = profile_text.splitlines()
    exp_lines = _extract_section_lines(lines, "Professional Experience")
    raw_items = _extract_bullet_items(exp_lines)

    metadata_prefixes = ["duration:", "employment:", "location:", "**duration", "**employment", "**location"]
    evidence = []
    for item in raw_items:
        item_lower = item.lower().strip().rstrip("\\").strip()
        if item_lower.startswith("**") or item_lower.endswith("**"):
            continue
        if any(item_lower.startswith(prefix) for prefix in metadata_prefixes):
            continue
        if re.match(r"^(duration|employment|location|tech|highlights|links)\b", item_lower):
            continue
        if len(item_lower) < 20:
            continue
        clean_item = item.rstrip("\\").strip()
        if clean_item:
            evidence.append(clean_item)

    return evidence


def _extract_project_evidence(profile_text: str) -> List[str]:
    """Extract project descriptions as evidence of candidate's capabilities."""
    lines = profile_text.splitlines()
    proj_lines = _extract_section_lines(lines, "Projects")

    evidence = []
    current_project = None

    for line in proj_lines:
        line_s = line.strip()
        if line_s.startswith("### "):
            current_project = line_s.lstrip("# ").strip()
        elif current_project and (line_s.startswith("-") or line_s.startswith("*")):
            text = line_s.lstrip("-* ").strip()
            if not text:
                continue
            text_lower = text.lower().rstrip("\\").strip()
            if text.startswith("http") or text.startswith("Live:") or text.startswith("GitHub:") or text.startswith("npm:"):
                continue
            if text_lower.startswith("**") or text_lower.endswith("**"):
                continue
            if re.match(r"^(tech|highlights|links|live|github|npm)\b", text_lower):
                continue
            if len(text_lower) < 20:
                continue
            evidence.append(f"[{current_project}] {text.rstrip(chr(92)).strip()}")

    return evidence


def build_evidence_summary(profile_text: str) -> str:
    """Build a concise evidence summary from the candidate's professional experience and projects."""
    exp_evidence = _extract_experience_evidence(profile_text)
    proj_evidence = _extract_project_evidence(profile_text)

    parts = []
    if exp_evidence:
        parts.append("PROFESSIONAL EXPERIENCE EVIDENCE:")
        for item in exp_evidence:
            parts.append(f"  - {item}")

    if proj_evidence:
        parts.append("\nPROJECT EXPERIENCE EVIDENCE:")
        for item in proj_evidence:
            parts.append(f"  - {item}")

    return "\n".join(parts)


def build_compact_profile_summary(profile_text: str) -> str:
    """Build a compact, token-efficient candidate summary (~2-3k tokens) from the full profile markdown.

    Preserves all skills, experience duration/roles, tech stacks, target roles, and employment
    preferences without blowing past Groq's 8,000 TPM limit.
    """
    if not profile_text or not profile_text.strip():
        return ""

    lines = profile_text.splitlines()
    sections: List[str] = []

    # 1. Professional Summary (condensed: first paragraph + Core strengths line)
    summary_lines = [l.strip() for l in _extract_section_lines(lines, "Professional Summary") if l.strip() and l.strip() != "---"]
    if summary_lines:
        kept_summary = []
        for idx, sl in enumerate(summary_lines):
            if idx == 0:
                kept_summary.append(sl[:450].rsplit(".", 1)[0] + "." if len(sl) > 450 and "." in sl[:450] else sl)
            elif sl.lower().startswith("core strengths:"):
                kept_summary.append(sl)
        if kept_summary:
            sections.append("## Professional Summary\n" + "\n".join(kept_summary))

    # 2. Core Technical Skills (keep complete category lines)
    skills_lines = [l.strip() for l in _extract_section_lines(lines, "Core Technical Skills") if l.strip() and l.strip() != "---"]
    if skills_lines:
        sections.append("## Core Technical Skills\n" + "\n".join(skills_lines))

    # 3. Professional Experience (titles, durations, project headings, tech stacks — omit verbose prose)
    exp_lines = _extract_section_lines(lines, "Professional Experience")
    compact_exp: List[str] = []
    for l in exp_lines:
        ls = l.strip()
        if not ls or ls == "---":
            continue
        if ls.startswith("### ") or ls.startswith("#### ") or ls.startswith("**Duration:") or ls.startswith("**Employment:") or ls.startswith("**Tech Stack:") or ls.startswith("**Recognition:"):
            compact_exp.append(ls)
    if compact_exp:
        sections.append("## Professional Experience (Highlights)\n" + "\n".join(compact_exp))

    # 4. Notable Projects (title + **Tech:** lines only)
    proj_lines = _extract_section_lines(lines, "Notable Projects")
    compact_proj: List[str] = []
    for l in proj_lines:
        ls = l.strip()
        if ls.startswith("### ") or ls.startswith("**Tech:**"):
            compact_proj.append(ls)
    if compact_proj:
        sections.append("## Key Projects & Tech\n" + "\n".join(compact_proj))

    # 5. Education, Target Roles, Employment Preferences
    for header in ("Education", "Target Roles", "Employment Preferences"):
        sec_lines = [l.strip() for l in _extract_section_lines(lines, header) if l.strip() and l.strip() != "---"]
        if sec_lines:
            sections.append(f"## {header}\n" + "\n".join(sec_lines))

    return "\n\n".join(sections)


def _strip_latex(content: str) -> str:
    """Convert a LaTeX resume file into clean, compact plain text."""
    body_start = content.find(r"\begin{document}")
    if body_start != -1:
        content = content[body_start + len(r"\begin{document}"):]
    content = content.replace(r"\end{document}", "")

    # Remove comments, line breaks, math separators, and header before Summary
    content = re.sub(r"(?m)^%.*$", "", content)
    summary_idx = content.find(r"\section{Professional Summary}")
    if summary_idx != -1:
        content = content[summary_idx:]

    # Extract readable text from \href{url}{label} and formatting macros
    content = re.sub(r"\\href\{[^}]*\}\{([^}]*)\}", r"\1", content)
    content = re.sub(r"\\section\{([^}]*)\}", r"\n## \1\n", content)
    content = re.sub(r"\\subsection\{([^}]*)\}", r"\n### \1\n", content)
    content = re.sub(r"\\textbf\{([^}]*)\}", r"\1", content)
    content = re.sub(r"\\emph\{([^}]*)\}", r"\1", content)
    content = re.sub(r"\\underline\{([^}]*)\}", r"\1", content)
    content = re.sub(r"\\texttt\{([^}]*)\}", r"\1", content)
    content = content.replace(r"\&", "&").replace(r"\%", "%").replace("--", "-")
    content = re.sub(r"\\(?:begin|end)\{[^}]*\}", "", content)
    content = re.sub(r"\\(?:hspace\*?|vspace|enskip|normalfont|footnotesize|small|large|Huge|scshape|bfseries|item)\b", " ", content)
    content = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^}]*\})?", " ", content)
    content = re.sub(r"\\\\|\$\s*\$", " ", content)
    content = re.sub(r"[{}|]", " ", content)
    content = re.sub(r"[ \t]+", " ", content)
    content = re.sub(r"\n{3,}", "\n\n", content)
    return content.strip()


def load_clean_resumes() -> str:
    """Load and clean the two active resumes for token-efficient resume selection."""
    resume_files = {
        "AI": "Resume_DhirajKarangale_AI.txt",
        "FullStack": "Resume_DhirajKarangale_FullStack.txt",
    }
    combined_parts: List[str] = []
    for name, filename in resume_files.items():
        filepath = os.path.join(PROFILE_DIR, filename)
        if os.path.exists(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                raw_content = f.read()
            cleaned = _strip_latex(raw_content)
            desc = (
                "AI Full-Stack (Python + FastAPI + LangChain/LangGraph + Agentic AI + RAG + React + Node.js)"
                if name == "AI"
                else "Full-Stack Software Engineering (React + TypeScript + Node.js + Java/Spring Boot + Microservices + PostgreSQL/MySQL)"
            )
            combined_parts.append(f"--- RESUME: {name} ({desc}) ---\n{cleaned}")
    return "\n\n".join(combined_parts)


def _clean_skill_token(raw_item: str) -> str:
    """Normalize a single skill phrase and discard formatting/numeric noise."""
    cleaned = re.sub(r"[`*_]", "", raw_item).strip().strip(".").lower()
    # Strip unmatched leading/trailing parentheses from split fragments like "19)" or "(17"
    if "(" in cleaned and ")" not in cleaned:
        cleaned = cleaned.replace("(", "").strip()
    if ")" in cleaned and "(" not in cleaned:
        cleaned = cleaned.replace(")", "").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned or len(cleaned) < 2:
        return ""
    if cleaned in _NOISE_SKILL_TOKENS:
        return ""
    # Skip pure version numbers or counts (e.g., '17', '3.5', '1000+')
    if re.fullmatch(r"[\d.\-+/%()]+", cleaned):
        return ""
    return cleaned


def _add_skill_phrases(skills: Set[str], item: str) -> None:
    """Add a skill phrase and its slash/parenthetical variants without splitting words arbitrarily."""
    base = _clean_skill_token(item)
    if not base or len(base) > 65:
        return
    skills.add(base)

    # Also add parenthetical outer & inner pieces (e.g. "React Query (TanStack Query)" -> "react query", "tanstack query")
    without_parens = re.sub(r"\([^)]*\)", "", base).strip()
    if without_parens and without_parens != base:
        c = _clean_skill_token(without_parens)
        if c:
            skills.add(c)

    for paren_match in re.findall(r"\(([^)]+)\)", base):
        for sub in re.split(r"[/,&]", paren_match):
            c = _clean_skill_token(sub)
            if c:
                skills.add(c)

    for sub in re.split(r"[/|]", base):
        c = _clean_skill_token(sub)
        if c and len(c) >= 2:
            skills.add(c)


def _extract_target_roles(profile_text: str) -> Set[str]:
    """Extract all target roles from the profile (both bulleted and comma-separated)."""
    roles = set()
    lines = profile_text.splitlines()
    in_roles_section = False

    for line in lines:
        line_s = line.strip()
        if line_s.startswith("## ") and "target roles" in line_s.lower():
            in_roles_section = True
            continue
        elif line_s.startswith("## ") and in_roles_section:
            break

        if in_roles_section:
            if line_s.startswith("###") or not line_s or line_s == "---":
                continue
            cleaned = re.sub(r"^[-*]\s*", "", line_s)
            for part in cleaned.split(","):
                r_clean = part.strip().strip(".").lower()
                if not r_clean:
                    continue
                roles.add(r_clean)
                for sub in re.split(r"[/()]", r_clean):
                    sub_clean = sub.strip()
                    if sub_clean and len(sub_clean) > 1:
                        roles.add(sub_clean)

    return roles


def _extract_profile_skills(profile_text: str) -> Set[str]:
    """Extract granular skills from the ## Core Technical Skills section."""
    skills: Set[str] = set()
    lines = profile_text.splitlines()
    in_skills_section = False

    for line in lines:
        line_s = line.strip()
        if line_s.startswith("## ") and "skill" in line_s.lower():
            in_skills_section = True
            continue
        elif line_s.startswith("## ") and in_skills_section:
            break

        if in_skills_section:
            if line_s.startswith("###") or not line_s or line_s == "---":
                continue
            cleaned = re.sub(r"^[-*]\s*", "", line_s)
            cleaned = re.sub(r"^\*\*[^*]+:\*\*\s*", "", cleaned)
            # Split only on commas outside parentheses so "(GPT-4o, o1, o3-mini)" stays meaningful
            parts = re.split(r",(?![^(]*\))", cleaned)
            for part in parts:
                _add_skill_phrases(skills, part)

    return skills


def _extract_resume_skills() -> Set[str]:
    """Extract clean skill phrases from the \\section{Skills} block of active resumes."""
    skills: Set[str] = set()
    resume_files = [
        "Resume_DhirajKarangale_AI.txt",
        "Resume_DhirajKarangale_FullStack.txt",
    ]
    for fn in resume_files:
        fp = os.path.join(PROFILE_DIR, fn)
        if not os.path.exists(fp):
            continue
        with open(fp, "r", encoding="utf-8") as f:
            content = f.read()
        m = re.search(r"\\section\{Skills\}(.*?)\\section\{", content, re.DOTALL)
        if not m:
            continue
        sec = m.group(1)
        sec = re.sub(r"\\textbf\{[^}]*\}", "", sec)
        sec = re.sub(r"\\(?:begin|end)\{[^}]*\}", "", sec)
        sec = sec.replace(r"\&", "&")
        sec = re.sub(r"\\[a-zA-Z]+", " ", sec)
        sec = sec.replace("{", " ").replace("}", " ")
        for item in re.split(r"[,;\n]", sec):
            _add_skill_phrases(skills, item)
    return skills


def parse_candidate_profile() -> Dict[str, Any]:
    profile_text = load_candidate_profile_text()
    rules_config = load_rules_config()

    # 1. Parse experience years
    candidate_exp = rules_config.get("candidate_experience_years", 2)
    exp_match = re.search(r"(\d+)\+?\s*years(?:\s*of)?\s*(?:full-time)?\s*experience", profile_text, re.IGNORECASE)
    if not exp_match:
        exp_match = re.search(r"Professional Experience\s*\(\s*(\d+)\s*years?\s*\)", profile_text, re.IGNORECASE)
    if exp_match:
        candidate_exp = int(exp_match.group(1))

    # 2. Parse target roles
    raw_target_roles = _extract_target_roles(profile_text)
    expanded_target_roles: Set[str] = set(raw_target_roles)
    for r in raw_target_roles:
        if "full-stack" in r or "full stack" in r or "fullstack" in r:
            expanded_target_roles.update([
                "full-stack", "full stack", "fullstack", "fullstack developer",
                "fullstack engineer", "full-stack developer", "full-stack engineer"
            ])
        if "frontend" in r or "front-end" in r:
            expanded_target_roles.update([
                "frontend", "front-end", "frontend developer", "frontend engineer",
                "front-end developer", "front-end engineer"
            ])
        if "backend" in r or "back-end" in r:
            expanded_target_roles.update([
                "backend", "back-end", "backend developer", "backend engineer",
                "back-end developer", "back-end engineer"
            ])
        if "software engineer" in r or "sde" in r or "software developer" in r:
            expanded_target_roles.update([
                "software engineer", "sde", "software development engineer",
                "software developer", "sde-1", "sde 1", "sde-i", "sde i", "sde-2", "sde 2"
            ])
        if "agentic ai" in r or "ai engineer" in r or "ai developer" in r or "generative ai" in r:
            expanded_target_roles.update([
                "agentic ai engineer", "ai engineer", "ai developer",
                "llm engineer", "generative ai engineer", "ai full-stack engineer"
            ])
        if "mern" in r or "web" in r:
            expanded_target_roles.update(["mern stack developer", "mern developer", "web developer", "web engineer"])
        if "java" in r:
            expanded_target_roles.update([
                "java developer", "java backend engineer", "spring boot developer", "java software engineer"
            ])

    # 3. Parse skills from Profile and Resumes
    profile_skills = _extract_profile_skills(profile_text)
    resume_skills = _extract_resume_skills()
    raw_skills = profile_skills.union(resume_skills)

    skill_aliases = rules_config.get("skill_aliases", {})
    expanded_skills: Set[str] = set(raw_skills)
    for raw in raw_skills:
        for canon, aliases in skill_aliases.items():
            canon_l = canon.lower().strip()
            aliases_l = [a.lower().strip() for a in aliases]
            if raw == canon_l or raw in aliases_l:
                expanded_skills.update(aliases_l)
                expanded_skills.add(canon_l)

    default_profile_skills = {
        "react", "react.js", "reactjs", "react 18", "react 19", "next.js", "typescript", "ts", "javascript", "js",
        "node", "node.js", "nodejs", "express", "express.js", "expressjs",
        "java", "spring", "spring boot", "springboot", "hibernate", "jpa", "python", "fastapi", "postgresql", "postgres",
        "mysql", "mssql", "redis", "redis streams", "mongodb", "sql", "docker", "git", "jenkins",
        "aws", "gcp", "rest", "rest api", "restful", "restful apis", "microservices", "websockets", "sse",
        "langchain", "langgraph", "llm", "llms", "rag", "agentic ai", "system design", "dsa", "oop",
        "redux", "zustand", "tailwind", "tailwind css", "vite", "webpack", "micro-frontends", "puppeteer"
    }
    expanded_skills.update(default_profile_skills)

    # Also ensure alias canonical groups matching default_profile_skills are expanded
    for canon, aliases in skill_aliases.items():
        canon_l = canon.lower().strip()
        aliases_l = [a.lower().strip() for a in aliases]
        if canon_l in expanded_skills or any(a in expanded_skills for a in aliases_l):
            expanded_skills.update(aliases_l)
            expanded_skills.add(canon_l)

    # Remove any incompatible primary stacks that might accidentally slip in from composite text
    incompatible = {s.lower().strip() for s in rules_config.get("incompatible_primary_stacks", [])}
    expanded_skills.difference_update(incompatible)

    compact_profile = build_compact_profile_summary(profile_text)
    evidence_summary = build_evidence_summary(profile_text)

    return {
        "profile_text": profile_text,
        "compact_profile": compact_profile,
        "candidate_experience": candidate_exp,
        "target_roles": expanded_target_roles,
        "allowed_skills": expanded_skills,
        "rules_config": rules_config,
        "evidence_summary": evidence_summary,
    }
