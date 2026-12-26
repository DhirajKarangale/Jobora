import json
import time
import urllib.error
import urllib.request
from typing import Any, ClassVar, Optional

from llm.models import LLMRequest, LLMResponse
from llm.providers.base import BaseLLMProvider, extract_message_text

DEFAULT_ENDPOINT_URL = "http://127.0.0.1:31415/v1/chat/completions"
_MAX_ERROR_BODY_BYTES = 2048


class _ResponseStub:
    """Minimal response wrapper exposing status_code and headers to classify_llm_error."""

    def __init__(self, status_code: int, headers: Any) -> None:
        self.status_code = status_code
        self.headers = headers


class _FreeLLMAPIHTTPError(Exception):
    """HTTP error raised by FreeLLMAPIProvider carrying status code and headers."""

    def __init__(self, message: str, status_code: int, headers: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response = _ResponseStub(status_code=status_code, headers=headers)


def _extract_dict_usage(data: dict[str, Any]) -> dict[str, int]:
    raw_usage = data.get("usage")
    if not isinstance(raw_usage, dict):
        return {}
    usage: dict[str, int] = {}
    for src_key, dst_key in (
        ("prompt_tokens", "input_tokens"),
        ("input_tokens", "input_tokens"),
        ("completion_tokens", "output_tokens"),
        ("output_tokens", "output_tokens"),
        ("total_tokens", "total_tokens"),
    ):
        val = raw_usage.get(src_key)
        if not isinstance(val, bool) and isinstance(val, int) and dst_key not in usage:
            usage[dst_key] = val
    return usage


def _extract_error_message(body_text: str, status_code: int) -> str:
    if not body_text:
        return f"HTTP {status_code}"
    try:
        parsed = json.loads(body_text)
        if isinstance(parsed, dict):
            err_obj = parsed.get("error")
            if isinstance(err_obj, dict) and err_obj.get("message"):
                return f"HTTP {status_code}: {err_obj['message']}"
            if isinstance(err_obj, str) and err_obj:
                return f"HTTP {status_code}: {err_obj}"
            if parsed.get("message"):
                return f"HTTP {status_code}: {parsed['message']}"
    except (ValueError, TypeError):
        pass
    return f"HTTP {status_code}: {body_text}"


class FreeLLMAPIProvider(BaseLLMProvider):
    """Local/OpenAI-compatible Free LLM API provider using stdlib urllib."""

    adapter_name: ClassVar[str] = "free_llm_api"

    def _get_endpoint_url(self) -> str:
        url = str(self.config.extra.get("endpoint_url") or DEFAULT_ENDPOINT_URL).strip()
        return url or DEFAULT_ENDPOINT_URL

    def invoke(self, request: LLMRequest, model: Any, api_key: str, timeout: float) -> LLMResponse:
        model_name = self.model_display_name(model) or "auto"
        messages: list[dict[str, str]] = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})

        payload: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "temperature": request.temperature,
        }
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens

        body_bytes = json.dumps(payload).encode("utf-8")
        http_req = urllib.request.Request(
            url=self._get_endpoint_url(),
            data=body_bytes,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        start = time.perf_counter()
        try:
            with urllib.request.urlopen(http_req, timeout=timeout) as resp:
                raw_body = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as err:
            try:
                err_body = err.read(_MAX_ERROR_BODY_BYTES).decode("utf-8", errors="replace").strip()
            finally:
                err.close()
            raise _FreeLLMAPIHTTPError(
                message=_extract_error_message(err_body, err.code),
                status_code=err.code,
                headers=err.headers,
            ) from err
        except urllib.error.URLError as err:
            reason = err.reason
            if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
                raise TimeoutError(f"Free LLM API request timed out: {reason}") from err
            raise
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        try:
            data = json.loads(raw_body)
        except json.JSONDecodeError as err:
            raise ValueError(f"Invalid JSON returned by Free LLM API: {err}") from err

        if not isinstance(data, dict):
            raise ValueError("Unexpected non-object JSON response returned by Free LLM API.")

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ValueError("Empty response returned by Free LLM API (missing choices).")

        first_choice = choices[0]
        message = first_choice.get("message")
        raw_content = message.get("content") if isinstance(message, dict) else first_choice.get("text")
        text = extract_message_text(raw_content)
        if not text.strip():
            raise ValueError("Empty response returned by Free LLM API.")

        returned_model = str(data.get("model") or "").strip() or model_name
        finish_reason_raw = first_choice.get("finish_reason")
        finish_reason: Optional[str] = str(finish_reason_raw) if finish_reason_raw else None

        return LLMResponse(
            text=text,
            provider=self.name,
            model=returned_model,
            key_index=0,
            latency_ms=latency_ms,
            usage=_extract_dict_usage(data),
            finish_reason=finish_reason,
        )
