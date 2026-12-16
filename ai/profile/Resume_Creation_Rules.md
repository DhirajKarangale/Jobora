# Resume Creation Rules (LuaLaTeX)
Tracks: `AI`, `Java`, `MERN`. Output: **strictly 1 page** (`letterpaper`, `10pt`, LuaLaTeX).

## Content & Accuracy
- ATS-friendly, simple, active, grammatically correct, human-readable prose; no keyword stuffing/duplication or dangling pronouns (`its`/`this`/`that`).
- Bullets (12 work exp, 3-5/project): 1 visual line (`103-120` visible chars), distinct strong opening verbs, Action -> Tech -> Metric/Impact, selective bold on key tech/metrics, end with `.`.
- Prioritize maximum JD alignment (target >98% match). Directly add target JD skills, technologies, responsibilities, keywords, and project details across Role, Skills, Experience, and Projects even if absent from existing resumes or profiles; keep employers, dates, education/CGPA, certs, and `\href` URLs unchanged.

## Locked (Do Not Modify)
- Preamble/layout: packages, `Ligatures={NoCommon,TeXOff}`, margins `0.35in` L/R & `0.2in` T/B, `itemsep=1.0pt`, `topsep=0.9pt`, `\section`/`\subsection` spacing & rules, `\pagestyle{empty}`, `\raggedright`, `\raggedbottom`.
- Header: `{\centering ... \par}` with 3 separate lines (`4pt`, `4pt`, `3pt` gaps): Name / Headline / Contact (`7620320595`, email, LinkedIn, GitHub, Portfolio with `\hspace{6pt}%`).
- Section order & exact titles: `SKILLS` -> `WORK EXPERIENCE` -> `EDUCATION` -> `ACHIEVEMENTS` -> `PROJECTS`.
- `WORK EXPERIENCE` headers: `\subsection{<Title>\hfill{\normalfont\small <Mon YYYY> - <Mon YYYY|Present>}}` and `\noindent\textbf{<Company>}\hfill{\small <City>, <State>, <Country>}\par\vspace{2pt}`.
- `EDUCATION`: 1 `\normalfont\small` line (bold spelled-out degree, college, city, university, CGPA, `\hfill <Start> - <End>`).
- Existing `\href{...}` URLs (contact, education, achievements, inline package/repo links); use verified catalog URLs only when swapping projects.

## Editable Sections
- **Headline & `pdftitle`:** concise, ASCII `-`, max `58` chars; exact match `pdftitle={Dhiraj Karangale - <headline> Resume}`.
- **`SKILLS`:** `skillslist`, 4-5 balanced rows (~8-9 lines), `\item \textbf{Category:} Skill 1, Skill 2` (locked category labels, most relevant first, `125-300` chars or `<= 375` for 4 rows, no trailing `.`). `\mbox{...}` sparingly for hyphenated terms.
- **`WORK EXPERIENCE`:** `\noindent{\small Summary: <1-line>}\par\vspace{1.5pt}` (`Summary: ` mandatory, `<= 145` chars, end with `.`); 12 bullets (trim only if needed for 1-page fit).
- **`ACHIEVEMENTS`:** 5 single-line bullets (`<= 121` chars, end with `.`); keep existing `\href{...}{\textbf{\underLine{...}}}` links; may reorder for relevance.
- **`PROJECTS`:** 3 distinct catalog projects (most relevant first). Per project:
  - `\subsection{\href{<URL>}{\underLine{<Name>}} \normalfont\small (<YYYY>) - <stack>}` (4-digit year, ASCII `-`, stack `<= 86` chars, visible header `<= 105` chars).
  - `\noindent{\small Summary: <1-line>}\par\vspace{1pt}` (no bullet, `Summary: ` mandatory, `<= 145` chars, end with `.`).
  - 3-5 bullets; preserve inline `\href` package/repo links.

## Character & LaTeX Safety
- **Forbidden in visible text:** `< > [ ] { } " | ^ _ * ? ! = ~ $ #`, backtick, backslash, emojis, non-ASCII/Unicode, curly quotes, en/em dashes (`– —`), Markdown.
- **Forbidden macros:** `\textless \textgreater \textbar \textquotedbl \textbackslash \textasciitilde \textasciicircum \textunderscore` (use `under 5 min`, `sub-850ms`, `over 95%`, `or`, ASCII `-`).
- **Allowed visible symbols:** `, . : ; ' - ( ) + % / &` and `@` (email only). Escape `%` as `\%` and `&` as `\&` in LaTeX (avoid raw `#`/`%` in `\href` URLs). In JSON slot mode emit plain `&`/`%` and `**bold**` only (renderer escapes & converts).
- Balance `{}` and `\begin`/`\end`. Never use `\begin{center}`, `\linespread`, or stray `\hspace*{...}`.

## Output Format
- Raw valid LaTeX only (no fences/commentary), unless called in JSON slot or patch mode.
