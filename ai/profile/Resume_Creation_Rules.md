# Resume Creation Rules (LuaLaTeX)
Tracks: `AI`, `Java`, `MERN`. Output: **strictly 1 page** (`letterpaper`, `10pt` base template, progressively tightened only if needed for 1-page fit, LuaLaTeX), targeting the highest achievable ATS/recruiter JD match (>=97% wherever qualified).

## Global Rules
- Active, ATS-friendly, grammatically clean prose; zero obvious keyword stuffing, redundancy, or dangling pronouns (`its`/`this`/`that`).
- **JD-Match-First Priority:** Generate the highest possible truthful ATS/JD match to maximize selection chances. Prioritize job-description alignment across headline, `SKILLS`, `WORK EXPERIENCE`, `PROJECTS`, and `ACHIEVEMENTS` while preserving bold system lead-ins and real quantified metrics.
- **Grounding Conflict Resolution:** NEVER mention ANY tool/framework/platform/metric absent from `Dhiraj_Karangale_Profile.md` (even if mentioned in JD prose/responsibilities). Replace unowned JD terms with the closest verified profile capability (e.g., `Redis Streams (consumer groups, DLQ)` for queue roles; `RBAC, prompt-injection defense, SQLCipher, Docker` for security/platform roles).
- **95% Auto-Accept Stop Condition:** Any valid, grounded 1-page resume scoring `>= 95.0%` JD match is immediately accepted and finalized (stopping further optimization/retries).
- Preserve factual accuracy: keep real employers (`Infosys`, `Saral Group`), real employment dates (`Aug 2024 - Present`, `Jan 2024 - Jun 2024`), real degree (`B.E. Computer Engineering, Sinhgad College of Engineering, Pune (SPPU), CGPA: 8.18/10, 2021 - 2024`), verified awards/certifications/metrics, and valid URLs. Never invent fake credentials, degrees, employers, or employment history.
- Bullets & summaries: `WORK EXPERIENCE` & `PROJECTS` bullets concise and impact-driven (Action -> Tech -> Metric/Impact, selective `\textbf{...}`, end `.`, typically 1-2 clean lines); `ACHIEVEMENTS` bullets `<=145` chars, end `.`.
- `Summary:` lines (work exp & each project): `\noindent{\small Summary: <concise summary>}\par\vspace{...}`, mandatory `Summary: ` prefix, `<=185` chars, ends `.`.
- URLs: keep contact info and base `\href` URLs unchanged; never invent URLs. Use verified URLs from `Dhiraj_Karangale_Profile.md` when adding/swapping projects; preserve `\href` links in `ACHIEVEMENTS` and inline links (`satyamark-react`, `pdf-ppt-export-react`).

## Locked Structure & Layout Variables
- **Preamble:** Keep packages (`fontspec`/`TeX Gyre Termes`/`Ligatures={NoCommon,TeXOff}`, `titlesec`, `xcolor`, `enumitem`, `lua-ul`, `hyperref`, `babel`, `geometry`), `\pagestyle{empty}`, `\raggedright`, `\raggedbottom`, `\urlstyle{same}`. Default `\newlength` vars: `\PageMarginX=0.35in`, `\PageMarginY=0.2in`, `\HeaderLineGap=4pt`, `\HeaderBottomGap=4.5pt`, `\ContactSep=6pt`, `\ListItemSep=1.6pt`, `\ListTopSep=1.4pt`, `\SecBeforeSpace=5.5pt`, `\SecAfterSpace=2.5pt`, `\SubBeforeSpace=3.5pt`, `\SubAfterSpace=1.2pt`, `\CompanyGap=2pt`, `\ExpSummaryGap=2.2pt`, `\ProjSummaryGap=1.6pt` (progressive tightening allowed only as fallback to preserve 1-page fit).
- **Header (`{\centering ... \par}`):** 3 lines (`\vspace{\HeaderLineGap}` gaps, `\vspace{\HeaderBottomGap}` bottom): `{\huge\bfseries Dhiraj Karangale}` / `{\fontsize{11}{13}\selectfont <Headline>}` / `{\small +91-7620320595 | email | LinkedIn | GitHub | Portfolio}` (explicit `|` separators for clean Workday/Greenhouse parsing).
- **Sections:** Include all 5 core sections (`SKILLS`, `WORK EXPERIENCE`, `EDUCATION`, `ACHIEVEMENTS`, `PROJECTS`). Preferred recruiter-first order for experienced engineers is `SKILLS -> WORK EXPERIENCE -> PROJECTS -> ACHIEVEMENTS -> EDUCATION` (shipped systems and credentials above degree).
- **`EDUCATION` (locked):** `\subsection{{\normalfont\small\textbf{Bachelor of Engineering in Computer Engineering}, Sinhgad College of Engineering, Pune (SPPU), CGPA: 8.18/10\hfill 2021 - 2024}}`.

## Editable Sections (LLM May Rewrite & Restructure)
- **Role Headline & `pdftitle`:** Update headline to `<Role> | <Specialization> | Pune, India` (`<=80` chars, standard role title without inflating seniority to Senior/Staff). Sync `pdftitle={Dhiraj Karangale - <Role> - <Specialization> Resume}` (`<=90` chars, ASCII `-` instead of `|`, escape `&` as `\&`).
- **`SKILLS`:** `skillslist`, `3-6` full, JD-prioritized rows (**~55-95 words total**, no trailing `.`), `\item \textbf{Category:} Skill 1, Skill 2`. Place exact JD-matching verified skills FIRST to maximize truthful ATS coverage.
- **`WORK EXPERIENCE`:** Update `<Role>` in `\subsection{Specialist Programmer (<Role>)\hfill{\normalfont\small Aug 2024 - Present}}`, `\ExpSummaryGap` `Summary:`, and **`6-8` crisp, system-grouped, metric-anchored bullets** for Infosys. Include `Saral Group` (`Full-Stack Developer Intern`, `Jan 2024 - Jun 2024`, `Bangalore, India (Remote)`, `2` bullets) whenever JD requires `>= 2y` experience or full-stack/frontend/Node/OAuth/WebSockets so external ATS & recruiters see full ~2.7y timeline. Keep company names, base titles (`Specialist Programmer` / `Full-Stack Developer Intern`), and dates factually fixed.
- **`ACHIEVEMENTS`:** `3-6` bullets; rewrite emphasis and order for JD fit while preserving verified metrics, certifications, and `\href` links.
- **`PROJECTS`:** `2-4` distinct projects from `Dhiraj_Karangale_Profile.md`. LLM may **rewrite descriptions/bullets, highlight transferable architecture, swap/reorder, add, or remove projects**. Format/project: `\subsection{\href{<URL>}{\underLine{<Name>}} \normalfont\small (<YYYY>) - <stack>}` (stack `<=110` chars) + `\ProjSummaryGap` `Summary:` + `2-6` bullets.

## LaTeX & Character Safety
- **Forbidden visible chars:** `< > [ ] { } " ^ _ * ? ! = ~ $ # |`, backtick, `\`, emojis, non-ASCII, curly quotes, `– —`, Markdown. Exceptions: `|` ONLY in Role Headline; `@` ONLY in email.
- **Forbidden macros:** `\textless \textgreater \textbar \textquotedbl \textbackslash \textasciitilde \textasciicircum \textunderscore` (write `under 5 min`, `sub-850ms`, `over 95%`, `or`, ASCII `-`).
- **Allowed symbols:** `, . : ; ' - ( ) + % / &` (escape `\%`, `\&` in LaTeX; no raw `#`/`%` in URLs; JSON slot mode uses plain `&`/`%` and `**bold**`).
- Balance `{}` and `\begin`/`\end`; never use `\begin{center}`, `\linespread`, or `\hspace*{...}`.

## Output Format
- Raw valid LaTeX only (no fences/commentary), unless called in JSON slot or patch mode.
