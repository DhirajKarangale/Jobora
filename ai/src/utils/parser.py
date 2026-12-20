import re
import json
import html
import unicodedata
from typing import Dict, Any


def clean_text(raw_text: Any) -> str:
    if hasattr(raw_text, "content"):
        text = raw_text.content
    elif isinstance(raw_text, dict) and "content" in raw_text:
        text = raw_text.get("content", "")
    else:
        text = str(raw_text)

    if not isinstance(text, str) or not text.strip():
        return ""

    text = html.unescape(text)
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"</?think>", "", text, flags=re.IGNORECASE)
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r'[\U00010000-\U0010ffff]', '', text)
    text = re.sub(r"^(?:here\s+is\s+the\s+cleaned\s+(?:plain\s+)?text:?|here's\s+the\s+cleaned\s+text:?|cleaned\s+job\s+description:?)", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"(?:note:\s*i've\s+followed\s+the\s+instructions.*$|here\s+is\s+the\s+normalized\s+text.*$)", "", text, flags=re.IGNORECASE | re.DOTALL).strip()
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def sanitize_data(obj: Any) -> Any:
    if isinstance(obj, str):
        return clean_text(obj)
    elif isinstance(obj, list):
        return [sanitize_data(item) for item in obj]
    elif isinstance(obj, dict):
        return {clean_text(str(k)): sanitize_data(v) for k, v in obj.items()}
    return obj


def _escape_unescaped_inner_quotes(json_str: str) -> str:
    """Repair unescaped ASCII quotes inside JSON string literals via structural lookahead."""
    out = []
    n = len(json_str)
    i = 0
    in_string = False
    while i < n:
        ch = json_str[i]
        if ch == "\\" and i + 1 < n and in_string:
            out.append(ch)
            out.append(json_str[i + 1])
            i += 2
            continue
        if ch == '"':
            if not in_string:
                in_string = True
                out.append(ch)
            else:
                j = i + 1
                while j < n and json_str[j] in " \t\r\n":
                    j += 1
                next_ch = json_str[j] if j < n else ""
                if next_ch in ("", ",", "}", "]", ":"):
                    in_string = False
                    out.append(ch)
                else:
                    out.append("'")
            i += 1
            continue
        if in_string and ch in ("\n", "\r"):
            out.append(" ")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def fix_invalid_json_syntax(json_str: str) -> str:
    json_str = re.sub(r",\s*([\}\]])", r"\1", json_str)
    json_str = re.sub(r"(?<=[{,])\s*'([^'\"]+)'\s*:", r'"\1":', json_str)
    # Repair missing commas between adjacent JSON properties/elements across newlines
    json_str = re.sub(r'([\]}"\d]|true|false|null)[ \t]*\r?\n([ \t]*(?:"|\{|\[))', r"\1,\n\2", json_str)
    return json_str


def _extract_raw_text(raw_text: Any) -> str:
    if hasattr(raw_text, "content"):
        text = raw_text.content
    elif isinstance(raw_text, dict) and "content" in raw_text:
        text = raw_text.get("content", "")
    else:
        text = str(raw_text)
    if not isinstance(text, str):
        return ""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"</?think>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"```(?:json)?", "", text, flags=re.IGNORECASE).strip()
    return text


def extract_json(raw_text: Any) -> Dict[str, Any]:
    # Parse raw text BEFORE clean_text() converts curly quotes (\u201c/\u201d) into
    # unescaped literal ASCII double quotes that break valid JSON strings.
    raw = _extract_raw_text(raw_text)
    start = raw.find("{")
    end = raw.rfind("}")

    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found in model output: " + raw[:100])

    json_string = raw[start : end + 1]

    try:
        parsed_dict = json.loads(json_string)
        return sanitize_data(parsed_dict)
    except json.JSONDecodeError:
        pass

    # Fallback: try syntax repair (trailing commas, single-quoted keys, missing newline commas, inner quotes)
    fixed_json_string = fix_invalid_json_syntax(json_string)
    for candidate in (fixed_json_string, fix_invalid_json_syntax(_escape_unescaped_inner_quotes(json_string))):
        try:
            parsed_dict = json.loads(candidate)
            return sanitize_data(parsed_dict)
        except json.JSONDecodeError:
            pass

    # Last fallback: clean HTML entities before retrying syntax repair
    cleaned = clean_text(raw_text)
    cleaned = re.sub(r"```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
    c_start = cleaned.find("{")
    c_end = cleaned.rfind("}")
    if c_start != -1 and c_end > c_start:
        sub = cleaned[c_start : c_end + 1]
        for candidate in (fix_invalid_json_syntax(sub), fix_invalid_json_syntax(_escape_unescaped_inner_quotes(sub))):
            try:
                parsed_dict = json.loads(candidate)
                return sanitize_data(parsed_dict)
            except json.JSONDecodeError as e:
                last_err = e
        raise ValueError(f"Failed to decode JSON after syntax repair: {last_err}")

    raise ValueError("No JSON object found in model output: " + cleaned[:100])
