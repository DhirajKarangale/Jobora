import json


def get_cleaning_prompt(text: str) -> str:
    return f"""You are a strict text-processing engine. Your task is to clean and normalize the provided raw job description text. 

Raw Job Description:
{text}

CLEANING INSTRUCTIONS:
1. Strip all HTML tags, emojis, special character icons, and visual separators (e.g., '---', '***').
2. Fix encoding artifacts: Normalize unicode escapes (e.g., '\\u2019' to standard apostrophe "'") and handle raw '\\n' tags by converting them to actual line breaks.
3. Remove boilerplate noise: Delete EEO (Equal Employment Opportunity) disclaimers, diversity statements, "Apply Now" links, standard legal footers, and conversational introductions.

STRICT PRESERVATION RULES:
- DO NOT SUMMARIZE, PARAPHRASE, OR RESTRUCTURE. You must keep the exact original wording, sentence structure, and bullet points for all Responsibilities, Requirements, Qualifications, Tech Stack, and Role Descriptions.
- Preserve ALL technical details, skills, tools, and years of experience EXACTLY as they appear in the source text.
- Do NOT invent, infer, or extrapolate any information. 

OUTPUT FORMAT:
Output ONLY the cleaned plain text. 
Do NOT wrap the output in markdown code blocks (e.g., do not use ```text or ```). 
Do NOT include any conversational filler before or after the text (e.g., do not say "Here is the cleaned text:").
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
    header_block = "\n".join(header_parts)
    header_section = f"{header_block}\n\n" if header_block else ""

    # Avoid bloating tokens when `text` already contains the full description
    max_jd_chars = 14000
    jd_body = text[:max_jd_chars] if len(text) > max_jd_chars else text

    return f"""Analyze the job posting below and extract a structured JSON object.

{header_section}Job Description:
{jd_body}

EXTRACTION RULES:
- Extract ONLY facts present in the PORTAL JOB TITLE, COMPANY, or Job Description. Do NOT invent skills or tools.
- Never replace a specific PORTAL JOB TITLE (e.g., "PHP Developer", "TechOps Manager", "Data Engineer") with a generic title like "Full Stack Developer".

JSON SCHEMA:
1. "role" (String): Exact official job title. Prefer the explicit title from the JD or PORTAL JOB TITLE. Use "Not provided" only if both are absent or placeholder text.
2. "core_skills" (Array of Strings): ALL primary/defining technical skills, programming languages, frameworks, and platforms required to perform this job (e.g., "PHP", "Java", "Spring Boot", "React", "Python", "LangGraph", "C#", ".NET", "Salesforce", "Kubernetes").
   - IMPORTANT: Include primary backend/frontend languages even if widely used (Java, Python, PHP, C#, JavaScript, TypeScript, SQL if data-focused).
   - IMPORTANT FOR ALTERNATIVES ("OR" choices): When the JD allows alternatives such as "Java, C++, or C#", "React/Angular/Vue", or "Python or Go", group them as ONE string separated by " / " (e.g. "Java / C++ / C#", "React / Angular / Vue") instead of listing each alternative as a separate mandatory skill!
3. "secondary_skills" (Array of Strings): Supporting, nice-to-have, or general tooling skills (e.g., "Git", "Docker", "CI/CD", "Agile", "Scrum", "Linux", "Jira").
4. "experience" (String): Exact required experience phrase/range (e.g., "0 - 5 years", "2+ years", "3-5 years"). "Not provided" if absent.
5. "education" (String): Degree requirements, or "Not provided".
6. "salary" (String): Exact salary range/currency (if foreign currency, add approximate INR LPA in brackets), or "Not provided".
7. "location" (String): Job location(s), or "Not provided".
8. "employment_type" (String): "Full-time", "Contract", "Intern", "Full-time (Implied)", or "Not provided".
9. "responsibilities" (Array of Strings): 5-8 key responsibilities describing what the person actually builds or does day-to-day. Empty array [] if absent.
10. "domain" (String): Choose the MOST ACCURATE primary discipline from:
    "Full-Stack Development", "Frontend Development", "Backend Development", "AI / LLM Engineering", "General Software Engineering", "Web Development", "Java Backend Engineering", "Mobile Development (iOS)", "Mobile Development (Android)", "Data Engineering", "DevOps / Infrastructure", "Cloud Engineering", "QA / Testing", "Security Engineering", "Game Development", "Embedded Systems", "Enterprise ERP/CRM", "IT Service Management", "Robotic Process Automation", "Systems Programming".
    If it is support/operations/consulting/non-engineering, classify honestly rather than forcing "General Software Engineering".
11. "extra" (Array of Strings): Operational notes only if stated (e.g. "Remote", "On-call rotation", "Night shift"), else [].

OUTPUT FORMAT:
Output ONLY a valid JSON object matching these keys (no markdown code blocks, no extra commentary):
{{
  "role": "",
  "core_skills": [],
  "secondary_skills": [],
  "experience": "",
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
) -> str:
    jd_str = json.dumps(structured_jd, indent=2, ensure_ascii=False)
    portal_ctx = ""
    if job_role or company:
        portal_ctx = f"PORTAL TITLE: {job_role or 'N/A'} | COMPANY: {company or 'N/A'}\n"

    # Keep evidence optional & bounded if caller explicitly passes it, avoiding duplicate bloat
    evidence_block = ""
    if evidence_summary and len(profile_text) + len(evidence_summary) < 22000:
        evidence_block = f"\nCANDIDATE EVIDENCE:\n{evidence_summary}\n"

    return f"""You are a STRICT, accurate technical recruiter evaluating whether the candidate genuinely qualifies for this job opening.
Approve ONLY roles where the candidate's actual production stack, domain, and seniority align. Reject genuine stack, domain, or seniority mismatches — do NOT assume the candidate can "pick up" or "adapt quickly" to an unowned primary language or platform.

CANDIDATE PROFILE SUMMARY:
{profile_text}
{evidence_block}
{portal_ctx}STRUCTURED JOB DESCRIPTION:
{jd_str}

CANDIDATE'S TWO PROVEN TRACKS (2+ years full-time at Infosys + 6 months intern + production AI/full-stack projects):
1. AI / Agentic AI Full-Stack Engineering:
   - Python, FastAPI, LLMs, Generative AI, Machine Learning / NLP integration, LangChain, LangGraph, Multi-Agent Systems, ReAct Agents, RAG (Hybrid, Vector Search with Qdrant, FAISS, pgvector), Text-to-SQL, OCR/VLM, Voice AI, Prompt/Context Engineering, AI Evals (LangSmith, AI-as-a-Judge), MCP, Google ADK, Claude Agent SDK, paired with React & Node.js.
2. Full-Stack / Java Backend / Frontend / General SDE:
   - Frontend: React 18/19, Next.js, TypeScript, JavaScript, Redux Toolkit, TanStack Query, Zustand, Webpack Module Federation (Micro-Frontends), Tailwind CSS, SSE, WebSockets.
   - Backend: Java (17/21), Spring Boot, Spring Security, Spring Data JPA, Hibernate, gRPC, Node.js, Express.js, NestJS, RESTful APIs, Microservices.
   - Databases & Infra: PostgreSQL, MySQL, MSSQL, MongoDB, Redis (Streams, Pub/Sub), Docker, AWS (S3, Bedrock), GCP, Jenkins CI/CD, Git, System Design, DSA (LeetCode Knight 2,012).

STRICT EVALUATION RULES:

1. PRIMARY STACK & LANGUAGE FIT (CRITICAL):
   - REJECT ("eligible": "NO") if the job's defining primary language, framework, or platform is outside the candidate's tracks, including:
     * PHP, Laravel, WordPress, Drupal, Symfony, CodeIgniter
     * C#, .NET, ASP.NET, Entity Framework, Blazor, SharePoint / SPFx
     * Ruby, Ruby on Rails
     * Native Mobile (Swift, Objective-C, iOS, Kotlin, Android SDK, Jetpack Compose, Flutter, React Native)
     * Systems / Embedded / Graphics (C, C++, CUDA, OpenGL, AUTOSAR, CAD, MATLAB/Simulink)
     * Enterprise Platforms / Low-Code / BI (Salesforce / Apex, ServiceNow, SAP / ABAP, Shopify / Liquid, RPA / UiPath, Power Platform, Copilot Studio, Power BI, Tableau, Denodo, FileMaker)
     * Pure Go / Scala / Elixir backend roles where that unowned language is mandatory with no Java/Python/Node alternative
   - CRITICAL ANTI-FALSE-POSITIVE RULE: Matching generic web/DB tools (HTML, CSS, JavaScript, MySQL, SQL, Git, REST APIs, Docker) does NOT qualify the candidate for a PHP, .NET, Ruby, Shopify, Salesforce, or ServiceNow role. If the primary backend/platform skill is missing, mark "eligible": "NO".
   - OR-ALTERNATIVES RULE: If a requirement lists choices (e.g. "Java / C++ / C#", "Python or Go", "React / Angular / Vue"), the candidate SATISFIES that item as long as they are strong in at least one listed option (e.g. Java, Python, React) and the job does not otherwise require an excluded stack.

2. DOMAIN & ROLE FUNCTION FIT:
   - Compatible Domains: "Full-Stack Development", "Frontend Development", "Backend Development", "AI / LLM Engineering", "General Software Engineering", "Web Development", "Java Backend Engineering".
   - REJECT ("eligible": "NO") if the actual day-to-day job is:
     * Data Engineering (ETL/ELT pipelines, PySpark, Spark, Databricks, Hadoop, Airflow, dbt, Data Warehousing)
     * Dedicated DevOps / Infrastructure / SRE / Platform Cluster Admin (Terraform, Kubernetes admin, Helm, Ansible as core function)
     * QA / Software Testing / SDET as sole function
     * Technical Support / Partner Solutions Specialist / Escalation Support / Consulting / Auditing / Procurement / Non-coding SME
     * Embedded, Mobile, Game Dev, Systems Programming, ERP/CRM, ITSM, RPA
   - Also REJECT if the extracted JD has empty core_skills AND empty/vague responsibilities with no verifiable engineering stack.

3. SENIORITY & EXPERIENCE FIT:
   - Candidate has 2+ years of full-time professional experience (Aug 2024 - Present at Infosys) plus 6 months full-time-style internship (~2.8 years total).
   - COMPATIBLE (mark seniority_compatible: true — DO NOT reject for experience alone):
     * 0-2, 0-5, 1-3, 1-6, 2-4, 2-5, 2-6, 3-5 years, Associate, SDE-1, SDE-2, Mid-level, and 4+ years IC Software/AI Engineer roles when the core technical stack strongly matches. (1-year experience buffer applies for 3-5 year / 4+ year IC roles with strong stack alignment.)
   - INCOMPATIBLE (mark seniority_compatible: false and eligible: "NO"):
     * Explicit minimum 5+ years (e.g. "5+ years", "5-8 years", "Minimum 5 years"), 4-8 years, or leadership/senior-only titles: Staff, Principal, Director, VP, Head, Manager, Assistant Manager, Architect, Tech Lead, Technical Lead, SDE-3, Intern.

OUTPUT FORMAT:
Output ONLY a valid JSON object (no markdown code blocks):
{{
  "role_domain": "The actual domain/discipline of this job",
  "role_domain_match": true or false,
  "core_skills_required": ["the core skills this job requires"],
  "candidate_has_core_skills": ["which core skills the candidate has"],
  "candidate_missing_core_skills": ["which core skills the candidate lacks"],
  "core_skill_match_ratio": 0.0 to 1.0,
  "seniority_level": "junior/mid/senior/staff/principal/lead/manager",
  "seniority_compatible": true or false,
  "reasoning": "2-3 concise sentences explaining the actual role, stack/domain/seniority match or mismatch, and verdict.",
  "eligible": "YES or NO"
}}
"""


def get_resume_selection_prompt(
    structured_jd: dict,
    all_resumes_text: str,
    job_role: str = "",
) -> str:
    jd_str = json.dumps(structured_jd, indent=2, ensure_ascii=False)
    role_ctx = f"PORTAL JOB TITLE: {job_role}\n" if job_role else ""

    return f"""You are an expert technical recruiter matching an evaluated job description to the candidate's best-fit resume, or rejecting if neither resume genuinely fits.

{role_ctx}STRUCTURED JOB DESCRIPTION:
{jd_str}

AVAILABLE RESUMES:
{all_resumes_text}

RESUME MATCHING RULES:
1. "AI" (AI Full-Stack Resume):
   - Use for: AI Engineer, Agentic AI Engineer, Generative AI Engineer, LLM Engineer, RAG Engineer, AI Full-Stack Developer, or Software Engineer roles where LLM / RAG / Agentic AI / Python ML integration is a primary focus.
2. "FullStack" (Full-Stack Software Engineering Resume):
   - Use for: Full-Stack Engineer (React/TypeScript/Node.js or Java/Spring Boot), Frontend Engineer (React/TypeScript/Next.js), Backend Engineer (Java/Spring Boot or Node.js/Express), Java Developer, MERN Developer, or General SDE roles using the candidate's stack.
3. "NONE":
   - Use if the role's primary language/platform is outside both resumes (e.g. PHP, Laravel, WordPress, C#/.NET, Ruby, Go-only, C++, Swift/iOS, Kotlin/Android, Salesforce, ServiceNow, Shopify, pure Data Engineering, pure DevOps, Support, Management, or empty/unparseable JD).

OUTPUT FORMAT:
Output ONLY a valid JSON object (no markdown code blocks):
{{
  "reasoning": "Explain why AI, FullStack, or NONE was selected.",
  "fit_resume": "AI" or "FullStack" or "NONE"
}}
"""
