import itertools
import json
import logging
import os
import re
from typing import Dict, Any, List, Optional, Set, Tuple

from utils.latex_cleaner import _strip_latex

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "rules_config.json")
PROFILE_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "..", "profile"))
PROFILE_PATH = os.path.join(PROFILE_DIR, "Dhiraj_Karangale_Profile.md")

CANONICAL_RESUME_TRACKS: Tuple[str, ...] = ("AI", "MERN", "Java")

RESUME_TRACK_SPECS: Dict[str, Dict[str, Any]] = {
    "AI": {
        "description": (
            "Mostly AI/LLM/Agentic AI/RAG/Evals/Multimodal/Voice + Python/FastAPI, with a little full-stack "
            "(React, TypeScript, Node.js, SQL/PostgreSQL, Redis, SSE, WebSockets). "
            "Does NOT include Java, Spring Boot, Next.js, Express.js, NestJS, or GraphQL."
        ),
        "strong_signals": (
            "langgraph", "langchain", "model context protocol", "mcp", "claude agent sdk",
            "google adk", "a2a protocol", "agentic ai", "multi-agent", "hybrid rag",
            "qdrant", "faiss", "cross-encoder reranking", "bm25", "vision-language models",
            "pytorch", "hugging face", "faster-whisper", "llm-as-a-judge", "langsmith",
            "langfuse", "ragas", "fastapi", "snowflake cortex", "vertex ai", "bedrock",
            "forward deployed engineer", "ai engineer", "agentic", "customer 360", "mira",
        ),
        "required_signals": ("langgraph", "fastapi", "rag"),
        "forbidden_primary_signals": ("spring boot", "hibernate", "express.js", "nestjs"),
    },
    "MERN": {
        "description": (
            "Mostly MERN / Full-Stack / Frontend / Node.js Backend (React 18/19, Next.js, TypeScript, "
            "JavaScript ES6+, HTML5, CSS3, Redux Toolkit, Zustand, TanStack Query, Module Federation, "
            "Tailwind CSS, Vite, Jest/RTL, Node.js, Express.js, NestJS, GraphQL, Stripe API, SQL/PostgreSQL/"
            "MySQL/MSSQL/MongoDB/Cassandra/SQLite, Redis, Docker, Kubernetes), with light applied AI "
            "(GenAI, LLMs, RAG, prompting, semantic caching, structured outputs, token streaming). "
            "Does NOT include Java, Spring Boot, Hibernate, JPA, JUnit, Python, FastAPI, LangGraph, LangChain, or MCP."
        ),
        "strong_signals": (
            "express.js", "nestjs", "next.js", "graphql", "module federation", "micro-frontends",
            "react testing library", "jest", "zustand", "tailwind css", "vite", "html5", "css3",
            "node.js", "mongodb", "cassandra", "sqlite", "stripe api", "bff", "full stack engineer",
            "mern", "fuse", "jobora", "frontend",
        ),
        "required_signals": ("react", "node.js", "express.js"),
        "forbidden_primary_signals": ("spring boot", "spring security", "hibernate", "langgraph"),
    },
    "Java": {
        "description": (
            "Mostly Java (17/21), Spring Boot (Spring Security, Spring Data JPA, Hibernate, JUnit 5, Mockito), "
            "Microservices, gRPC (Protobuf), Distributed Systems, PostgreSQL/MySQL/MSSQL/MongoDB/Redis Streams/"
            "DLQ/Outbox/HikariCP, with light full-stack React (React, TypeScript, Redux Toolkit, TanStack Query) "
            "and light applied AI (LLMs, RAG, Semantic Caching). "
            "Does NOT include Node.js, Express.js, NestJS, Next.js, GraphQL, Python, FastAPI, LangGraph, LangChain, or MCP."
        ),
        "strong_signals": (
            "spring boot", "spring security", "spring data jpa", "hibernate", "junit 5", "mockito",
            "hikaricp", "java & spring", "java (17/21)", "concurrency & multithreading",
            "controller-service-repository", "consent management", "dpdp act", "explain analyze",
            "transactional outbox", "backend developer", "java 17", "java 21",
        ),
        "required_signals": ("java", "spring boot"),
        "forbidden_primary_signals": ("express.js", "nestjs", "langgraph", "fastapi"),
    },
}

_FILENAME_TRACK_HINTS: Dict[str, str] = {
    "ai": "AI",
    "genai": "AI",
    "llm": "AI",
    "ml": "AI",
    "mern": "MERN",
    "fullstack": "MERN",
    "full_stack": "MERN",
    "frontend": "MERN",
    "node": "MERN",
    "java": "Java",
    "spring": "Java",
    "backend": "Java",
}


def _resume_contains_token(haystack: str, token: str) -> bool:
    if not haystack or not token:
        return False
    pattern = r"(?<![a-z0-9+#.])" + re.escape(token.lower()) + r"(?![a-z0-9+#]|\.[a-z0-9])"
    return bool(re.search(pattern, haystack.lower()))


def _infer_track_from_filename(filename: str) -> Optional[str]:
    stem = os.path.splitext(filename)[0].lower()
    tokens = [t for t in re.split(r"[^a-z0-9]+", stem) if t]
    for tok in reversed(tokens):
        if tok in _FILENAME_TRACK_HINTS:
            return _FILENAME_TRACK_HINTS[tok]
    return None


def _extract_resume_headline(raw_latex: str) -> str:
    hm = re.search(r"\\selectfont\s*([^}]+)\}", raw_latex or "")
    return hm.group(1).strip() if hm else ""


def _list_resume_candidate_paths(profile_dir: Optional[str] = None) -> List[str]:
    target_dir = profile_dir or PROFILE_DIR
    if not os.path.isdir(target_dir):
        return []
    candidates: List[str] = []
    for entry in sorted(os.listdir(target_dir)):
        if not entry.lower().endswith(".txt"):
            continue
        fp = os.path.join(target_dir, entry)
        if not os.path.isfile(fp):
            continue
        try:
            with open(fp, "r", encoding="utf-8") as f:
                content = f.read()
        except OSError:
            continue
        if r"\begin{document}" in content and re.search(r"\\section\*?\{skills\}", content, re.IGNORECASE):
            candidates.append(fp)
    return candidates


def _score_resume_file_for_track(
    headline: str,
    skills_text: str,
    full_text: str,
    track: str,
) -> Dict[str, Any]:
    spec = RESUME_TRACK_SPECS[track]
    hl_low = (headline or "").lower()
    sk_low = (skills_text or "").lower()
    full_low = (full_text or "").lower()

    matched_required = [
        sig for sig in spec["required_signals"]
        if _resume_contains_token(sk_low, sig) or _resume_contains_token(full_low, sig)
    ]
    missing_required = [sig for sig in spec["required_signals"] if sig not in matched_required]
    forbidden_hits = [
        sig for sig in spec["forbidden_primary_signals"]
        if _resume_contains_token(sk_low, sig)
    ]

    score = 0.0
    matched_signals: List[str] = []
    for sig in spec["strong_signals"]:
        in_hl = _resume_contains_token(hl_low, sig)
        in_sk = _resume_contains_token(sk_low, sig)
        in_full = _resume_contains_token(full_low, sig)
        if in_hl or in_sk or in_full:
            matched_signals.append(sig)
            if in_hl:
                score += 4.0
            if in_sk:
                score += 3.0
            elif in_full:
                score += 1.0

    # Strongly penalize files whose primary SKILLS section belongs to a different track
    score -= len(forbidden_hits) * 8.0

    return {
        "score": score,
        "matched_signals": matched_signals,
        "missing_required": missing_required,
        "forbidden_hits": forbidden_hits,
        "qualified": len(missing_required) == 0,
    }


_RESUME_DISCOVERY_CACHE: Dict[str, Any] = {
    "signature": None,
    "files": {},
    "verification": {},
}


def _get_resume_dir_signature(profile_dir: Optional[str] = None) -> Tuple[Tuple[str, float], ...]:
    target_dir = profile_dir or PROFILE_DIR
    if not os.path.isdir(target_dir):
        return ()
    sig: List[Tuple[str, float]] = []
    for entry in sorted(os.listdir(target_dir)):
        if not entry.lower().endswith(".txt"):
            continue
        fp = os.path.join(target_dir, entry)
        try:
            sig.append((fp, os.path.getmtime(fp)))
        except OSError:
            sig.append((fp, -1.0))
    return tuple(sig)


def discover_verified_resumes(
    profile_dir: Optional[str] = None,
) -> Tuple[Dict[str, Tuple[str, str]], Dict[str, Dict[str, Any]]]:
    """Discover and verify resume files purely from their actual LaTeX content & skills.

    Never trusts filenames alone: if filenames are swapped/renamed (e.g., Java vs MERN),
    each canonical track ('AI', 'MERN', 'Java') is mapped to the file whose real content
    best matches that track and satisfies its mandatory skill signals.
    """
    target_dir = profile_dir or PROFILE_DIR
    sig = _get_resume_dir_signature(target_dir)
    if (
        profile_dir is None
        and _RESUME_DISCOVERY_CACHE["signature"] == sig
        and _RESUME_DISCOVERY_CACHE["files"]
    ):
        return dict(_RESUME_DISCOVERY_CACHE["files"]), dict(_RESUME_DISCOVERY_CACHE["verification"])

    candidate_paths = _list_resume_candidate_paths(target_dir)
    if not candidate_paths:
        return {}, {}

    inspected: List[Dict[str, Any]] = []
    for fp in candidate_paths:
        with open(fp, "r", encoding="utf-8") as f:
            raw = f.read()
        headline = _extract_resume_headline(raw)
        full_text = _strip_latex(raw)
        skills_lines = _iter_resume_skill_lines_from_text(full_text)
        skills_text = "\n".join(skills_lines)
        track_scores = {
            track: _score_resume_file_for_track(headline, skills_text, full_text, track)
            for track in CANONICAL_RESUME_TRACKS
        }
        inspected.append({
            "path": fp,
            "filename": os.path.basename(fp),
            "headline": headline,
            "track_scores": track_scores,
        })

    # Optimal 1-to-1 assignment maximizing verified content score (preferring qualified matches)
    tracks = list(CANONICAL_RESUME_TRACKS)
    best_assignment: Optional[Dict[str, int]] = None
    best_key = (-1, -1e9)

    if len(inspected) >= len(tracks):
        for perm in itertools.permutations(range(len(inspected)), len(tracks)):
            qual_count = 0
            total_score = 0.0
            for t_idx, f_idx in enumerate(perm):
                ev = inspected[f_idx]["track_scores"][tracks[t_idx]]
                if ev["qualified"]:
                    qual_count += 1
                total_score += ev["score"]
            key = (qual_count, total_score)
            if key > best_key:
                best_key = key
                best_assignment = {tracks[t_idx]: f_idx for t_idx, f_idx in enumerate(perm)}
    else:
        best_assignment = {}
        used_files: Set[int] = set()
        for track in tracks:
            best_idx = None
            best_t_key = (-1, -1e9)
            for f_idx, info in enumerate(inspected):
                if f_idx in used_files:
                    continue
                ev = info["track_scores"][track]
                t_key = (1 if ev["qualified"] else 0, ev["score"])
                if t_key > best_t_key:
                    best_t_key = t_key
                    best_idx = f_idx
            if best_idx is not None:
                best_assignment[track] = best_idx
                used_files.add(best_idx)

    resolved_files: Dict[str, Tuple[str, str]] = {}
    verification: Dict[str, Dict[str, Any]] = {}
    for track in tracks:
        f_idx = (best_assignment or {}).get(track)
        if f_idx is None:
            continue
        info = inspected[f_idx]
        ev = info["track_scores"][track]
        if not ev["qualified"]:
            logger.error(
                "Resume verification failed for track '%s': best file '%s' is missing required signals %s.",
                track,
                info["filename"],
                ev["missing_required"],
            )
            continue

        filename = info["filename"]
        filename_hint = _infer_track_from_filename(filename)
        filename_mismatch = bool(filename_hint and filename_hint != track)
        if filename_mismatch:
            logger.warning(
                "Resume filename mismatch detected: track '%s' verified to '%s' (headline: '%s') by actual content/skills "
                "(filename suggests '%s'). Selecting by verified content, NOT filename.",
                track,
                filename,
                info["headline"],
                filename_hint,
            )

        resolved_files[track] = (filename, RESUME_TRACK_SPECS[track]["description"])
        verification[track] = {
            "filename": filename,
            "path": info["path"],
            "headline": info["headline"],
            "score": round(ev["score"], 2),
            "matched_signals": ev["matched_signals"][:12],
            "missing_required": ev["missing_required"],
            "forbidden_hits": ev["forbidden_hits"],
            "filename_hint": filename_hint,
            "filename_mismatch": filename_mismatch,
            "verified": True,
        }

    if profile_dir is None:
        _RESUME_DISCOVERY_CACHE["signature"] = sig
        _RESUME_DISCOVERY_CACHE["files"] = dict(resolved_files)
        _RESUME_DISCOVERY_CACHE["verification"] = dict(verification)

    return resolved_files, verification


def get_verified_resume_files() -> Dict[str, Tuple[str, str]]:
    files, _ = discover_verified_resumes()
    return files


def get_resume_verification_report() -> Dict[str, Dict[str, Any]]:
    _, verification = discover_verified_resumes()
    return verification


# Backward-compatible module attribute kept synced with content-verified mapping.
RESUME_FILES: Dict[str, Tuple[str, str]] = {}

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
    paths = [CONFIG_PATH, PROFILE_PATH]
    sig = []
    for p in paths:
        try:
            sig.append((p, os.path.getmtime(p)))
        except OSError:
            sig.append((p, -1.0))
    sig.extend(_get_resume_dir_signature())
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


def _iter_resume_skill_lines_from_text(cleaned: str) -> List[str]:
    in_skills = False
    out: List[str] = []
    for line in cleaned.splitlines():
        ls = line.strip()
        if ls.startswith("## "):
            in_skills = ls[3:].strip().lower() == "skills"
            continue
        if in_skills and ls:
            out.append(ls)
    return out


def _iter_resume_skill_lines(filepath: str) -> List[str]:
    """Read a LaTeX resume file and return non-empty lines from its SKILLS section."""
    if not os.path.exists(filepath):
        return []
    with open(filepath, "r", encoding="utf-8") as f:
        cleaned = _strip_latex(f.read())
    return _iter_resume_skill_lines_from_text(cleaned)


def load_clean_resumes() -> str:
    """Load and clean all 3 content-verified resumes (AI, MERN, Java)."""
    resume_files = get_verified_resume_files()
    combined_parts: List[str] = []
    for name, (filename, desc) in resume_files.items():
        filepath = os.path.join(PROFILE_DIR, filename)
        if os.path.exists(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                raw_content = f.read()
            cleaned = _strip_latex(raw_content)
            combined_parts.append(f"--- RESUME: {name} ({desc}) ---\n{cleaned}")
    return "\n\n".join(combined_parts)


def build_resume_profiles() -> str:
    """Build crisp, token-efficient (~2.2k chars) profiles from content-verified resumes.
    Intentionally omits filenames so selection relies purely on verified skills/content."""
    resume_files = get_verified_resume_files()
    parts: List[str] = []
    for name, (filename, desc) in resume_files.items():
        filepath = os.path.join(PROFILE_DIR, filename)
        headline = ""
        skills_lines: List[str] = []
        projects: List[str] = []
        if os.path.exists(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                raw = f.read()
            headline = _extract_resume_headline(raw)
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
        block.append(f"Verified Profile: {desc}")
        if skills_lines:
            block.append("Skills:\n" + "\n".join(skills_lines))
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
    """Extract skills from the \\section{SKILLS} block of ALL 3 verified resumes (case-insensitive)."""
    resume_files = get_verified_resume_files()
    skills: Set[str] = set()
    for _, (filename, _) in resume_files.items():
        fp = os.path.join(PROFILE_DIR, filename)
        for ls in _iter_resume_skill_lines(fp):
            ls = re.sub(r"^-\s*", "", ls)
            # Strip category prefix like "Java & Spring:" or "AI (Applied):"
            ls = re.sub(r"^[^:]{2,40}:\s*", "", ls)
            for chunk in _split_outside_parens(ls, r"[,;]"):
                _add_skill_phrases(skills, chunk)
    return skills


def _extract_resume_skills_by_track() -> Dict[str, Set[str]]:
    """Extract skills grouped by verified resume track ('AI', 'MERN', 'Java')."""
    resume_files = get_verified_resume_files()
    by_track: Dict[str, Set[str]] = {}
    for track, (filename, _) in resume_files.items():
        track_skills: Set[str] = set()
        fp = os.path.join(PROFILE_DIR, filename)
        for ls in _iter_resume_skill_lines(fp):
            ls = re.sub(r"^-\s*", "", ls)
            ls = re.sub(r"^[^:]{2,40}:\s*", "", ls)
            for chunk in _split_outside_parens(ls, r"[,;]"):
                _add_skill_phrases(track_skills, chunk)
        by_track[track] = track_skills
    return by_track


def build_compact_profile_summary(profile_text: str) -> str:
    """Build a lean, token-efficient candidate summary (~5-7k chars) covering all 3 verified tracks
    so LLM calls stay comfortably inside Groq's 8k TPM limit."""
    resume_files = get_verified_resume_files()
    resume_skills_block = []
    for name, (filename, _) in resume_files.items():
        fp = os.path.join(PROFILE_DIR, filename)
        lines_out = [f"  {ls}" for ls in _iter_resume_skill_lines(fp) if ls.startswith("- ")]
        if lines_out:
            resume_skills_block.append(f"### {name} Track\n" + "\n".join(lines_out))

    lines = profile_text.splitlines() if profile_text else []
    sections: List[str] = [
        "## Snapshot\n"
        "- Experience: 2+ years full-time at Infosys (Aug 2024 - Present, Specialist Programmer / SDE) + 6 months full-time-style internship at Saral Group (Jan-Jun 2024) ≈ 2.8 years total.\n"
        "- Education: B.E. Computer Engineering, SPPU (2021 - 2024), CGPA 8.18.\n"
        "- Credentials: Claude Certified Architect & Developer (Anthropic), Google Buildathon Winner, OpenAI Hackathon Rank 62/6,000+, Anthropic Push to Prod 2026 finalist, HackWithInfy Finalist, LeetCode Knight (2,012 rating, 1,100+ DSA), npm libraries (5K+ downloads).\n"
        "- Role Priorities: 1. AI (highest, flexible exp & location) > 2. MERN / JS-TS Full-Stack & Frontend (medium, moderate flexibility) > 3. Java / Spring Boot (lowest, strict exp/skills/location) > 4. All other roles (ignore).\n"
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

    # 3. Parse skills from Profile + ALL 3 verified Resumes
    resume_files, resume_verification = discover_verified_resumes()
    RESUME_FILES.clear()
    RESUME_FILES.update(resume_files)

    profile_skills = _extract_profile_skills(profile_text)
    resume_skills_by_track = _extract_resume_skills_by_track()
    resume_skills: Set[str] = set()
    for t_skills in resume_skills_by_track.values():
        resume_skills.update(t_skills)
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
        "resume_file_map": {k: os.path.join(PROFILE_DIR, fn) for k, (fn, _) in resume_files.items()},
        "resume_verification": resume_verification,
        "resume_skills_by_track": resume_skills_by_track,
        "candidate_experience": candidate_exp,
        "target_roles": expanded_target_roles,
        "allowed_skills": expanded_skills,
        "rules_config": rules_config,
        "evidence_summary": evidence_summary,
    }
    _PROFILE_CACHE["signature"] = sig
    _PROFILE_CACHE["parsed"] = parsed
    return parsed


# Populate content-verified RESUME_FILES at import time for legacy callers.
RESUME_FILES.update(get_verified_resume_files())
