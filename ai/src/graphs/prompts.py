import json


def _trim_jd_smart(text: str, max_chars: int = 14000) -> str:
    """Keep both top (role/overview) and bottom (requirements/qualifications) of long JDs."""
    if not text or len(text) <= max_chars:
        return text or ""
    head_len = int(max_chars * 0.65)
    tail_len = max_chars - head_len - 60
    return f"{text[:head_len]}\n\n[...middle section truncated for length...]\n\n{text[-tail_len:]}"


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
11. "employment_type" (String): "Full-time", "Part-time", "Contract", "Freelance", "Intern", "Full-time (Implied)", or "Not provided".
12. "responsibilities" (Array of Strings): 5-8 key responsibilities describing day-to-day engineering work. [] if absent.
13. "domain" (String): Most accurate primary discipline from:
    "Full-Stack Development", "Frontend Development", "Backend Development", "AI / LLM Engineering", "AI / ML Engineering", "Agentic AI Engineering", "Forward Deployed Engineering", "Machine Learning Engineering", "General Software Engineering", "Web Development", "Java Backend Engineering", "AI Platform Engineering", "Distributed Systems", "Mobile Development (iOS)", "Mobile Development (Android)", "Data Engineering", "DevOps / Infrastructure", "Cloud Engineering", "QA / Testing", "Security Engineering", "Game Development", "Embedded Systems", "Enterprise ERP/CRM", "IT Service Management", "Robotic Process Automation", "Systems Programming".
    Note: Backend/API roles supporting mobile apps belong to "Backend Development", NOT Mobile Development. Do NOT classify a role as AI/LLM solely for mentioning AI coding tools (Cursor/Copilot) or an "AI-native" company tagline.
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

    return f"""You are a sharp, calibrated technical recruiter evaluating whether this candidate should apply to the job below.
Classify the job into EXACTLY ONE category based on its ACTUAL responsibilities and required technologies (NOT isolated keywords):
1. "AI" (HIGHEST priority — MAXIMUM reasonable flexibility)
2. "MERN" (MEDIUM priority — MODERATE flexibility)
3. "Java" (LOWEST priority — STRICT eligibility checks)
4. "OTHER" (COMPLETELY IGNORE — MUST return eligible="NO", match_tier="NO")

CANDIDATE PROFILE SUMMARY:
{profile_text}
{evidence_block}
{portal_ctx}STRUCTURED JOB DESCRIPTION:
{jd_str}
{notes_block}
CANDIDATE'S THREE VERIFIED TRACKS (~2.8 years total: 2+ yrs full-time at Infosys + 6 mo internship):
1. "AI" — AI / Agentic AI / ML / Applied AI / Forward Deployed Engineer (FDE) / GenAI / LLM:
   - Python (AsyncIO), FastAPI, GenAI/LLMs, Multi-Agent Orchestration, LangGraph, LangChain, ReAct, MCP, Claude Agent SDK, Google ADK, A2A, Function Calling, Agent Memory, LLM Gateway, Hybrid RAG (Qdrant, FAISS, BM25, TF-IDF, Cross-Encoder Reranking), VLMs, OCR/IDP, Voice AI (Faster-Whisper STT, TTS), Prompt/Context Engineering, Structured Outputs (Pydantic), Caching, Evals (LangSmith, Langfuse, Ragas, LLM-as-a-Judge), Guardrails, PyTorch, Hugging Face, AWS Bedrock, GCP Vertex AI/Cloud Run, Snowflake Cortex/SPCS, paired with React & Node.js.
2. "MERN" — React, Next.js, Node.js, Express.js, NestJS, GraphQL, SQL, MongoDB, Frontend & Full-Stack JS/TS Web Dev:
   - React 18/19, Next.js, TypeScript, JavaScript (ES6+), Redux Toolkit, Zustand, TanStack Query, React Router, Module Federation MFEs, Tailwind CSS, Vite, Jest, React Testing Library, Node.js, Express.js, NestJS, GraphQL, gRPC, WebSockets, SSE, Stripe API, PostgreSQL, MongoDB, Cassandra, MySQL, MSSQL, SQLite, Redis, Docker, Kubernetes, CI/CD, AWS, GCP.
3. "Java" — Java / Spring / Spring Boot Backend & Java Full-Stack:
   - Java (17/21), Spring Boot, Spring Security, Spring Data JPA, Hibernate, JUnit 5, Mockito, REST APIs, gRPC (Protobuf), Microservices, Distributed Systems, Redis Streams/Pub-Sub/DLQ, Transactional Outbox, Idempotency, Rate Limiting, PostgreSQL, MySQL, MSSQL, MongoDB, B-Tree Indexing, EXPLAIN ANALYZE, HikariCP, ACID, CTEs, JWT/OAuth2/RBAC, Docker, Jenkins/GitHub Actions, AWS, GCP, plus React/TS/Redux Toolkit/TanStack Query.

PRIORITY CLASSIFICATION & ANTI-FALSE-POSITIVE RULES:
- Analyze actual day-to-day RESPONSIBILITIES, mandatory `required_core_skills`, `domain`, and title together.
- Do NOT classify as "AI" solely from: "AI-native" / "AI-powered" company buzzwords, AI coding tools (Cursor, GitHub Copilot, Claude Code), an "AI Team" label on a pure Java/MERN backend role, or a preferred/bonus AI bullet.
- Java + Spring Boot + React full-stack MUST be classified as "Java" (NOT "MERN").
- Node.js / Express.js / NestJS / Next.js / GraphQL backend (even if titled "Backend Engineer") MUST be classified as "MERN" (NOT "Java").
- React + Node.js + Express + SQL full-stack with only light OpenAI/LLM API calls or Cursor/Copilot MUST be classified as "MERN".
- Pure AI/ML/Agentic/LLM/RAG/GenAI/Applied AI/Forward Deployed Engineer roles (even if paired with React/Node/Python/Java) MUST be classified as "AI".
- Classify as "OTHER" (and REJECT: eligible="NO", match_tier="NO") if the job is unrelated to AI, MERN, or Java:
  * Pure Python/Django/Flask backend with NO AI/ML/LLM/Agentic work and NO React/Node/Java.
  * Pure Go/Rust/Scala/Elixir/C++ backend, PHP/Laravel/WordPress, C#/.NET/ASP.NET, Ruby/Rails.
  * Native/cross-platform Mobile-only (Swift/iOS/Kotlin/Android/Flutter/React Native).
  * Pure Data Engineering (ETL/PySpark/Spark/Databricks/Airflow/dbt without AI/ML engineering), pure DevOps/SRE/Infra, QA/SDET, Embedded/AUTOSAR, Game/3D/Avatar/XR Dev (Unity/Unreal Engine/Three.js/WebGL/Godot/Blender/visemes/blendshapes), real-time A/V media engines (WebRTC/LiveKit/Agora/GStreamer), Robotics (ROS/Gazebo/SLAM), Blockchain/Web3 (Solidity), ERP/CRM/Low-Code (Salesforce/SAP/ServiceNow/Shopify/UiPath/Power BI/Copilot Studio), Sales/Support/Non-coding roles — REJECT as OTHER even if the JD also mentions LLM/STT/TTS/AI.
  * Note: OR-alternatives like "Java / C++ / Python" or "React / Angular / Vue" satisfy the track if the candidate matches a listed option (Java, React, Node.js, TypeScript).
  * Ignore `preferred_skills` / bonus tools when rejecting.

TIERED ELIGIBILITY RULES (STRICTLY DIFFERENTIATED):
- GLOBAL EMPLOYMENT TYPE RULE (ALL TRACKS): STRICT Full-Time only. ALWAYS REJECT Intern/Internship/Trainee/Apprentice/Co-op, Freelance/Freelancer, Part-time, Contract/Temporary/C2H/C2C roles across AI, MERN, and Java.

1. "AI" (Priority 1 — FLEXIBLE):
   - Experience: HIGH for 0-3.5 yrs min; STRETCH for 3.5-4.9 yrs min (e.g., 4+ or 4-6). NO for 5+ yrs min (or 4-8+/5-10+ senior ranges), Principal/Director/VP/Head of/Manager/Intern/Trainee/Freelance.
   - Location: FULLY FLEXIBLE — accept Remote (India/Worldwide), India on-site/hybrid, AND international/relocation/US/EU roles (mark non-India locations as STRETCH rather than rejecting).
   - Employment Type: STRICT Full-Time only (reject Contract/Freelance/Part-time/Intern).
   - Skills: Require >= 40% mandatory core skill match. Allow at most 1 adjacent ML/Data/Infra tool (Databricks, Airflow, PySpark, C++, CUDA, Go, Kafka) as STRETCH when genuine AI/ML/LLM/Agentic fit exists. Reject specialized non-target primary disciplines (Unity/Unreal/Three.js/WebGL/3D avatar/WebRTC/LiveKit/ROS/Solidity/ERP).
   - When torn between STRETCH and NO on a real AI/ML/Agentic/FDE role meeting experience, full-time & core stack floors, choose "STRETCH".

2. "MERN" (Priority 2 — MODERATE FLEXIBILITY):
   - Experience: HIGH for 0-3.5 yrs min; STRETCH for 3.5-4.9 yrs min. NO for 5+ yrs min (or 4-8+ senior ranges), Staff/Principal/Director/VP/Head of/Manager/Tech Lead/Team Lead/SDE-3/Intern/Trainee/Freelance.
   - Location: Accept Remote (India/Worldwide/APAC) and all Indian cities. Reject explicit non-India on-site/hybrid or non-India-restricted remote (e.g. US-only, UK-only, EU-only).
   - Employment Type: STRICT Full-Time only (reject Contract/Freelance/Part-time/Intern).
   - Skills: Require >= 45% mandatory core skill match. Allow 1 adjacent web tool (Angular/Vue alongside TS/Node, Prisma, Kafka, Django/Flask alongside Node) as STRETCH. Reject off-stack PHP/.NET/Ruby/Salesforce/Unity/Unreal/WebRTC/etc.

3. "Java" (Priority 3 — STRICT):
   - Experience: HIGH for 0-3 yrs min (or 0-4/1-3/2-4 ranges); STRETCH only for 3-4.9 yrs min (max < 7). NO for 5+ yrs min (or 4-7+ senior ranges), Staff/Principal/Director/VP/Head of/Manager/Technical Architect/Tech Lead/Team Lead/Engineering Lead/SDE-3/Intern/Trainee/Freelance.
   - Location: Accept Remote (India/Worldwide) and Bangalore/Bengaluru/Pune/Hyderabad; mark other Indian cities as STRETCH; REJECT non-India on-site/hybrid or non-India-restricted remote.
   - Employment Type: STRICT Full-Time only (reject Contract/Freelance/Part-time/Intern).
   - Skills: Require strong core Java/Spring Boot match (ratio >= 50%). Do NOT give free passes on incompatible primary stacks or seniority mismatches.

4. "OTHER" (Priority 4 — IGNORE):
   - ALWAYS return role_category="OTHER", eligible="NO", match_tier="NO".

OUTPUT FORMAT:
Output ONLY a valid JSON object (no markdown fences):
{{
  "role_category": "AI" or "MERN" or "Java" or "OTHER",
  "role_domain": "Actual domain/discipline of this job",
  "role_domain_match": true or false,
  "core_skills_required": ["ONLY mandatory core skills for this role"],
  "candidate_has_core_skills": ["mandatory skills the candidate has"],
  "candidate_missing_core_skills": ["ONLY mandatory skills the candidate truly lacks — exclude preferred/bonus/OR-siblings"],
  "core_skill_match_ratio": 0.0 to 1.0,
  "seniority_level": "intern/junior/mid/senior/staff/principal/lead/manager",
  "seniority_compatible": true or false,
  "match_tier": "HIGH" or "STRETCH" or "NO",
  "reasoning": "2-3 concise sentences explaining role category, responsibilities, stack, exp/location tier fit, and verdict.",
  "eligible": "YES or NO"
}}
"""


def get_resume_selection_prompt(
    structured_jd: dict,
    resume_profiles_text: str,
    job_role: str = "",
    role_category: str = "",
) -> str:
    jd_str = json.dumps(structured_jd, indent=2, ensure_ascii=False)
    role_ctx = f"PORTAL JOB TITLE: {job_role}\n" if job_role else ""
    cat_ctx = f"CLASSIFIED ROLE CATEGORY (PRIORITY TRACK): {role_category}\n" if role_category else ""

    return f"""You are an expert technical recruiter choosing the BEST content-verified resume among 3 options for an ALREADY-APPROVED eligible job.
You MUST choose one of: "AI", "MERN", or "Java". Never reject the job or return "NONE".

{role_ctx}{cat_ctx}STRUCTURED JOB DESCRIPTION:
{jd_str}

CANDIDATE'S 3 CONTENT-VERIFIED RESUMES (ignore filenames; match ONLY the verified skills/projects below):
{resume_profiles_text}

STRICT SELECTION & ALIGNMENT RULES:
- AI jobs get "AI"; MERN jobs get "MERN"; Java jobs get "Java".
1. "AI" — Verified AI/Agentic AI/FDE resume (LangGraph, LangChain, MCP, Claude Agent SDK, Google ADK, Hybrid RAG, Qdrant, FAISS, PyTorch, Hugging Face, Evals, Python, FastAPI + light React/Node/SQL):
   - Choose for ALL AI Engineer, Software Engineer AI, Agentic AI, ML Engineer, Applied AI, FDE, GenAI, LLM, RAG, AI Platform, AI Full-Stack roles.
   - Does NOT contain Java, Spring Boot, Next.js, Express.js, NestJS, or GraphQL.
2. "MERN" — Verified Full-Stack / Frontend / Node.js resume (React 18/19, Next.js, TypeScript, JS, Redux/Zustand/TanStack Query, Module Federation, Tailwind, Jest/RTL, Node.js, Express.js, NestJS, GraphQL, MongoDB, PostgreSQL, SQL, Redis, Docker, K8s + light applied AI):
   - Choose for Frontend, Full-Stack JS/TS, MERN, React, Next.js, Node.js/Express/NestJS/GraphQL Backend, and Web/Product Engineer roles.
   - Choose when React + Node.js + SQL dominates with only LIGHT AI API calls or AI coding tools (Cursor/Copilot).
   - Does NOT contain Java, Spring Boot, Hibernate, JPA, JUnit, Python, FastAPI, LangGraph, LangChain, or MCP.
3. "Java" — Verified Java / Spring Boot Backend & Distributed Systems resume (Java 17/21, Spring Boot, Spring Security, Spring Data JPA, Hibernate, JUnit 5, Mockito, Microservices, gRPC, Redis Streams, PostgreSQL/MySQL/MSSQL/MongoDB + light React/TS/Redux/TanStack Query & light applied AI):
   - Choose for ALL Java, Spring, Spring Boot backend, microservices, distributed systems, AND Java/Spring Boot + React full-stack roles (since "MERN" has ZERO Java/Spring!).
   - Does NOT contain Node.js, Express.js, NestJS, Next.js, GraphQL, Python, FastAPI, LangGraph, LangChain, or MCP.

EDGE-CASE TIE-BREAKERS:
- AI / Agentic / LangGraph / MCP / RAG / Evals / ML / FDE + React/Node -> "AI" (secondary: "MERN")
- AI + Java/Spring -> "AI" (secondary: "Java")
- React + Node.js + Express + SQL + light LLM API / Cursor / Copilot -> "MERN" (secondary: "AI")
- Java / Spring Boot + React full-stack -> "Java" (secondary: "MERN") — NEVER "MERN"!
- Java / Spring Boot + light/preferred AI -> "Java" (secondary: "AI")
- Node.js / Express.js / NestJS / GraphQL Backend (no Java/Spring, no deep AI) -> "MERN" (secondary: "Java") — NEVER "Java"!
- Ignore `preferred_skills` when required core skills already decide the track.

OUTPUT FORMAT:
Output ONLY a valid JSON object (no markdown fences):
{{
  "fit_resume": "AI" or "MERN" or "Java",
  "secondary_resume": "AI" or "MERN" or "Java" or null,
  "reasoning": "1-2 concise sentences explaining why this verified resume matches the job's role category, responsibilities, and core skills."
}}
"""
