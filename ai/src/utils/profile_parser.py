import os
import re
import json
from typing import Dict, Any, List, Set, Tuple

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "rules_config.json")
PROFILE_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "..", "profile"))
PROFILE_PATH = os.path.join(PROFILE_DIR, "Dhiraj_Karangale_Profile.md")

RESUME_FILES: Dict[str, Tuple[str, str]] = {
    "AI": (
        "Resume_DhirajKarangale_AI.txt",
        "AI / Agentic AI / Forward Deployed AI Engineer (Python AsyncIO, FastAPI, LangGraph, LangChain, ReAct, MCP, Google ADK, Claude Agent SDK, A2A, Hybrid RAG, Qdrant/FAISS/BM25, Reranking, VLMs, OCR, Faster-Whisper Voice AI, Evals/LangSmith/Langfuse/Ragas, Guardrails, Bedrock/Vertex AI/Snowflake Cortex, React, Node.js)",
    ),
    "Backend": (
        "Resume_DhirajKarangale_Backend.txt",
        "Backend / Java / Distributed Systems Engineer (Java 17/21, Spring Boot, Spring Security, Spring Data JPA, Hibernate, JUnit 5/Mockito, REST, gRPC/Protobuf, Microservices, PostgreSQL/MySQL/MSSQL/MongoDB, B-Tree/EXPLAIN ANALYZE/HikariCP, ACID/CTEs, Redis Streams/Pub-Sub/DLQ, Transactional Outbox, Idempotency, Rate Limiting, JWT/OAuth2/RBAC, Docker, Jenkins/GitHub Actions, AWS/GCP)",
    ),
    "FullStack": (
        "Resume_DhirajKarangale_FullStack.txt",
        "Full-Stack / Frontend / Product Software Engineer (React 18/19, Next.js, TypeScript, JS ES6+, Redux Toolkit, Zustand, TanStack Query, Module Federation Micro-Frontends, Tailwind CSS, Vite, Jest/RTL, Node.js, Express.js, NestJS, GraphQL, gRPC, WebSockets/SSE, Stripe API, PostgreSQL/MongoDB/Cassandra/MySQL/MSSQL/SQLite, Redis, Docker, Kubernetes, CI/CD, AWS/GCP)",
    ),
}

_NOISE_SKILL_TOKENS = {
    "--", "---", "and", "or", "with", "for", "the", "via", "using", "based",
    "tools", "tool", "apis", "api", "data", "flow", "boot", "face", "run",
    "sdk", "pub", "sub", "unit", "seed", "meta", "analyze", "o1", "17", "19", "21",
    "3.5", "3.7", "2.0", "012", "etc", "e.g", "eg", "incl", "concepts", "advanced",
    "local", "modern", "custom", "real-time", "end-to-end", "high-level", "low-level",
}

_PROFILE_CACHE: Dict[str, Any] = {
    "signature": None,
    "parsed": None,
}


def _get_source_files_signature() -> Tuple[Tuple[str, float], ...]:
    paths = [CONFIG_PATH, PROFILE_PATH] + [
        os.path.join(PROFILE_DIR, fn) for fn, _ in RESUME_FILES.values()
    ]
    sig = []
    for p in paths:
        try:
            sig.append((p, os.path.getmtime(p)))
        except OSError:
            sig.append((p, -1.0))
    return tuple(sig)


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


# ---------------------------------------------------------------------------
# Balanced-brace LaTeX stripping (handles nested \href{...}{\underLine{...}})
# ---------------------------------------------------------------------------

def _read_braced_group(text: str, start: int) -> Tuple[str, int]:
    """Given text[start] == '{', return (inner_content, index_after_matching_close_brace)."""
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


def _unwrap_latex_macros(text: str) -> str:
    """Iteratively unwrap common formatting/link LaTeX macros while preserving inner text."""
    keep_arg1 = {"textbf", "emph", "underline", "underLine", "texttt", "mbox", "text", "textrm", "textsf"}
    keep_arg2 = {"href"}
    drop_arg1 = {"fontsize", "selectfont", "color", "hspace", "vspace", "setlength", "setlist"}

    out: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\\":
            if i + 1 < n and text[i + 1] in "&%$#_{}":
                out.append(" " if text[i + 1] == "$" else text[i + 1])
                i += 2
                continue
            if i + 1 < n and text[i + 1] == "\\":
                out.append("\n")
                i += 2
                continue
            m = re.match(r"\\([a-zA-Z]+)\*?", text[i:])
            if m:
                cmd = m.group(1)
                j = i + m.end()
                # Skip optional [...] argument
                if j < n and text[j] == "[":
                    close_bracket = text.find("]", j)
                    if close_bracket != -1:
                        j = close_bracket + 1
                if cmd == "section" and j < n and text[j] == "{":
                    inner, end = _read_braced_group(text, j)
                    out.append(f"\n## {_unwrap_latex_macros(inner)}\n")
                    i = end
                    continue
                if cmd == "subsection" and j < n and text[j] == "{":
                    inner, end = _read_braced_group(text, j)
                    out.append(f"\n### {_unwrap_latex_macros(inner)}\n")
                    i = end
                    continue
                if cmd == "item":
                    out.append("\n- ")
                    i = j
                    continue
                if cmd in keep_arg2 and j < n and text[j] == "{":
                    _, after1 = _read_braced_group(text, j)
                    if after1 < n and text[after1] == "{":
                        label, end = _read_braced_group(text, after1)
                        out.append(_unwrap_latex_macros(label))
                        i = end
                        continue
                    i = after1
                    continue
                if cmd in keep_arg1 and j < n and text[j] == "{":
                    inner, end = _read_braced_group(text, j)
                    out.append(_unwrap_latex_macros(inner))
                    i = end
                    continue
                if cmd in drop_arg1:
                    # Drop up to two braced groups for \fontsize{11}{13}
                    k = j
                    while k < n and text[k] == "{":
                        _, k = _read_braced_group(text, k)
                        if cmd != "fontsize":
                            break
                    out.append(" ")
                    i = k
                    continue
                if cmd in {"begin", "end"} and j < n and text[j] == "{":
                    _, end = _read_braced_group(text, j)
                    out.append("\n")
                    i = end
                    continue
                if cmd in {"textless", "textgreater", "textbullet", "enskip", "quad", "qquad", "hfill", "par", "noindent", "normalfont", "footnotesize", "small", "large", "huge", "Huge", "scshape", "bfseries", "raggedright", "titlerule"}:
                    repl = {"textless": "<", "textgreater": ">", "textbullet": "-", "par": "\n"}.get(cmd, " ")
                    out.append(repl)
                    i = j
                    continue
                # Generic macro: keep braced inner text instead of silently wiping content
                if j < n and text[j] == "{":
                    inner, end = _read_braced_group(text, j)
                    out.append(_unwrap_latex_macros(inner))
                    i = end
                    continue
                out.append(" ")
                i = j
                continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _strip_latex(content: str) -> str:
    """Convert a LaTeX resume file into clean, compact plain text starting at the first real section."""
    body_start = content.find(r"\begin{document}")
    if body_start != -1:
        content = content[body_start + len(r"\begin{document}") :]
    content = content.replace(r"\end{document}", "")

    # Remove full-line and unescaped inline LaTeX comments
    content = re.sub(r"(?m)^%.*$", "", content)
    content = re.sub(r"(?<!\\)%.*$", "", content, flags=re.MULTILINE)

    # Skip contact header and start at SKILLS / Professional Summary / first \section{...}
    sec_match = re.search(r"\\section\*?\{(?:SKILLS|Skills|Professional Summary)\}", content, re.IGNORECASE)
    if not sec_match:
        sec_match = re.search(r"\\section\*?\{", content)
    if sec_match:
        content = content[sec_match.start() :]

    content = _unwrap_latex_macros(content)
    content = content.replace("--", "-").replace("---", "-")
    content = re.sub(r"\{\s*|\s*\}", " ", content)
    content = re.sub(r"[ \t]+", " ", content)
    content = re.sub(r" *\n *", "\n", content)
    content = re.sub(r"\n{3,}", "\n\n", content)
    # Remove stray empty bullet lines
    lines = [ln for ln in content.splitlines() if ln.strip() not in ("-", "•")]
    return "\n".join(lines).strip()


def load_clean_resumes() -> str:
    """Load and clean all 3 resumes (AI, Backend, FullStack)."""
    combined_parts: List[str] = []
    for name, (filename, desc) in RESUME_FILES.items():
        filepath = os.path.join(PROFILE_DIR, filename)
        if os.path.exists(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                raw_content = f.read()
            cleaned = _strip_latex(raw_content)
            combined_parts.append(f"--- RESUME: {name} ({desc}) ---\n{cleaned}")
    return "\n\n".join(combined_parts)


def build_resume_profiles() -> str:
    """Build crisp, token-efficient (~2.2k chars) profiles for all 3 resumes for accurate selection."""
    parts: List[str] = []
    for name, (filename, desc) in RESUME_FILES.items():
        filepath = os.path.join(PROFILE_DIR, filename)
        headline = ""
        skills_lines: List[str] = []
        projects: List[str] = []
        if os.path.exists(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                raw = f.read()
            hm = re.search(r"\\selectfont\s*([^}]+)\}", raw)
            if hm:
                headline = hm.group(1).strip()
            cleaned = _strip_latex(raw)
            cur_sec = ""
            for ln in cleaned.splitlines():
                ls = ln.strip()
                if ls.startswith("## "):
                    cur_sec = ls[3:].strip().upper()
                    continue
                if cur_sec == "SKILLS" and ls.startswith("- "):
                    skills_lines.append(ls)
                elif cur_sec == "PROJECTS" and ls.startswith("### "):
                    projects.append(ls[4:].strip())
        block = [f"### RESUME: {name}"]
        if headline:
            block.append(f"Headline: {headline}")
        if skills_lines:
            block.append("Skills:\n" + "\n".join(skills_lines))
        else:
            block.append(f"Focus: {desc}")
        if projects:
            proj_names = [p.split("(")[0].strip() for p in projects]
            block.append("Projects: " + ", ".join(proj_names))
        parts.append("\n".join(block))
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Skill extraction & normalization
# ---------------------------------------------------------------------------

def _split_outside_parens(text: str, sep_pattern: str = r"[,;]") -> List[str]:
    """Split text by sep_pattern only when not inside (...) parentheses."""
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif depth == 0 and re.match(sep_pattern, ch):
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf))
    return parts


def _clean_skill_token(raw_item: str) -> str:
    cleaned = re.sub(r"[`*_]", "", raw_item).strip().strip(".").lower()
    cleaned = re.sub(r"^(?:with|via|incl\.?|including|e\.g\.?|for|and|or)\s+", "", cleaned).strip()
    if "(" in cleaned and ")" not in cleaned:
        cleaned = cleaned.replace("(", "").strip()
    if ")" in cleaned and "(" not in cleaned:
        cleaned = cleaned.replace(")", "").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned or len(cleaned) < 2:
        return ""
    if cleaned in _NOISE_SKILL_TOKENS:
        return ""
    if re.fullmatch(r"[\d.\-+/%()]+", cleaned):
        return ""
    return cleaned


def _add_skill_phrases(skills: Set[str], item: str) -> None:
    """Add a skill phrase and its parenthetical/slash sub-skills without dropping long lines."""
    raw = re.sub(r"[`*_]", "", item).strip().strip(".").lower()
    raw = re.sub(r"\s+", " ", raw)
    if not raw or len(raw) < 2:
        return

    # Extract parenthetical contents FIRST so long items like
    # "Unit Testing & Mocking (JUnit 5, Mockito, Jest, React Testing Library)" aren't dropped!
    for paren_match in re.findall(r"\(([^)]+)\)", raw):
        for sub in re.split(r"[,;/|&]|\bor\b", paren_match):
            c = _clean_skill_token(sub)
            if c and len(c) <= 45 and len(c.split()) <= 5:
                skills.add(c)
                # Strip trailing version numbers (e.g. "junit 5" -> "junit", "react 18" -> "react")
                no_ver = re.sub(r"\s+\d+(?:\.\d+)*\+?$", "", c).strip()
                if no_ver and no_ver != c:
                    no_ver_c = _clean_skill_token(no_ver)
                    if no_ver_c:
                        skills.add(no_ver_c)

    without_parens = re.sub(r"\([^)]*\)", "", raw).strip()
    outer_clean = _clean_skill_token(without_parens)
    if outer_clean and len(outer_clean) <= 55:
        skills.add(outer_clean)
        for sub in re.split(r"[/|]", outer_clean):
            c = _clean_skill_token(sub)
            if c and len(c) <= 45 and len(c.split()) <= 5:
                skills.add(c)
                no_ver = re.sub(r"\s+\d+(?:\.\d+)*\+?$", "", c).strip()
                if no_ver and no_ver != c:
                    no_ver_c = _clean_skill_token(no_ver)
                    if no_ver_c:
                        skills.add(no_ver_c)

    # Also keep exact short base string (if it fits cleanly)
    base = _clean_skill_token(raw)
    if base and len(base) <= 55:
        skills.add(base)


def _extract_target_roles(profile_text: str) -> Set[str]:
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
            for part in _split_outside_parens(cleaned, r","):
                _add_skill_phrases(skills, part)

    return skills


def _extract_resume_skills() -> Set[str]:
    """Extract skills from the \\section{SKILLS} block of ALL 3 resumes (case-insensitive)."""
    skills: Set[str] = set()
    for _, (filename, _) in RESUME_FILES.items():
        fp = os.path.join(PROFILE_DIR, filename)
        if not os.path.exists(fp):
            continue
        with open(fp, "r", encoding="utf-8") as f:
            content = f.read()
        cleaned = _strip_latex(content)
        in_skills = False
        for line in cleaned.splitlines():
            ls = line.strip()
            if ls.startswith("## "):
                in_skills = ls[3:].strip().lower() == "skills"
                continue
            if not in_skills or not ls:
                continue
            ls = re.sub(r"^-\s*", "", ls)
            # Strip category prefix like "Java & Spring:" or "AI (Applied):"
            ls = re.sub(r"^[^:]{2,40}:\s*", "", ls)
            for chunk in _split_outside_parens(ls, r"[,;]"):
                _add_skill_phrases(skills, chunk)
    return skills


def build_compact_profile_summary(profile_text: str) -> str:
    """Build a lean, token-efficient candidate summary (~5-7k chars) covering all 3 resume tracks
    so LLM calls stay comfortably inside Groq's 8k TPM limit."""
    resume_skills_block = []
    for name, (filename, _) in RESUME_FILES.items():
        fp = os.path.join(PROFILE_DIR, filename)
        if not os.path.exists(fp):
            continue
        with open(fp, "r", encoding="utf-8") as f:
            cleaned = _strip_latex(f.read())
        in_skills = False
        lines_out = []
        for ln in cleaned.splitlines():
            ls = ln.strip()
            if ls.startswith("## "):
                in_skills = ls[3:].strip().lower() == "skills"
                continue
            if in_skills and ls.startswith("- "):
                lines_out.append(f"  {ls}")
        if lines_out:
            resume_skills_block.append(f"### {name} Track\n" + "\n".join(lines_out))

    lines = profile_text.splitlines() if profile_text else []
    sections: List[str] = [
        "## Snapshot\n"
        "- Experience: 2+ years full-time at Infosys (Aug 2024 - Present, Specialist Programmer / SDE) + 6 months full-time-style internship at Saral Group (Jan-Jun 2024) ≈ 2.8 years total.\n"
        "- Education: B.E. Computer Engineering, SPPU (2021 - 2024), CGPA 8.18.\n"
        "- Credentials: Claude Certified Architect & Developer (Anthropic), Google Buildathon Winner, OpenAI Hackathon Rank 62/6,000+, Anthropic Push to Prod 2026 finalist, HackWithInfy Finalist, LeetCode Knight (2,012 rating, 1,100+ DSA), npm libraries (5K+ downloads).\n"
        "- Preferences: Full-time | Remote (India or Worldwide) or On-site/Hybrid (Bangalore, Pune, Hyderabad, or anywhere in India) | Expected CTC ~16-18 LPA."
    ]

    if resume_skills_block:
        sections.append("## Core Skills Across All 3 Resume Tracks\n" + "\n".join(resume_skills_block))

    # Include concise Infosys / Saral / top project highlights
    sections.append(
        "## Key Production & Project Evidence\n"
        "- DB Wiki (Infosys): Enterprise NL2SQL / Text-to-SQL over 2,500+ SQL/NoSQL tables, LangGraph multi-agent (Navigator, ReAct Planner, CTE Writer, Validator), BM25/TF-IDF semantic cache + prompt caching (-40% latency, -50% cost), RBAC & prompt-injection defense.\n"
        "- Universal Document Extraction (Infosys): Schema-driven IDP (PDF/Image/Excel/CSV), layout-aware OCR, LLM-as-a-Judge evals on GCP Cloud Run (-80% processing time, Google Buildathon Winner).\n"
        "- Transcript-to-PDD (Infosys): LangGraph HITL checkpointing, OCR/VLM mapping, FastAPI + Redis Streams consumer groups, MSSQL + AWS S3, React 18 MFE (SSE).\n"
        "- Java & Microservices (Infosys + Consent Management): Java 17/21, Spring Boot, Spring Security, Spring Data JPA, Hibernate, REST & gRPC/Protobuf, PostgreSQL/MySQL Composite B-Tree indexing, EXPLAIN ANALYZE, HikariCP (+25% throughput), Jenkins CI/CD.\n"
        "- Frontend & Export Engine (Infosys + FUSE): React 18/19, Next.js, TypeScript, Redux Toolkit, Zustand, TanStack Query, Webpack Module Federation MFEs, Jest/RTL, DOM-to-PDF/PPTX library (adopted by 7+ projects).\n"
        "- Agentic AI Projects: Customer 360 (LangGraph, MCP, Google ADK, Hybrid RAG, FAISS, Snowflake Cortex/SPCS, LangSmith evals 92%+), MIRA (local-first Qdrant RAG, cross-encoder reranking, VLMs, Faster-Whisper Voice AI <850ms, Rust/Tauri 2), SatyaMark (Claude Agent SDK, Redis Streams DLQ, WebSockets, npm SDK 4K+ downloads), Jobora (Node/Express, React/TS, PostgreSQL, Redis, Puppeteer, LangGraph)."
    )

    for header in ("Target Roles",):
        sec_lines = [l.strip() for l in _extract_section_lines(lines, header) if l.strip() and l.strip() != "---"]
        if sec_lines:
            sections.append(f"## {header}\n" + "\n".join(sec_lines))

    return "\n\n".join(sections)


def parse_candidate_profile() -> Dict[str, Any]:
    sig = _get_source_files_signature()
    if _PROFILE_CACHE["signature"] == sig and _PROFILE_CACHE["parsed"] is not None:
        return _PROFILE_CACHE["parsed"]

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
                "llm engineer", "generative ai engineer", "ai full-stack engineer",
                "forward deployed engineer", "forward deployed ai engineer",
            ])
        if "mern" in r or "web" in r:
            expanded_target_roles.update(["mern stack developer", "mern developer", "web developer", "web engineer"])
        if "java" in r:
            expanded_target_roles.update([
                "java developer", "java backend engineer", "spring boot developer", "java software engineer"
            ])

    # 3. Parse skills from Profile + ALL 3 Resumes
    profile_skills = _extract_profile_skills(profile_text)
    resume_skills = _extract_resume_skills()
    raw_skills = profile_skills.union(resume_skills)

    default_profile_skills = {
        "react", "react.js", "reactjs", "react 18", "react 19", "next.js", "typescript", "ts", "javascript", "js",
        "node", "node.js", "nodejs", "express", "express.js", "expressjs", "nestjs", "graphql",
        "java", "spring", "spring boot", "springboot", "spring security", "spring data jpa", "hibernate", "jpa",
        "junit", "junit 5", "mockito", "grpc", "protobuf",
        "python", "fastapi", "pydantic", "sqlalchemy", "postgresql", "postgres",
        "mysql", "mssql", "cassandra", "sqlite", "redis", "redis streams", "dlq", "mongodb", "sql",
        "docker", "kubernetes", "k8s", "git", "jenkins", "github actions",
        "aws", "gcp", "snowflake", "snowpark", "rest", "rest api", "restful", "restful apis",
        "microservices", "distributed systems", "websockets", "sse", "stripe", "rate limiting",
        "transactional outbox", "idempotency", "hikaricp", "acid", "cte", "ctes",
        "langchain", "langgraph", "llm", "llms", "rag", "hybrid rag", "agentic ai", "mcp", "google adk",
        "claude agent sdk", "bm25", "tf-idf", "cross-encoder reranking", "qdrant", "faiss", "pgvector",
        "langsmith", "langfuse", "ragas", "ocr", "vlm", "faster-whisper", "system design", "dsa", "oop",
        "redux", "redux toolkit", "zustand", "tanstack query", "tailwind", "tailwind css", "vite",
        "webpack", "module federation", "micro-frontends", "jest", "react testing library", "puppeteer", "rust",
    }
    raw_skills.update(default_profile_skills)

    skill_aliases = rules_config.get("skill_aliases", {})
    expanded_skills: Set[str] = set(raw_skills)
    for canon, aliases in skill_aliases.items():
        canon_l = canon.lower().strip()
        aliases_l = [a.lower().strip() for a in aliases]
        if canon_l in expanded_skills or any(a in expanded_skills for a in aliases_l):
            expanded_skills.update(aliases_l)
            expanded_skills.add(canon_l)

    incompatible = {s.lower().strip() for s in rules_config.get("incompatible_primary_stacks", [])}
    expanded_skills.difference_update(incompatible)

    compact_profile = build_compact_profile_summary(profile_text)
    evidence_summary = build_evidence_summary(profile_text)
    resume_profiles = build_resume_profiles()

    parsed = {
        "profile_text": profile_text,
        "compact_profile": compact_profile,
        "resume_profiles": resume_profiles,
        "candidate_experience": candidate_exp,
        "target_roles": expanded_target_roles,
        "allowed_skills": expanded_skills,
        "rules_config": rules_config,
        "evidence_summary": evidence_summary,
    }
    _PROFILE_CACHE["signature"] = sig
    _PROFILE_CACHE["parsed"] = parsed
    return parsed
