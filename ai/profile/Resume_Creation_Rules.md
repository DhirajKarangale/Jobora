# Resume Creation Rules (LuaLaTeX)
Tracks: `AI`, `Java`, `MERN`. Output: **strictly 1 page** (`letterpaper`, `10pt`, LuaLaTeX), target >=97% JD match using **verified candidate data only**.

## Global Rules
- Active, ATS-friendly, grammatically clean prose; zero keyword stuffing, redundancy, or dangling pronouns (`its`/`this`/`that`).
- Maximize honest JD fit: surface ONLY verified skills, keywords, workflows, metrics, and projects from `Dhiraj_Karangale_Profile.md` and base templates across Role, Skills, Infosys Experience, Achievements, and Projects. NEVER fabricate or invent unverified skills, tools, experience, qualifications, or achievements. If >=97% cannot be reached honestly, maximize verified overlap and report remaining gaps transparently.
- Line limits: `WORK EXPERIENCE` & `PROJECTS` bullets 1 visual line (`95-120` visible chars, max `121`, unique opening verb, Action -> Tech -> Metric/Impact, selective `\textbf{...}`, end `.`); `ACHIEVEMENTS` bullets 1 line (`<=121` chars, end `.`).
- `Summary:` lines (work exp & each project): `\noindent{\small Summary: <1-line>}\par\vspace{...}`, mandatory `Summary: ` prefix, `<=145` chars, ends `.`.
- URLs: keep contact info and base `\href` URLs unchanged; never invent URLs. Use verified URLs from `Dhiraj_Karangale_Profile.md` when adding/swapping projects; preserve `\href` links in `ACHIEVEMENTS` and inline links (`satyamark-react`, `pdf-ppt-export-react`).

## Locked Structure & Length Variables (Do Not Modify)
- **Preamble:** Keep packages (`fontspec`/`TeX Gyre Termes`/`Ligatures={NoCommon,TeXOff}`, `titlesec`, `xcolor`, `enumitem`, `lua-ul`, `hyperref`, `babel`, `geometry`), `\pagestyle{empty}`, `\raggedright`, `\raggedbottom`, `\urlstyle{same}`. Reuse `\newlength` vars (never hardcode gaps): `\PageMarginX=0.35in`, `\PageMarginY=0.2in`, `\HeaderLineGap=4pt`, `\HeaderBottomGap=4.5pt`, `\ContactSep=6pt`, `\ListItemSep=1.6pt`, `\ListTopSep=1.4pt`, `\SecBeforeSpace=5.5pt`, `\SecAfterSpace=2.5pt`, `\SubBeforeSpace=3.5pt`, `\SubAfterSpace=1.2pt`, `\CompanyGap=2pt`, `\ExpSummaryGap=2.2pt`, `\ProjSummaryGap=1.6pt`.
- **Header (`{\centering ... \par}`):** 3 lines (`\vspace{\HeaderLineGap}` gaps, `\vspace{\HeaderBottomGap}` bottom): `{\huge\bfseries Dhiraj Karangale}` / `{\fontsize{11}{13}\selectfont <Headline>}` / `{\small 7620320595 \hspace{\ContactSep}% email, LinkedIn, GitHub, Portfolio}`.
- **Sections (exact order):** `SKILLS` -> `WORK EXPERIENCE` -> `EDUCATION` -> `ACHIEVEMENTS` -> `PROJECTS`.
- **`EDUCATION` (locked):** `\subsection{{\normalfont\small\textbf{Bachelor of Engineering in Computer Engineering}, Sinhgad College of Engineering, Pune (SPPU), CGPA: 8.18/10\hfill 2021 - 2024}}`.

## Editable Sections (LLM May Update)
- **Role Headline & `pdftitle`:** Update headline to `<Role> | <Specialization> | Pune, India` (`<=70` chars). Sync `pdftitle={Dhiraj Karangale - <Role> - <Specialization> Resume}` (`<=80` chars, ASCII `-` instead of `|`, escape `&` as `\&`).
- **`SKILLS`:** `skillslist`, `4-5` balanced rows (`115-300` chars/row, `<=375` if 4 rows, no trailing `.`), `\item \textbf{Category:} Skill 1, Skill 2`. Update **both category labels and skills**; use `\mbox{...}` sparingly for multi-word/hyphenated terms.
- **`WORK EXPERIENCE` (Infosys Role & Description):** Update `<Role>` in `\subsection{Specialist Programmer (<Role>)\hfill{\normalfont\small Aug 2024 - Present}}`, `\ExpSummaryGap` `Summary:`, and `<=12` bullets (trim only for 1-page fit). Keep `\noindent\textbf{Infosys}\hfill{\small Pune, Maharashtra, India}\par\vspace{\CompanyGap}`, `Infosys`, `Specialist Programmer`, and dates fixed.
- **`ACHIEVEMENTS`:** `5` bullets; update wording, emphasis, and order for JD fit while preserving verified metrics and `\href` links.
- **`PROJECTS`:** `2-3` distinct projects from `Dhiraj_Karangale_Profile.md` (base uses `2` with `4-5` bullets; keep 1-page fit). LLM may **modify existing, swap/reorder, add, or remove projects**. Format/project: `\subsection{\href{<URL>}{\underLine{<Name>}} \normalfont\small (<YYYY>) - <stack>}` (stack `<=90` chars, visible header `<=105` chars) + `\ProjSummaryGap` `Summary:` + `3-5` bullets.

## LaTeX & Character Safety
- **Forbidden visible chars:** `< > [ ] { } " ^ _ * ? ! = ~ $ # |`, backtick, `\`, emojis, non-ASCII, curly quotes, `– —`, Markdown. Exceptions: `|` ONLY in Role Headline; `@` ONLY in email.
- **Forbidden macros:** `\textless \textgreater \textbar \textquotedbl \textbackslash \textasciitilde \textasciicircum \textunderscore` (write `under 5 min`, `sub-850ms`, `over 95%`, `or`, ASCII `-`).
- **Allowed symbols:** `, . : ; ' - ( ) + % / &` (escape `\%`, `\&` in LaTeX; no raw `#`/`%` in URLs; JSON slot mode uses plain `&`/`%` and `**bold**`).
- Balance `{}` and `\begin`/`\end`; never use `\begin{center}`, `\linespread`, or `\hspace*{...}`.

## Output Format
- Raw valid LaTeX only (no fences/commentary), unless called in JSON slot or patch mode.
