"""Independent Grounding Verifier preventing fabricated metrics, tools, employers, dates, and unverified claims."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable, List, Optional, Set, Tuple

from llm import AllTokensExhaustedException
from schemas.llm_outputs import GroundingCheckOutput
from shared.job_parsing import _contains_token
from shared.resume_analysis import _ALL_KNOWN_TECH_TOKENS, extract_resume_text_for_matching
from utils.profile_parser import parse_candidate_profile

logger = logging.getLogger(__name__)

_METRIC_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*(?:%|x\b|ms\b|s\b|sec\b|min\b|k\+|\+|lpa\b|users\b|tables\b|projects\b|downloads\b))",
    re.IGNORECASE,
)
_DICT_LEAK_PATTERNS = ("'text':", '"text":', "{'text'", '{"text"')

# Additional enterprise/infra/tool tokens frequently hallucinated from JD prose
_EXTRA_AUDIT_TECH_TOKENS: Set[str] = {
    "artifactory",
    "vdi",
    "vdi debugging",
    "ssdlc",
    "powershell",
    "shell scripting",
    "container hardening",
    "helm",
    "ansible",
    "pulumi",
    "cloudformation",
    "openshift",
    "istio",
    "envoy",
    "vault",
    "consul",
    "argocd",
    "argo cd",
    "sonarqube",
    "veracode",
    "snyk",
    "splunk",
    "new relic",
    "dynatrace",
    "sentry",
    "redshift",
    "airflow",
    "dagster",
    "prefect",
    "dbt",
    "bigquery",
    "databricks",
    "pyspark",
    "hadoop",
    "flink",
    "logstash",
    "kibana",
    "tableau",
    "power bi",
    "looker",
    "sap",
    "salesforce",
    "servicenow",
    "workday",
    "sharepoint",
    "power automate",
    "copilot studio",
    "n8n",
    "selenium",
    "appium",
    "locust",
    "jmeter",
    "svelte",
    "remix",
    "gatsby",
    "nuxt",
    "nuxt.js",
    "webpack",
    "turbo",
    "turborepo",
    "nx",
    "storybook",
    "django",
    "flask",
    "celery",
    "pytest",
    "llamaindex",
    "crewai",
    "autogen",
    "semantic kernel",
    "kubeflow",
    "sagemaker",
    "wandb",
    "mlflow",
    "weaviate",
    "chromadb",
    "milvus",
    "angular",
    "vue",
    "vue.js",
    "tensorflow",
    "keras",
    "kafka",
    "rabbitmq",
    "elasticsearch",
    "opensearch",
    "prometheus",
    "grafana",
    "datadog",
    "terraform",
    "dynamodb",
    "iam",
    # Real unowned cloud/tool/language tokens observed slipping through in live PDFs
    "ec2",
    "rds",
    "aws lambda",
    "aws ecs",
    "aws eks",
    "cloudfront",
    "sqs",
    "sns",
    "bitbucket",
    "gitlab",
    "azure",
    "azure ai foundry",
    "azure openai",
    "azure ai search",
    "azure functions",
    "azure ml",
    "oracle",
    "pl/sql",
    "oracle pl/sql",
    "pandas",
    "numpy",
    "scipy",
    "matplotlib",
    "plotly",
    "streamlit",
    "prisma",
    "typeorm",
    "fastify",
    "medusa",
    "medusa.js",
    "kotlin",
    "swift",
    "flutter",
    "ruby",
    "rails",
    "php",
    "laravel",
    "elixir",
    "c++",
    "c#",
    ".net",
    "asp.net",
    "opentelemetry",
    "winml",
    "onnx",
    "onnxrt",
    "autosys",
    "sap concur",
    "webhook",
    "webhooks",
}

from profile_store import load_profile_bundle, verify_text_grounding

# Signature verified metrics loaded dynamically from profile/core/achievements.json
def _get_signature_anchor_metrics() -> Tuple[str, ...]:
    bundle = load_profile_bundle()
    tokens: List[str] = []
    # Exclude academic grade (CGPA) so stripping work/project impact proof still triggers low-density warnings.
    for key, entry in bundle.achievements.metrics.items():
        if key == "cgpa":
            continue
        for tok in entry.anchor_tokens:
            tl = tok.strip().lower()
            if tl and tl not in tokens:
                tokens.append(tl)
    return tuple(tokens)


def count_signature_anchor_metrics_live(text: str) -> int:
    low = (text or "").lower()
    return sum(1 for tok in _get_signature_anchor_metrics() if tok in low)


_SIGNATURE_ANCHOR_METRICS: Tuple[str, ...] = _get_signature_anchor_metrics()

# Short/ambiguous tokens excluded from naive lowercase scan (handled with case-sensitive checks or skipped)
_AMBIGUOUS_LOWER_TOKENS: Set[str] = {
    "c", "r", "go", "tf", "ai", "ml", "dl", "db", "ui", "ux", "qa", "os",
    "id", "js", "ts", "sql", "api", "app", "web", "git", "sse", "orm",
    "oop", "dsa", "mcp", "rag", "llm", "nlp", "ocr", "vlm", "idp", "stt",
    "tts", "dlq", "jwt", "tls", "sdk", "cli", "eda", "mfe", "bff", "cte",
    "react",  # Handled separately to avoid matching ReAct
    "node", "express", "spring", "spark", "ray", "echo", "gin", "act",
    "container", "containers", "containerization", "testing", "security",
    "monitoring", "logging", "tracing", "caching", "streaming", "search",
    "evals", "tools", "tool", "models", "model", "data", "cloud", "core",
    "base", "graph", "queue", "queues", "worker", "workers", "auth",
    "access", "privacy", "design", "system", "systems", "patterns",
    "services", "service", "storage", "database", "databases",
    "embeddings", "embedding", "memory", "reasoning", "guardrails",
    "observability", "serverless", "microservices", "distributed",
    "concurrency", "multithreading", "multiprocessing", "async",
    "asynchronous", "validation", "accessibility", "responsive",
    "optimization", "automation", "analytics", "compliance",
    "authentication", "authorization", "fault tolerance", "acid",
    "solid", "rest", "restful", "json", "xml",
    "html", "css", "unix", "linux", "ubuntu", "bash", "torch",
    "version control", "basic", "modern", "scalable", "enterprise",
    "networking", "connectors", "plugins", "plugin",
    "langchain",  # checked cleanly as known tool below
}

_GV_CACHE: Dict[str, Any] = {"hash": None, "audit_universe": ()}


def _get_audit_tech_universe() -> Tuple[str, ...]:
    from shared.resume_analysis import _sync_skills_taxonomies
    import shared.resume_analysis as _ra
    bundle = load_profile_bundle()
    if _GV_CACHE["hash"] != bundle.profile_hash or not _GV_CACHE["audit_universe"]:
        _sync_skills_taxonomies()
        _GV_CACHE["audit_universe"] = tuple(
            sorted(
                {
                    tok.strip().lower()
                    for tok in (_ra._ALL_KNOWN_TECH_TOKENS | _EXTRA_AUDIT_TECH_TOKENS)
                    if len(tok.strip()) >= 3
                    and tok.strip().lower() not in _AMBIGUOUS_LOWER_TOKENS
                    and not tok.strip().lower().startswith(("http", "rest "))
                    and not any(ch in tok for ch in ("(", ")", ","))
                },
                key=lambda t: (-len(t), t),
            )
        )
        _GV_CACHE["hash"] = bundle.profile_hash
    return _GV_CACHE["audit_universe"]


_AUDIT_TECH_UNIVERSE: Tuple[str, ...] = _get_audit_tech_universe()


@dataclass
class GroundingReport:
    grounded: bool
    hard_issues: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    unsupported_claims: List[str] = field(default_factory=list)
    unowned_tech_found: List[str] = field(default_factory=list)
    anchor_metrics_retained: int = 0


def _normalize_metric_token(raw: str) -> str:
    return re.sub(r"\s+", "", (raw or "").lower()).rstrip("+")


def _extract_numeric_tokens(text: str) -> Set[str]:
    norm: Set[str] = set()
    for m in _METRIC_RE.findall(text or ""):
        token = _normalize_metric_token(m)
        if token:
            norm.add(token)
    return norm


def _token_present_strict(text_low: str, text_raw: str, tok: str) -> bool:
    if tok == "go":
        return bool(
            re.search(
                r"(?<![A-Za-z0-9+#.-])(?:Go|GO)(?![A-Za-z0-9+#-]|\.[A-Za-z0-9])(?!\s+(?:live|to|through|ahead|back)\b)",
                text_raw,
            )
        )
    if tok == "iam":
        return bool(re.search(r"(?<![A-Za-z0-9])IAM(?![A-Za-z0-9])", text_raw))
    if tok == "vdi":
        return bool(re.search(r"(?<![A-Za-z0-9])VDI(?![A-Za-z0-9])", text_raw))
    if tok == "rds":
        return bool(re.search(r"(?<![A-Za-z0-9])RDS(?![A-Za-z0-9])", text_raw))
    return _contains_token(text_low, tok)


# Strict non-leaky phrasing/plural variants ONLY (never collapses distinct tools like Kafka vs Redis Streams)
_SAFE_PHRASE_EQUIV: dict[str, tuple[str, ...]] = {
    "core java": ("java", "java (17", "java 17"),
    "multi-threaded": ("multithreading", "multi-threading", "concurrency"),
    "multi-thread": ("multithreading", "multi-threading", "concurrency"),
    "vlms": ("vlm", "vision-language model", "vision-language models"),
    "agentic systems": ("agentic ai", "agentic workflows", "multi-agent"),
    "data structures and algorithms": ("data structures & algorithms", "dsa"),
    "automated testing": ("junit", "mockito", "jest", "react testing library"),
    "database optimization": ("query optimization", "indexing", "sql optimization", "connection pooling"),
    "relational database": ("postgresql", "mysql", "mssql", "sqlite", "sql"),
    "relational databases": ("postgresql", "mysql", "mssql", "sqlite", "sql"),
    "rdbms": ("postgresql", "mysql", "mssql", "sqlite", "sql"),
    "multi-turn chat": ("multi-turn", "conversational ai", "conversation"),
}


def _strip_non_evidence_profile_sections(profile_md: str) -> str:
    """Exclude Target Roles, Employment Preferences, and Contact Info from grounding evidence."""
    kept: List[str] = []
    skip = False
    for line in (profile_md or "").splitlines():
        ls = line.strip()
        if ls.startswith("## "):
            h = ls[3:].strip().lower()
            skip = h in ("target roles", "employment preferences", "contact information")
            if skip:
                continue
        if not skip:
            kept.append(line)
    return "\n".join(kept)


def _is_safe_phrase_owned(tok: str, src_low: str) -> bool:
    equivs = _SAFE_PHRASE_EQUIV.get(tok)
    if equivs and any(_contains_token(src_low, eq) for eq in equivs):
        return True
    # Strict synonym equivalence (e.g. "restful apis" <-> "rest apis", "vector dbs" <-> "vector databases",
    # "event-driven architectures" <-> "event-driven architecture"). NEVER crosses adjacent/sibling tools.
    from shared.resume_analysis import (
        _UMBRELLA_EVIDENCE_MAP,
        _strict_candidates_for_term,
        _sync_skills_taxonomies,
    )

    _sync_skills_taxonomies()
    for syn in _strict_candidates_for_term(tok):
        if syn != tok and len(syn) >= 3 and _contains_token(src_low, syn):
            return True
    # Umbrella conceptual phrases (e.g. "design patterns", "semantic search") ONLY when backed by real evidence terms
    umbrella_cands = _UMBRELLA_EVIDENCE_MAP.get(tok)
    if umbrella_cands and any(_contains_token(src_low, cand) for cand in umbrella_cands):
        return True
    # Handle versioned/slash compound labels like "java 17/21", "react 18/19" when exact base tech is owned.
    ver_base = re.match(r"^([a-z]+)\s+\d+(?:\s*/\s*\d+)*$", tok)
    if ver_base and _contains_token(src_low, ver_base.group(1)):
        return True
    return False


def find_unowned_tech_tokens(
    cand_text: str,
    source_corpus: str,
) -> List[str]:
    """Scan the entire rendered resume for ANY known technology absent from the candidate's verified profile."""
    if not cand_text or not source_corpus:
        return []
    cand_low = cand_text.lower()
    src_low = source_corpus.lower()
    unowned: List[str] = []

    for tok in _get_audit_tech_universe():
        if not _token_present_strict(cand_low, cand_text, tok):
            continue
        if _token_present_strict(src_low, source_corpus, tok):
            continue
        if _is_safe_phrase_owned(tok, src_low):
            continue
        # Double-check hyphen/dot spacing variants (e.g. "vue.js" vs "vuejs", "scikit-learn" vs "scikit learn")
        compact = tok.replace(".", "").replace("-", "").replace(" ", "")
        if len(compact) >= 5 and compact in src_low.replace(".", "").replace("-", "").replace(" ", ""):
            continue
        unowned.append(tok)

    # Also explicitly check case-sensitive "Go" / "Golang" when absent from source corpus
    if _token_present_strict(cand_low, cand_text, "go") and not _token_present_strict(src_low, source_corpus, "go"):
        if "golang" not in src_low:
            unowned.append("go")

    # Deduplicate substrings (e.g. keep "vdi debugging" without duplicate "vdi")
    dedup: List[str] = []
    for item in unowned:
        if any(item != other and item in other for other in unowned):
            continue
        dedup.append(item)
    return sorted(set(dedup))


def count_signature_anchor_metrics(cand_text: str) -> int:
    low = (cand_text or "").lower()
    seen_groups: Set[str] = set()
    for m in _SIGNATURE_ANCHOR_METRICS:
        canonical = m.replace(",", "").rstrip("+")
        if canonical in seen_groups:
            continue
        if m in low:
            seen_groups.add(canonical)
    return len(seen_groups)


def _extract_changed_bullets(candidate_text: str, source_corpus: str) -> List[str]:
    src_low = (source_corpus or "").lower()
    changed: List[str] = []
    for raw in (candidate_text or "").splitlines():
        line = raw.strip()
        if not line.startswith("- "):
            continue
        bullet = line[2:].strip()
        if len(bullet) < 25:
            continue
        probe = bullet[:40].lower()
        if probe not in src_low:
            changed.append(bullet)
    return changed


def verify_tailored_resume_grounding(
    *,
    latex_source: str,
    baseline_latex: str = "",
    plain_text: str = "",
    forbidden_terms: Optional[List[str]] = None,
    llm_json_fn: Optional[Callable[[str, Any], GroundingCheckOutput]] = None,
) -> GroundingReport:
    """Validate tailored resume text against the candidate's factual profile & baseline resume."""
    parsed = parse_candidate_profile()
    profile_text = _strip_non_evidence_profile_sections(str(parsed.get("profile_text") or ""))
    baseline_text = extract_resume_text_for_matching(baseline_latex) if baseline_latex else ""
    cand_text = plain_text or extract_resume_text_for_matching(latex_source)

    source_corpus = f"{profile_text}\n{baseline_text}"
    src_low = source_corpus.lower()
    hard_issues: List[str] = []
    warnings: List[str] = []
    unsupported_claims: List[str] = []

    cand_low = cand_text.lower()
    for leak in _DICT_LEAK_PATTERNS:
        if leak in cand_low:
            hard_issues.append(f"Corrupted serialized dict artifact detected ({leak}).")
            break

    # P0: Full-resume owned-tech allowlist scan (catches hallucinations from JD prose/responsibilities too)
    unowned_tech = find_unowned_tech_tokens(cand_text, source_corpus)
    if unowned_tech:
        hard_issues.append(
            f"Unverified technology/tool(s) absent from candidate profile: {', '.join(unowned_tech[:8])}."
        )

    # Hard-block newly invented percentage/scale/latency metrics absent from both profile markdown and baseline resume.
    src_metrics = _extract_numeric_tokens(source_corpus)
    cand_metrics = _extract_numeric_tokens(cand_text)
    invented_metrics = sorted(m for m in cand_metrics if m not in src_metrics)
    if invented_metrics:
        hard_issues.append(
            f"Unverified metric(s) not found in profile or baseline: {', '.join(invented_metrics[:6])}."
        )

    # Hard-block genuine-gap skills newly fabricated into the tailored resume.
    if forbidden_terms:
        leaked_gaps: List[str] = []
        for term in forbidden_terms:
            clean_t = str(term or "").strip()
            if len(clean_t) < 2:
                continue
            t_low = clean_t.lower()
            if (
                not _contains_token(src_low, t_low)
                and not _is_safe_phrase_owned(t_low, src_low)
                and _contains_token(cand_low, t_low)
            ):
                leaked_gaps.append(clean_t)
        if leaked_gaps:
            hard_issues.append(
                f"Fabricated genuine-gap skill(s) absent from profile: {', '.join(leaked_gaps[:6])}."
            )

    # Also run shared profile_store grounding check (stale metrics, PII leaks, unverified URLs).
    bundle = load_profile_bundle()
    shared_check = verify_text_grounding(cand_text, bundle, channel="resume")
    if shared_check["pii_leaks"]:
        hard_issues.append(f"Private PII leaked into resume: {shared_check['pii_leaks']}")
    if shared_check["stale_metrics"]:
        hard_issues.append(f"Stale superseded metrics in resume: {shared_check['stale_metrics']}")

    # P0: Protect quantified credibility anchors so tailoring never strips all real proof for vague JD echoes.
    anchor_count = count_signature_anchor_metrics_live(cand_text)
    if anchor_count < 2:
        warnings.append(
            f"Low quantified proof density: only {anchor_count} signature verified metric(s) retained (target >= 3)."
        )

    # Verify primary/current employer, years, university, and grade dynamically from profile/core/.
    primary_role = next((r for r in bundle.experience.roles if not r.is_internship and r.is_current), None) or next(
        (r for r in bundle.experience.roles if not r.is_internship), None
    )
    for role in bundle.experience.roles:
        comp_low = role.company.lower()
        start_yr = role.start_date[:4]
        if primary_role and role.id == primary_role.id and comp_low not in cand_low:
            hard_issues.append(f"Verified primary employer '{role.company}' missing from tailored resume.")
        elif comp_low in cand_low and start_yr not in cand_low:
            hard_issues.append(f"Verified employment year '{start_yr}' missing for '{role.company}'.")
    edu0 = bundle.education.entries[0]
    edu_tokens = [a.lower() for a in edu0.university_aliases] + [edu0.institution.lower(), edu0.university.lower()]
    if not any(tok in cand_low for tok in edu_tokens if tok):
        hard_issues.append(f"Verified university/college ({edu0.institution} / {edu0.university}) missing.")
    grade_val = f"{edu0.grade.value:.2f}".rstrip("0").rstrip(".")
    if grade_val not in cand_low and re.search(r"\b(?:cgpa|gpa)\s*[:\-]?\s*\d", cand_low):
        hard_issues.append(f"Modified/unverified CGPA detected (expected {edu0.grade.display}).")

    # Optional decoupled fast-tier LLM entailment check ONLY on newly rewritten bullets.
    enable_llm_check = os.getenv("ENABLE_LLM_GROUNDING_CHECK", "false").strip().lower() in (
        "1", "true", "yes", "on"
    )
    if enable_llm_check and llm_json_fn is not None:
        changed_bullets = _extract_changed_bullets(cand_text, source_corpus)[:12]
        if changed_bullets:
            bullets_block = "\n".join(f"- {b}" for b in changed_bullets)
            prompt = (
                "Check whether each tailored resume bullet below is FACTUALLY SUPPORTED by the candidate's SOURCE FACTS.\n"
                "Flag ONLY invented employers, unverified tools/frameworks never used by the candidate, fake metrics, or exaggerated ownership.\n"
                "Allow concise paraphrasing and accurate umbrella terms (e.g., FastAPI/REST -> 'backend APIs').\n"
                'Return ONLY JSON: {"grounded": true/false, "unsupported_claims": ["..."], "notes": "short"}.\n\n'
                f"SOURCE FACTS (truncated):\n{source_corpus[:5000]}\n\n"
                f"MODIFIED BULLETS:\n{bullets_block}"
            )
            try:
                verdict = llm_json_fn(prompt, GroundingCheckOutput)
                if not verdict.grounded or verdict.unsupported_claims:
                    unsupported_claims.extend(verdict.unsupported_claims[:8])
                    warnings.append(
                        f"Grounding verifier flagged {len(verdict.unsupported_claims)} potentially unsupported claim(s)."
                    )
            except AllTokensExhaustedException:
                raise
            except Exception as err:
                logger.warning("[GroundingVerifier] Optional LLM check failed (non-fatal): %s", err)

    is_grounded = len(hard_issues) == 0 and len(unsupported_claims) == 0
    if hard_issues or warnings:
        logger.info(
            "[GroundingVerifier] grounded=%s hard=%d warnings=%d unowned=%s anchors=%d",
            is_grounded,
            len(hard_issues),
            len(warnings),
            unowned_tech[:5],
            anchor_count,
        )
    return GroundingReport(
        grounded=is_grounded,
        hard_issues=hard_issues,
        warnings=warnings,
        unsupported_claims=unsupported_claims,
        unowned_tech_found=unowned_tech,
        anchor_metrics_retained=anchor_count,
    )
