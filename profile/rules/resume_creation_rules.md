# Resume Creation Rules (LuaLaTeX)

This file defines **formatting, layout, ATS-compatibility, and prose rules only**. Personal facts, dates, metrics, URLs, employers, and numeric bounds are loaded dynamically from `profile/core/*.json`, `profile/rules/tracks.json`, and `profile/rules/resume_layout_rules.json` (never hardcoded here).

Output: **strictly 1 page** (`letterpaper`, `10pt` base template, progressively tightened only if needed for 1-page fit, compiled with LuaLaTeX).

## Standard Master Template (Mandatory Reference)
- **Canonical reference:** `profile/templates/resume/master_template.tex` (registered at `manifest.json -> files.templates.master_template` and `resume_layout_rules.json -> master_template`).
- **Dynamic resume tracks:** The number of resume tracks, their IDs, display names, priorities, and per-track `.tex` paths are loaded dynamically from `profile/rules/tracks.json`. Never hardcode the track count or names in code.
- **Universal formatting parity:** Every newly created or updated resume — and every track `.tex` template added to `tracks.json` — MUST use the exact preamble, fonts (`TeX Gyre Termes`, `Ligatures={NoCommon,TeXOff}`), layout variables (`\PageMarginX`..`\ProjSummaryGap`), `\geometry`, list environments (`itemize`, `skillslist`), section/subsection formatting, 3-line header structure, and locked `EDUCATION` format from `master_template.tex`.

## Ideal JD-Tailored ATS Resume Standards
- **Single-column linear flow:** No tables, multi-column text boxes, skill bars, or icons; plain standard section headings for clean ATS extraction.
- **Target 1-page fullness:** Fill ~90–96% of the single US Letter page (~5,000–6,000 plain characters, ~650–800 words, ~22–28 total bullets across `WORK EXPERIENCE`, `PROJECTS`, and `ACHIEVEMENTS`, leaving ~0.15–0.45 in clean bottom margin). Never emit sparse, under-filled resumes when relevant verified evidence exists.
- **Line-wrap efficiency:** Write bullets either as crisp full 1-line statements (~95–122 plain chars) OR dense balanced 2-line statements (~160–210 plain chars). Avoid orphan-wrapped 1.1-line bullets (~128–145 chars) that waste a line for 1–3 words.
- **Double-Placement Keyword Rule:** Mirror exact JD terminology wherever truthfully supported — place priority verified skills BOTH in `SKILLS` AND contextualized inside `WORK EXPERIENCE` or `PROJECTS` bullets (ATS parsers and hiring managers weight bullet-evidenced skills higher than skills-list-only items).
- **XYZ Impact Bullet Structure:** Lead with strong active engineering verbs (`Architected`, `Built`, `Engineered`, `Optimized`, `Scaled`, `Automated`, `Delivered`), name exact verified tech, and preserve concrete quantified outcomes (`%`, latency, throughput, scale, downloads, adoption). Avoid generic duty lists and repetitive sentence starters.
- **Tailored Role & Project Summaries (no generic fluff):** Use the top `Headline`, each role's `Summary:` line, and each project's `Summary:` line to communicate clear role positioning aligned to the target JD's domain and core stack without repeating the exact same phrase across sections.
- **Cross-Entity Accuracy (Zero Misattribution):** NEVER attribute a tool, cloud service, database, framework, or metric to the wrong employer system or project. Keep every technology and number strictly attached to the exact system or project where it is verified in `profile/core/`.

## Global Rules
- Active, ATS-friendly, grammatically clean prose; zero obvious keyword stuffing, redundancy, or dangling pronouns (`its`/`this`/`that`).
- **JD-Match-First Priority:** Maximize truthful ATS/JD alignment across headline, `SKILLS`, `WORK EXPERIENCE`, `PROJECTS`, and `ACHIEVEMENTS` while preserving bold system lead-ins, diverse system coverage, and real quantified metrics from verified profile evidence.
- **Grounding Conflict Resolution:** NEVER mention any tool, framework, platform, employer, credential, or metric absent from the verified profile core files (even if mentioned in JD prose/responsibilities). Replace unowned JD terms with the closest verified profile capability or leave genuine gaps unfabricated.
- **Auto-Accept Stop Condition:** Any valid, grounded 1-page resume scoring at or above `resume_creation.auto_accept_match_score` (`workflow_policies.json`) is immediately accepted and finalized.
- Preserve factual accuracy: keep real employers, real employment dates, real degree/university/CGPA, verified awards/certifications/metrics, and verified URLs verbatim from `profile/core/`.
- Bullets and summaries: `WORK EXPERIENCE` and `PROJECTS` bullets concise and impact-driven (Action -> Tech -> Metric/Impact, selective `\textbf{...}`, end `.`, 1 or 2 full clean lines); `ACHIEVEMENTS` bullets within `bounds.achievement_max_chars` (145 chars) and end `.`.
- `Summary:` lines (work experience and each project): `\noindent{\small Summary: <concise summary>}\par\vspace{...}`, mandatory `Summary: ` prefix, within `bounds.summary_max_chars` (185 chars), end `.`.
- URLs: keep contact info and base `\href` URLs identical to `profile/core/identity.json`, `profile/core/projects.json`, and `profile/core/achievements.json`; never invent URLs. Preserve `\href` links in `ACHIEVEMENTS` and inline package links.

## Locked Structure & Layout Variables
- **Preamble:** Keep packages (`fontspec`/`TeX Gyre Termes`/`Ligatures={NoCommon,TeXOff}`, `titlesec`, `xcolor`, `enumitem`, `lua-ul`, `hyperref`, `babel`, `geometry`), `\pagestyle{empty}`, `\raggedright`, `\raggedbottom`, `\urlstyle{same}`. Default spacing variables come from `resume_layout_rules.json -> default_lengths` (progressive tightening from `layout_tightening_levels` allowed only as fallback to preserve 1-page fit; relax back up whenever content reduction frees space).
- **Header (`{\centering ... \par}`):** 3 lines (`\vspace{\HeaderLineGap}` gaps, `\vspace{\HeaderBottomGap}` bottom):
  1. `{\huge\bfseries <display_name>}`
  2. `{\fontsize{11}{13}\selectfont <Headline>}`
  3. `{\small <phone_hyphenated> | <email> | <LinkedIn> | <GitHub> | <Portfolio>}` (explicit `|` separators for clean ATS parsing).
- **Sections:** Include all 5 core sections (`SKILLS`, `WORK EXPERIENCE`, `EDUCATION`, `ACHIEVEMENTS`, `PROJECTS`). Preferred order is `resume_layout_rules.json -> recommended_section_order` (`SKILLS -> WORK EXPERIENCE -> PROJECTS -> ACHIEVEMENTS -> EDUCATION`).
- **`EDUCATION` (locked):** Rendered strictly from `profile/core/education.json`.

## Editable Sections (LLM May Rewrite & Restructure)
- **Role Headline & `pdftitle`:** `<Role> | <Specialization> | <City, Country>` within `bounds.headline_max_chars` (80 chars), without inflating seniority to Senior/Staff unless explicitly allowed by track rules. Sync `pdftitle={<display_name> - <Role> - <Specialization> Resume}` within `bounds.pdftitle_max_chars` (90 chars), ASCII `-` instead of `|`, escape `&` as `\&`.
- **`SKILLS`:** `skillslist`, `bounds.skill_rows_min`–`bounds.skill_rows_max` rows (4–6; 5 preferred), ~`skill_words_min`–`skill_words_max` words (90–145), no trailing `.`, `\item \textbf{Category:} Skill 1, Skill 2`. Place exact JD-matching verified skills FIRST and organize categories for the target role.
- **`WORK EXPERIENCE`:** Update `<Role>` specialization label, `\ExpSummaryGap` `Summary:`, and `primary_role_bullets_min`–`primary_role_bullets_max` (8–12) crisp, diverse, system-grouped, metric-anchored bullets for primary full-time role. Include secondary/internship role per `internship_inclusion_policy` whenever JD requires `>= min_jd_years` or matches its keywords. Keep company names, base titles, and dates factually fixed.
- **`ACHIEVEMENTS`:** `achievements_min`–`achievements_max` (4–6) bullets; rewrite emphasis and order for JD fit while preserving verified metrics, certifications, and `\href` links.
- **`PROJECTS`:** `projects_min`–`projects_max` (2–4; typically 2 richly detailed projects with 4–5 bullets each, OR 3 focused projects with 3–4 bullets each) distinct projects from `profile/core/projects.json`. Format: `\subsection{\href{<URL>}{\underLine{<Name>}} \normalfont\small (<YYYY>) - <stack>}` (stack within `bounds.tech_stack_max_chars`, 105 chars) + `\ProjSummaryGap` `Summary:` + `project_bullets_min`–`project_bullets_max` (2–6) bullets.

## LaTeX & Character Safety
- **Forbidden visible chars:** `< > [ ] { } " ^ _ * ? ! = ~ $ # |`, backtick, `\`, emojis, non-ASCII, curly quotes, `– —`, Markdown. Exceptions: `|` ONLY in Role Headline; `@` ONLY in email.
- **Forbidden macros:** `\textless \textgreater \textbar \textquotedbl \textbackslash \textasciitilde \textasciicircum \textunderscore` (write `under 5 min`, `sub-850ms`, `over 95%`, `or`, ASCII `-`).
- **Allowed symbols:** `, . : ; ' - ( ) + % / &` (escape `\%`, `\&` in LaTeX; no raw `#`/`%` in URLs; JSON slot mode uses plain `&`/`%` and `**bold**`).
- Balance `{}` and `\begin`/`\end`; never use `\begin{center}`, `\linespread`, or `\hspace*{...}` in editable output.

## Output Format
- Raw valid LaTeX only (no fences/commentary), unless called in JSON slot or patch mode.
