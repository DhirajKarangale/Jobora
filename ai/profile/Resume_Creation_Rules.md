# Resume Edit Rules (LaTeX / LuaLaTeX)

Rules for editing existing base resumes (`AI`, `Java`, `MERN`). **Output strictly 1 page** (`letterpaper`, `10pt`, LuaLaTeX).

## Do Not Modify
- Preamble, packages, `Ligatures={NoCommon,TeXOff}`, margins (`0.35in` L/R, `0.2in` T/B), list spacing (`itemsep=1.0pt`, `topsep=0.9pt`), `\section`/`\subsection` spacing & rules, `\pagestyle{empty}`, `\raggedright`, `\raggedbottom`.
- Header layout: 3 centered lines via `{\centering ... \par}` (`4pt`, `4pt`, `3pt` gaps) — Name alone, Role headline alone, Contact (`7620320595`, email, LinkedIn, GitHub, Portfolio with `\hspace{6pt}%`). Never merge Name and Role.
- Section order & exact names: `SKILLS` -> `WORK EXPERIENCE` -> `EDUCATION` -> `ACHIEVEMENTS` -> `PROJECTS`. (`EDUCATION` must stay immediately after `WORK EXPERIENCE`.)
- `WORK EXPERIENCE` header lines:
  - `\subsection{<Job Title>\hfill{\normalfont\small <Mon YYYY> - <Mon YYYY or Present>}}`
  - `\noindent\textbf{<Company>}\hfill{\small <City>, <State>, <Country>}\par\vspace{2pt}`
- `EDUCATION`: single `\normalfont\small` line with bold spelled-out degree first, college, city, university, CGPA, `\hfill <Start> - <End>`.
- Existing `\href{...}` URLs (never invent, drop, or alter URLs).

## Editable Fields & Rules
- **`pdftitle` & role headline:** must match each other, ASCII `-`, max `58` chars, concise.
- **`SKILLS`:** `skillslist`, 4-5 rows (~8-9 rendered lines total), `\item \textbf{Category:} Skill 1, Skill 2, ...` ordered most relevant first. Escape `&` as `\&`. Keep rows balanced (`125-300` chars; up to `~375` if 4 rows). No trailing `.`. `\mbox{...}` allowed sparingly for hyphenated terms.
- **`WORK EXPERIENCE`:**
  - Keep `\noindent{\small Summary: <1-line summary>}\par\vspace{1.5pt}` (`Summary: ` prefix mandatory, `<= 145` visible chars, 1 line, end with `.`).
  - Bullets: **1 visual line each** (`103-120` visible chars), distinct strong opening verbs, Action -> Tech -> Metric/Impact, standalone meaning (no dangling `its`/`this`/`that`), bold key tech/metrics selectively, end with `.`. Keep 12 bullets unless trimming is needed for 1-page fit.
- **`ACHIEVEMENTS`:** 5 single-line bullets (`<= 121` visible chars), keep existing `\href{...}{\textbf{\underLine{...}}}` links, end with `.`. May reorder to prioritize role relevance.
- **`PROJECTS`:** 3 distinct projects (most relevant first). Per project:
  - Header: `\subsection{\href{<URL>}{\underLine{<Name>}} \normalfont\small (<YYYY>) - <tech stack>}` (1 line, 4-digit year, ASCII `-`, stack `<= 86` chars, visible header `<= 105` chars).
  - Summary: `\noindent{\small <1-line description>}\par\vspace{1pt}` (no bullet, no `Summary:`, `<= 145` visible chars, 1 line, end with `.`).
  - Bullets: 3-5 **single-line bullets** (`103-120` visible chars), distinct opening verbs per project, bold tech/metrics selectively, keep inline `\href` package/repo links, end with `.`.

## Characters & LaTeX Safety
- **Forbidden in visible text:** `< > [ ] { } " \` | ^ _ * ? ! = ~ $ #`, emojis, non-ASCII/Unicode, curly quotes, en/em dashes (`– —`), Markdown (`**bold**`, `*italic*`, `` `code` ``, `# heading`).
- **Forbidden macros:** `\textless`, `\textgreater`, `\textbar`, `\textquotedbl`, `\textbackslash`, `\textasciitilde`, `\textasciicircum`, `\textunderscore` (use `under 5 min`, `sub-850ms`, `or`, ASCII `-`).
- **Allowed visible symbols:** `, . : ; ' - ( ) + \% / \&` and `@` (email only). Escape `%` as `\%`, `&` as `\&`. Avoid raw `#`/`%` inside `\href{...}` (escape if needed).
- Braces `{}` and `\begin`/`\end` must balance. Do not use `\begin{center}`, `\linespread`, or stray `\hspace*{...}`.

## Output
- Avoid duplicating keywords unnecessarily.
- Output raw valid LaTeX only (no code fences/commentary), unless called in structured slot-filling mode.
- **Verify before returning:** 1-page fit, all bullets/summaries/project headers 1 line, zero forbidden chars/macros/non-ASCII/Markdown, balanced braces & envs, exact section order, `pdftitle` matches headline, `Summary: ` prefix intact, all `\href` links intact, periods on all bullets and summaries and none on `SKILLS` rows.
