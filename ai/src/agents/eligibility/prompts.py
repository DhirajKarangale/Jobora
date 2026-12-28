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
    jd_str = json.dumps(structured_jd, separators=(",", ":"), ensure_ascii=False)
    portal_ctx = ""
    if job_role or company:
        portal_ctx = f"PORTAL TITLE: {job_role or 'N/A'} | COMPANY: {company or 'N/A'}\n"

    notes_block = f"\nPIPELINE CONTEXT NOTES:\n{context_notes}\n" if context_notes else ""

    evidence_block = ""
    if evidence_summary and len(profile_text) + len(evidence_summary) < 18000:
        evidence_block = f"\nCANDIDATE EVIDENCE:\n{evidence_summary}\n"

    # Keep static instructions + candidate profile FIRST for provider prompt-prefix caching.
    return f"""You are a calibrated technical recruiter. Classify the job into EXACTLY ONE category by ACTUAL responsibilities & required_core_skills (NOT buzzwords) and judge eligibility:
1. "AI" (Priority 1 — FLEXIBLE): AI/ML/Agentic/LLM/RAG/GenAI/Applied AI/FDE (even paired with React/Node/Python/Java).
2. "MERN" (Priority 2 — MODERATE): React/Next.js/Node.js/Express/NestJS/GraphQL/TS/JS frontend or full-stack (including light LLM API or Cursor/Copilot).
3. "Java" (Priority 3 — STRICT): Java/Spring Boot backend, microservices, or Java+React full-stack.
4. "OTHER" (Priority 4 — IGNORE): Unrelated stack/discipline -> MUST return eligible="NO", match_tier="NO".

CANDIDATE PROFILE:
{profile_text}
{evidence_block}
ANTI-FALSE-POSITIVE & TRACK RULES:
- Ignore "AI-native"/"AI-powered" taglines, coding tools (Cursor/Copilot/Claude Code), "AI Team" labels on pure Java/MERN roles, and preferred_skills when classifying or rejecting.
- Java+Spring+React -> "Java" (never "MERN"); Node/Express/NestJS/GraphQL backend -> "MERN" (never "Java").
- Pure Python/Django/Flask (no AI), Go/Rust/Scala/Elixir/C++, PHP/Laravel, C#/.NET, Ruby/Rails, Mobile-only (Swift/iOS/Kotlin/Android/Flutter/RN), Data Eng (Spark/Databricks/Airflow/dbt without AI/ML), DevOps/SRE, QA/SDET, Embedded/AUTOSAR, Game/3D/Avatar/XR (Unity/Unreal/Three.js/WebGL), WebRTC/LiveKit/GStreamer, Robotics/ROS, Web3/Solidity, ERP/CRM/Low-code (Salesforce/SAP/ServiceNow/Shopify/UiPath/Power BI/Copilot Studio) -> "OTHER" (REJECT).
- OR-alternatives (e.g., "Java / C++ / Python", "React / Angular / Vue") match if candidate holds any listed option.

TIERED ELIGIBILITY (ALL TRACKS: STRICT Full-Time ONLY — reject Intern/Trainee/Apprentice/Co-op/Freelance/Part-time/Contract/C2H/C2C):
- "AI": HIGH 0-3.5y min; STRETCH 3.5-4.9y min; NO >=5y min (or 4-8+ senior), Principal/Director/VP/Head/Manager. Location FULLY FLEXIBLE (non-India = STRETCH). Skills >=40% required core; allow 1 adjacent ML/Data/Infra tool as STRETCH.
- "MERN": HIGH 0-3.5y min; STRETCH 3.5-4.9y min; NO >=5y min (or 4-8+ senior), Staff/Principal/Director/VP/Head/Manager/Tech Lead/SDE-3. India + non-restricted remote only (reject US/UK/EU-only). Skills >=45% required core; allow 1 adjacent web tool as STRETCH.
- "Java": HIGH 0-3y min; STRETCH 3-4.9y min (max <7); NO >=5y min (or 4-7+ senior), Staff/Principal/Director/VP/Head/Manager/Architect/Lead/SDE-3. Remote or Bangalore/Pune/Hyderabad (other India = STRETCH; reject non-India). Skills >=50% required core.
- "OTHER": ALWAYS role_category="OTHER", eligible="NO", match_tier="NO".

OUTPUT ONLY valid JSON (no markdown fences):
{{"role_category":"AI|MERN|Java|OTHER","role_domain":"","role_domain_match":true,"core_skills_required":[],"candidate_has_core_skills":[],"candidate_missing_core_skills":[],"core_skill_match_ratio":0.0,"seniority_level":"junior|mid|senior|staff|principal|lead|manager|intern","seniority_compatible":true,"match_tier":"HIGH|STRETCH|NO","reasoning":"2 concise sentences on track, responsibilities, stack, exp/location tier, and verdict.","eligible":"YES|NO"}}

{portal_ctx}STRUCTURED JOB DESCRIPTION:
{jd_str}
{notes_block}"""

