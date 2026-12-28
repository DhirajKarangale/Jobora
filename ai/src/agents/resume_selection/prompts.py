import json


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
