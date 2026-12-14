import json


def _trim_jd_smart(text: str, max_chars: int = 14000) -> str:
    """Keep both top (role/overview) and bottom (requirements/qualifications) of long JDs."""
    if not text or len(text) <= max_chars:
        return text or ""
    head_len = int(max_chars * 0.65)
    tail_len = max_chars - head_len - 60
    return f"{text[:head_len]}\n\n[...middle section truncated for length...]\n\n{text[-tail_len:]}"


def get_cleaning_prompt(text: str) -> str:
    return f"""You are a strict text-processing engine. Your task is to clean and normalize the provided raw job description text.

Raw Job Description:
{text}

CLEANING INSTRUCTIONS:
1. Strip all HTML tags, emojis, special character icons, and visual separators (e.g., '---', '***').
2. Fix encoding artifacts: Normalize unicode escapes (e.g., '\\u2019' to standard apostrophe "'") and handle raw '\\n' tags by converting them to actual line breaks.
3. Remove boilerplate noise: Delete EEO disclaimers, diversity statements, "Apply Now" links, standard legal footers, and conversational introductions.

STRICT PRESERVATION RULES:
- DO NOT SUMMARIZE, PARAPHRASE, OR RESTRUCTURE. Preserve exact wording and ALL technical details, skills, tools, and years of experience.
- Output ONLY the cleaned plain text (no markdown fences, no commentary).
"""


def get_structuring_prompt(
    text: str,
    raw_text: str = "",
    job_role: str = "",
    company: str = "",
) -> str:
    header_parts = []
    if job_role:
        header_parts.append(f"PORTAL JOB TITLE: {job_role}")
    if company:
        header_parts.append(f"COMPANY: {company}")
    header_section = ("\n".join(header_parts) + "\n\n") if header_parts else ""

    jd_body = _trim_jd_smart(text, max_chars=14000)

    return f"""Analyze the job posting below and extract a structured JSON object.

{header_section}Job Description:
{jd_body}

EXTRACTION RULES:
- Extract ONLY facts present in the PORTAL JOB TITLE, COMPANY, or Job Description. Do NOT invent skills or tools.
- Never replace a specific PORTAL JOB TITLE (e.g., "PHP Developer", "TechOps Manager", "Data Engineer") with a generic title like "Full Stack Developer".
- STRICTLY SEPARATE MANDATORY vs PREFERRED / NICE-TO-HAVE:
  * Put ONLY mandatory/core requirements in "required_core_skills".
  * Put "preferred", "nice to have", "bonus", "plus", "good to have", or "familiarity with" technologies in "preferred_skills".
  * Put general process/tooling (Git, Jira, Agile, Scrum, Linux, CI/CD) in "secondary_skills".
- OR-ALTERNATIVES RULE: When the JD allows choices such as "Java, C++, or C#", "React/Angular/Vue", "Java or Kotlin", or "Python/Go", group them as ONE string separated by " / " (e.g., "Java / C++ / C#", "React / Angular / Vue") inside "required_core_skills". Do NOT split OR-choices into separate mandatory items.
- EXPERIENCE NORMALIZATION:
  * Convert months to years (e.g., "18 months" -> 1.5, "24 months" -> 2, "18-36 months" -> min 1.5, max 3).
  * For "Up to 5 years" or "0 - 5 years" -> min 0, max 5.
  * Ignore years mentioned only under "preferred", "bonus", or company age (e.g., "we have 10+ years in business").
  * If no REQUIRED experience number is stated, use null.

JSON SCHEMA:
1. "role" (String): Exact official job title. Prefer explicit title from JD or PORTAL JOB TITLE.
2. "required_core_skills" (Array of Strings): Mandatory primary technical skills, languages, frameworks, platforms. Group OR-choices with " / ".
3. "preferred_skills" (Array of Strings): Nice-to-have / plus / bonus / preferred skills (never mix into required_core_skills).
4. "secondary_skills" (Array of Strings): Supporting tooling/methodology skills (Git, Docker, CI/CD, Agile, Jira, Linux, etc.).
5. "experience" (String): Exact required experience phrase (e.g., "0 - 5 years", "2+ years", "24 months"), or "Not provided".
6. "required_min_exp_years" (Number or null): Numeric minimum required experience in years.
7. "required_max_exp_years" (Number or null): Numeric maximum required experience in years (null if open-ended like "3+ years").
8. "education" (String): Degree requirements, or "Not provided".
9. "salary" (String): Exact salary range/currency (if foreign currency, add approximate INR LPA in brackets), or "Not provided".
10. "location" (String): Job location(s), or "Not provided".
11. "employment_type" (String): "Full-time", "Contract", "Intern", "Full-time (Implied)", or "Not provided".
12. "responsibilities" (Array of Strings): 5-8 key responsibilities describing day-to-day engineering work. [] if absent.
13. "domain" (String): Most accurate primary discipline from:
    "Full-Stack Development", "Frontend Development", "Backend Development", "AI / LLM Engineering", "General Software Engineering", "Web Development", "Java Backend Engineering", "AI Platform Engineering", "Distributed Systems", "Mobile Development (iOS)", "Mobile Development (Android)", "Data Engineering", "DevOps / Infrastructure", "Cloud Engineering", "QA / Testing", "Security Engineering", "Game Development", "Embedded Systems", "Enterprise ERP/CRM", "IT Service Management", "Robotic Process Automation", "Systems Programming".
    Note: Backend/API roles supporting mobile apps belong to "Backend Development", NOT Mobile Development.
14. "extra" (Array of Strings): Operational notes only if stated (e.g., "Remote", "On-call rotation", "Night shift"), else [].

OUTPUT FORMAT:
Output ONLY a valid JSON object matching these keys (no markdown fences, no commentary):
{{
  "role": "",
  "required_core_skills": [],
  "preferred_skills": [],
  "secondary_skills": [],
  "experience": "",
  "required_min_exp_years": null,
  "required_max_exp_years": null,
  "education": "",
  "salary": "",
  "location": "",
  "employment_type": "",
  "responsibilities": [],
  "domain": "",
  "extra": []
}}
"""


def get_eligibility_prompt(
    structured_jd: dict,
    profile_text: str,
    evidence_summary: str = "",
    job_role: str = "",
    company: str = "",
    context_notes: str = "",
) -> str:
    jd_str = json.dumps(structured_jd, indent=2, ensure_ascii=False)
    portal_ctx = ""
    if job_role or company:
        portal_ctx = f"PORTAL TITLE: {job_role or 'N/A'} | COMPANY: {company or 'N/A'}\n"

    notes_block = f"\nPIPELINE CONTEXT NOTES:\n{context_notes}\n" if context_notes else ""

    evidence_block = ""
    if evidence_summary and len(profile_text) + len(evidence_summary) < 18000:
        evidence_block = f"\nCANDIDATE EVIDENCE:\n{evidence_summary}\n"

    return f"""You are a sharp, fair technical recruiter evaluating whether this candidate should apply to the job below.
GOAL: DO NOT MISS ANY GOOD ELIGIBLE JOB. Reject clear stack/domain/seniority mismatches, but APPROVE strong matches ("HIGH") AND realistic adjacent/growth matches ("STRETCH").

CANDIDATE PROFILE SUMMARY:
{profile_text}
{evidence_block}
{portal_ctx}STRUCTURED JOB DESCRIPTION:
{jd_str}
{notes_block}
CANDIDATE'S THREE PROVEN RESUME TRACKS (~2.8 years total: 2+ yrs full-time at Infosys + 6 mo internship):
1. AI / Agentic AI / Forward Deployed AI Engineer:
   - Python (AsyncIO), FastAPI, GenAI/LLMs, Multi-Agent Orchestration, LangGraph, LangChain, ReAct, MCP, Claude Agent SDK, Google ADK, A2A, Function Calling, Agent Memory, LLM Gateway, Hybrid RAG (Qdrant, FAISS, BM25, TF-IDF, Cross-Encoder Reranking), VLMs, OCR/IDP, Voice AI (Faster-Whisper), Prompt/Context Engineering, Structured Outputs (Pydantic), Caching, Evals (LangSmith, Langfuse, Ragas, LLM-as-a-Judge), Guardrails, AWS Bedrock, GCP Vertex AI/Cloud Run, Snowflake Cortex/SPCS, paired with React & Node.js.
2. Backend / Java / Distributed Systems Engineer:
   - Java (17/21), Spring Boot, Spring Security, Spring Data JPA, Hibernate, JUnit 5, Mockito, REST APIs, gRPC (Protobuf), Microservices, Distributed Systems, Event-Driven/Message Queues/Worker Pools, Redis Streams/Pub-Sub/DLQ, Transactional Outbox, Idempotency, Rate Limiting, PostgreSQL, MySQL, MSSQL, MongoDB, B-Tree Indexing, EXPLAIN ANALYZE, HikariCP, ACID, CTEs, JWT/OAuth2/RBAC, Docker, Jenkins/GitHub Actions, AWS, GCP, LeetCode Knight (2,012, 1,100+ DSA).
3. Full-Stack / Frontend / Product Software Engineer:
   - React 18/19, Next.js, TypeScript, JavaScript (ES6+), Redux Toolkit, Zustand, TanStack Query, React Router, Micro-Frontends (Module Federation), Tailwind CSS, Vite, Jest, React Testing Library, Node.js, Express.js, NestJS, GraphQL, gRPC, WebSockets, SSE, Stripe API, PostgreSQL, MongoDB, Cassandra, MySQL, MSSQL, SQLite, Redis, Docker, Kubernetes, CI/CD, AWS, GCP.

TIERED EVALUATION RULES (RECALL-FIRST):

1. PRIMARY STACK & LANGUAGE FIT:
   - REJECT ("NO") ONLY when the job's defining MANDATORY primary language/platform is outside all 3 tracks with NO candidate-track alternative:
     * PHP, Laravel, WordPress, Drupal, Symfony, CodeIgniter
     * C#, .NET, ASP.NET, Entity Framework, Blazor, SharePoint / SPFx
     * Ruby, Ruby on Rails
     * Native/Cross-platform Mobile-only (Swift, Objective-C, iOS, Kotlin, Android SDK, Jetpack Compose, Flutter, React Native)
     * Pure Embedded / Graphics / Hardware (C/C++ embedded, CUDA, OpenGL, AUTOSAR, CAD, MATLAB/Simulink)
     * Enterprise Low-Code / ERP / BI (Salesforce/Apex, ServiceNow, SAP/ABAP, Shopify/Liquid, UiPath/RPA, Power Platform, Copilot Studio, Power BI, Tableau, Denodo, FileMaker)
     * Strict single-language Go / Scala / Elixir backend role requiring deep production years in that language with no Java/Python/Node alternative
   - ANTI-FALSE-POSITIVE RULE: Matching only generic web/DB basics (HTML, CSS, JS, SQL, MySQL, Git, REST, Docker) does NOT qualify for PHP, .NET, Ruby, Shopify, Salesforce, or ServiceNow.
   - OR-ALTERNATIVES RULE: If a requirement lists choices (e.g., "Java / C++ / C#", "Java / Kotlin", "Python or Go", "React / Angular / Vue"), the candidate SATISFIES it if strong in at least one listed option (Java, Python, React, Node, TypeScript).
   - PREFERRED / BONUS SKILLS RULE: NEVER reject a job for missing `preferred_skills`, bonus tools, "plus" skills, or team context (e.g., a Java/Node backend role building APIs for an Android/iOS team IS eligible). Do NOT put preferred/nice-to-have skills into `candidate_missing_core_skills`.
   - ADJACENT STACK ("STRETCH"): Approve as "STRETCH" when core track matches strongly and only 1-2 adjacent/learnable tools are missing (e.g., Kafka alongside Redis Streams/microservices, Angular/Vue alongside React, Django/Flask alongside FastAPI, Prisma alongside SQL/JPA, Go alongside Node/Python/Java, Elasticsearch alongside PostgreSQL/vector search).

2. DOMAIN & ROLE FUNCTION FIT:
   - Compatible: Full-Stack, Frontend, Backend, AI / LLM / Agentic / Forward Deployed AI, General SWE, Web Dev, Java Backend, AI Platform, Distributed Systems, Cloud Application Dev (coding backend/API/AI apps), Product Engineer, Founding Engineer.
   - REJECT ("NO") if the job's PRIMARY day-to-day function is:
     * Pure Data Engineering (ETL/ELT pipelines, PySpark, Spark, Databricks, Hadoop, Airflow, dbt, Data Warehousing)
     * Pure Infra / SRE / Cluster Admin (Terraform, Helm, Ansible, bare K8s ops as sole focus)
     * Pure QA / Manual Testing / SDET
     * Non-coding Support / Sales / Auditing / Procurement / Consulting SME
     * Mobile-only, Game Dev, Embedded, Systems-only, ERP/CRM, ITSM, RPA

3. SENIORITY & EXPERIENCE FIT (~2.8 yrs total experience):
   - "HIGH": 0-4 yrs min (including 0-2, 0-5, 1-3, 1-5, 2-4, 2-5, 3-5, "up to 5 years", "24 months"), Associate, SDE-1, SDE-2, Mid-level, Product/Founding/AI/Forward Deployed Engineer.
   - "STRETCH": 3-5, 4+, 4-6, or 5+ yrs IC Software/AI/Backend/Full-Stack roles (including "AI Solutions Architect" / "Solutions Architect" at <= 4-5 yrs) when core stack strongly aligns and it is hands-on engineering (not people management or exec architecture).
   - "NO": Explicit minimum 6+ years (or 5-8+ / 5-10+ yrs), or leadership/exec/non-target titles: Staff, Principal, Director, VP, Head of, Manager, Assistant Manager, Technical Architect, Enterprise Architect, Tech Lead, Team Lead, SDE-3, pure Intern/Trainee.

4. TIE-BREAKING FOR RECALL:
   - If you are genuinely torn between "STRETCH" and "NO" on a real Software/AI/Backend/Full-Stack role with overlapping stack, choose "STRETCH" so the user can review it.

OUTPUT FORMAT:
Output ONLY a valid JSON object (no markdown fences):
{{
  "role_domain": "Actual domain/discipline of this job",
  "role_domain_match": true or false,
  "core_skills_required": ["ONLY mandatory core skills for this role"],
  "candidate_has_core_skills": ["mandatory skills the candidate has"],
  "candidate_missing_core_skills": ["ONLY mandatory skills the candidate truly lacks — exclude preferred/bonus/OR-siblings"],
  "core_skill_match_ratio": 0.0 to 1.0,
  "seniority_level": "intern/junior/mid/senior/staff/principal/lead/manager",
  "seniority_compatible": true or false,
  "match_tier": "HIGH" or "STRETCH" or "NO",
  "reasoning": "2-3 concise sentences explaining stack, domain, seniority fit/stretch/mismatch, and verdict.",
  "eligible": "YES or NO"
}}
"""


def get_resume_selection_prompt(
    structured_jd: dict,
    resume_profiles_text: str,
    job_role: str = "",
) -> str:
    jd_str = json.dumps(structured_jd, indent=2, ensure_ascii=False)
    role_ctx = f"PORTAL JOB TITLE: {job_role}\n" if job_role else ""

    return f"""You are an expert technical recruiter choosing the BEST resume among 3 options for an ALREADY-APPROVED eligible job.
You MUST choose one of: "AI", "Backend", or "FullStack". Never reject the job or return "NONE".

{role_ctx}STRUCTURED JOB DESCRIPTION:
{jd_str}

CANDIDATE'S 3 RESUMES:
{resume_profiles_text}

SELECTION & TIE-BREAKING RULES (MATCH ACTUAL RESUME CONTENTS — WEIGHT `required_core_skills` OVER `preferred_skills`):
1. "AI" — Mostly AI, with a little full-stack (React, Node.js, TypeScript, SQL/PostgreSQL) + ONLY resume with Python & FastAPI:
   - Choose when AI/Agentic AI/LLM/RAG/Evals/Multimodal/Voice/OCR/Forward Deployed AI is the PRIMARY focus (even if paired with React, Node.js, FastAPI, or SQL).
   - Also choose for Python / FastAPI backend roles (even without AI), unless Java/Spring is also required as primary or it's an OR-choice like "Java or Python".
   - Does NOT contain Java, Spring Boot, Next.js, Express, NestJS, or GraphQL.
2. "FullStack" — Mostly React + Node.js + SQL + Full-Stack, with a little applied AI (GenAI, LLMs, RAG, prompting, caching, token streaming):
   - Choose for Frontend (React/Next.js/TS/Module Federation/Tailwind/Jest), Full-Stack web (React + Node.js/Express/NestJS/GraphQL/SQL/MongoDB/Cassandra/Redis), MERN, Product/Web/SaaS Engineer, Kubernetes/Stripe full-stack roles.
   - Choose for Node.js / Express / NestJS / GraphQL **Backend** roles (even if the title says "Backend Engineer" — "Backend" has ZERO Node.js/Express/NestJS!).
   - Choose when the role is primarily React + Node.js + SQL full-stack with only LIGHT applied AI (e.g., integrating OpenAI/LLM APIs, prompt engineering, basic RAG, or streaming) — OR mentions only AI coding tools (Cursor, Copilot, Claude Code).
   - Does NOT contain Java, Spring Boot, Python, FastAPI, LangGraph, LangChain, or MCP.
3. "Backend" — Mostly Java (17/21) & Spring Boot (+ Microservices, gRPC, Distributed Systems, SQL/Redis performance), with a little full-stack React (React, TS, Redux Toolkit, TanStack Query) & light applied AI:
   - Choose for ALL Java / Spring Boot backend, microservices, distributed systems, AND Java/Spring Boot + React full-stack roles (since "FullStack" has ZERO Java/Spring!).
   - Also choose for language-agnostic or OR-choice ("Java / C++ / Python") backend / DSA-heavy SDE-1 / SDE-2 roles with no frontend/Node focus.
   - Does NOT contain Node.js, Express, NestJS, Next.js, GraphQL, Python, or FastAPI.

EDGE-CASE TIE-BREAKERS:
- AI / Agentic / LangGraph / MCP / RAG / Evals / Multimodal / Voice primary + React/Node/SQL -> "AI" (secondary: "FullStack")
- React + Node.js + SQL primary + light LLM API / GenAI / RAG / streaming -> "FullStack" (secondary: "AI")
- React + Node.js + SQL + "AI coding tools (Cursor/Copilot)" only -> "FullStack" (secondary: "AI")
- Java / Spring Boot + React full-stack -> "Backend" (secondary: "FullStack") — NEVER "FullStack"!
- Java / Spring Boot + light applied AI (LLM/RAG bonus) -> "Backend" (secondary: "AI")
- Java / Spring Boot + deep AI/LangGraph/Agentic primary -> "AI" (secondary: "Backend")
- Node.js / Express / NestJS / GraphQL Backend (no Java/Spring, no AI) -> "FullStack" (secondary: "Backend") — NEVER "Backend"!
- Python / FastAPI Backend (no Java/Spring, no AI) -> "AI" (secondary: "Backend") — ONLY resume with Python/FastAPI!
- OR-choice "Java / Python / C++" SDE (no AI, no frontend) -> "Backend" (secondary: "AI")
- OR-choice "Java / Node.js" + React full-stack -> "FullStack" (secondary: "Backend") if React/TS/Node dominate, else "Backend" (secondary: "FullStack")
- Ignore `preferred_skills` when a required primary stack already selects a resume (e.g., required React+Node with preferred Java -> "FullStack"; required Java+Spring with preferred React/GenAI -> "Backend").
- General SDE with no language or UI signals -> "Backend" (secondary: "FullStack"). Product/Founding Engineer with UI + API -> "FullStack" (secondary: "Backend"). Founding AI Engineer -> "AI" (secondary: "FullStack").

OUTPUT FORMAT:
Output ONLY a valid JSON object (no markdown fences):
{{
  "fit_resume": "AI" or "Backend" or "FullStack",
  "secondary_resume": "AI" or "Backend" or "FullStack" or null,
  "reasoning": "1-2 concise sentences explaining why this resume maximizes callback odds."
}}
"""
