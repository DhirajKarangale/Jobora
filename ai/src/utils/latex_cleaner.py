import re
from typing import List, Tuple

_KEEP_ARG1_MACROS = {
    "textbf", "emph", "underline", "underLine", "texttt", "mbox", "text", "textrm", "textsf",
}
_KEEP_ARG2_MACROS = {"href"}
_DROP_ARG1_MACROS = {
    "fontsize", "selectfont", "color", "hspace", "vspace", "setlength", "setlist",
}
_SYMBOL_MACROS = {
    "textless": "<",
    "textgreater": ">",
    "textbullet": "-",
    "par": "\n",
    "enskip": " ",
    "quad": " ",
    "qquad": " ",
    "hfill": " ",
    "noindent": " ",
    "normalfont": " ",
    "footnotesize": " ",
    "small": " ",
    "large": " ",
    "huge": " ",
    "Huge": " ",
    "scshape": " ",
    "bfseries": " ",
    "raggedright": " ",
    "titlerule": " ",
}


def _read_braced_group(text: str, start: int) -> Tuple[str, int]:
    """Given text[start] == '{', return (inner_content, index_after_matching_close_brace)."""
    depth = 0
    i = start
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1 : i], i + 1
        i += 1
    return text[start + 1 :], n


def _unwrap_latex_macros(text: str) -> str:
    """Iteratively unwrap common formatting/link LaTeX macros while preserving inner text."""
    out: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\\":
            if i + 1 < n and text[i + 1] in "&%$#_{}":
                out.append(" " if text[i + 1] == "$" else text[i + 1])
                i += 2
                continue
            if i + 1 < n and text[i + 1] == "\\":
                out.append("\n")
                i += 2
                continue
            m = re.match(r"\\([a-zA-Z]+)\*?", text[i:])
            if m:
                cmd = m.group(1)
                j = i + m.end()
                if j < n and text[j] == "[":
                    close_bracket = text.find("]", j)
                    if close_bracket != -1:
                        j = close_bracket + 1
                if cmd == "section" and j < n and text[j] == "{":
                    inner, end = _read_braced_group(text, j)
                    out.append(f"\n## {_unwrap_latex_macros(inner)}\n")
                    i = end
                    continue
                if cmd == "subsection" and j < n and text[j] == "{":
                    inner, end = _read_braced_group(text, j)
                    out.append(f"\n### {_unwrap_latex_macros(inner)}\n")
                    i = end
                    continue
                if cmd == "item":
                    out.append("\n- ")
                    i = j
                    continue
                if cmd in _KEEP_ARG2_MACROS and j < n and text[j] == "{":
                    _, after1 = _read_braced_group(text, j)
                    if after1 < n and text[after1] == "{":
                        label, end = _read_braced_group(text, after1)
                        out.append(_unwrap_latex_macros(label))
                        i = end
                        continue
                    i = after1
                    continue
                if cmd in _KEEP_ARG1_MACROS and j < n and text[j] == "{":
                    inner, end = _read_braced_group(text, j)
                    out.append(_unwrap_latex_macros(inner))
                    i = end
                    continue
                if cmd in _DROP_ARG1_MACROS:
                    k = j
                    while k < n and text[k] == "{":
                        _, k = _read_braced_group(text, k)
                        if cmd != "fontsize":
                            break
                    out.append(" ")
                    i = k
                    continue
                if cmd in {"begin", "end"} and j < n and text[j] == "{":
                    _, end = _read_braced_group(text, j)
                    out.append("\n")
                    i = end
                    continue
                if cmd in _SYMBOL_MACROS:
                    out.append(_SYMBOL_MACROS[cmd])
                    i = j
                    continue
                if j < n and text[j] == "{":
                    inner, end = _read_braced_group(text, j)
                    out.append(_unwrap_latex_macros(inner))
                    i = end
                    continue
                out.append(" ")
                i = j
                continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _strip_latex(content: str) -> str:
    """Convert a LaTeX resume file into clean, compact plain text starting at the first real section."""
    body_start = content.find(r"\begin{document}")
    if body_start != -1:
        content = content[body_start + len(r"\begin{document}") :]
    content = content.replace(r"\end{document}", "")

    content = re.sub(r"(?m)^%.*$", "", content)
    content = re.sub(r"(?<!\\)%.*$", "", content, flags=re.MULTILINE)

    sec_match = re.search(r"\\section\*?\{(?:SKILLS|Skills|Professional Summary)\}", content, re.IGNORECASE)
    if not sec_match:
        sec_match = re.search(r"\\section\*?\{", content)
    if sec_match:
        content = content[sec_match.start() :]

    content = _unwrap_latex_macros(content)
    content = content.replace("--", "-").replace("---", "-")
    content = re.sub(r"\{\s*|\s*\}", " ", content)
    content = re.sub(r"[ \t]+", " ", content)
    content = re.sub(r" *\n *", "\n", content)
    content = re.sub(r"\n{3,}", "\n\n", content)
    lines = [ln for ln in content.splitlines() if ln.strip() not in ("-", "•")]
    return "\n".join(lines).strip()
