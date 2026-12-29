import re
from typing import Iterable, Optional

from llm.models import ErrorCategory, LLMErrorInfo

_AUTHENTICATION_MARKERS = (
    "401 unauthorized",
    "error code: 401",
    "invalid_api_key",
    "invalid api key",
    "api_key_invalid",
    "api key not valid",
    "api_key_expired",
    "api key expired",
    "key expired",
    "expired api key",
    "token expired",
    "token_invalid",
    "token not provided",
    "invalid token",
    "no api key",
    "authentication error",
    "authentication failed",
    "bad credentials",
    "unauthorized",
    "revoked api key",
    "key has been revoked",
    "account_deactivated",
    "account has been suspended",
    "organization has been restricted",
)

_BILLING_MARKERS = (
    "402 payment required",
    "error code: 402",
    "billing_not_active",
    "payment required",
    "purchase pre-paid credits",
    "pre-paid credits",
    "credit balance is too low",
    "insufficient balance",
    "insufficient_balance",
    "balance is insufficient",
    "insufficient credits",
    "no credits",
    "out of credits",
    "credits exhausted",
    "add credits",
    "depleted",
)

_RATE_LIMIT_MARKERS = (
    "rate_limit",
    "rate limit",
    "too many requests",
    "quota exceeded",
    "quota_exceeded",
    "quota_exhausted",
    "insufficient_quota",
    "exceeded your current quota",
    "daily limit",
    "limit reached",
    "free tier exhausted",
    "free quota",
    "resource_exhausted",
    "resource exhausted",
    "requests per minute",
    "tokens per minute",
    "requests per day",
)

_TOKEN_LIMIT_MARKERS = (
    "request too large",
    "context_length_exceeded",
    "maximum context length",
    "context length",
    "token limit",
    "too many tokens",
    "prompt is too long",
    "input is too long",
    "payload too large",
    "exceeds max_tokens",
)

_MODEL_UNAVAILABLE_MARKERS = (
    "model_not_found",
    "does not exist",
    "model not found",
    "is not a chat model",
    "is not a valid model id",
    "unknown model:",
    "not in our catalog",
    "has been retired",
    "is not available for this api key",
    "is not available for your account",
    "is not available on your usage tier",
    "is not available for your current group",
    "plus subscription required",
    "404 not found",
)

_TIMEOUT_MARKERS = (
    "timed out",
    "timeout",
    "deadline exceeded",
    "deadline_exceeded",
    "read operation timed out",
)

_RETRY_AFTER_RE = re.compile(r"retry[\s_-]*after[:\s]+(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds?)?", re.IGNORECASE)
_TRY_AGAIN_RE = re.compile(r"try again in\s+(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds?)", re.IGNORECASE)

_SECRET_PATTERNS = (
    (re.compile(r"AIza[0-9A-Za-z\-_]{20,}"), "[REDACTED]"),
    (re.compile(r"gsk_[0-9A-Za-z]{20,}"), "[REDACTED]"),
    (re.compile(r"hf_[0-9A-Za-z]{20,}"), "[REDACTED]"),
    (re.compile(r"vaaya_sk_[0-9A-Za-z\-_]{12,}"), "[REDACTED]"),
    (re.compile(r"sk-[0-9A-Za-z\-_]{16,}"), "[REDACTED]"),
    (re.compile(r"kn-[0-9A-Za-z\-_]{12,}"), "[REDACTED]"),
    (re.compile(r"(?i)(bearer\s+)[^\s'\",;]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)([?&](?:api_?key|key|access_token|token)=)[^&\s'\",;]+"), r"\1[REDACTED]"),
    (
        re.compile(r"(?i)((?:api[_-]?key|access_token|auth_token|secret)\s*[:=]\s*['\"]?)[A-Za-z0-9_\-\.]{16,}"),
        r"\1[REDACTED]",
    ),
)

_MAX_SAFE_MESSAGE_LEN = 320


def redact_secrets(text: str, known_secrets: Iterable[str] = ()) -> str:
    """Removes known API keys and common credential patterns from error/log text."""
    sanitized = str(text or "")
    for secret in known_secrets:
        if secret and len(secret) >= 6:
            sanitized = sanitized.replace(secret, "[REDACTED]")
    for pattern, replacement in _SECRET_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    sanitized = re.sub(r"\s+", " ", sanitized).strip()
    if len(sanitized) > _MAX_SAFE_MESSAGE_LEN:
        sanitized = sanitized[:_MAX_SAFE_MESSAGE_LEN] + "..."
    return sanitized


def get_http_status_code(err: Exception) -> Optional[int]:
    """Extracts an HTTP status code from SDK exceptions when available."""
    status = getattr(err, "status_code", None)
    if isinstance(status, int):
        return status
    resp = getattr(err, "response", None)
    resp_status = getattr(resp, "status_code", None)
    return resp_status if isinstance(resp_status, int) else None


def extract_retry_after_seconds(err: Exception) -> Optional[float]:
    """Extracts Retry-After hint in seconds from response headers or error text."""
    resp = getattr(err, "response", None)
    headers = getattr(resp, "headers", None)
    if headers and hasattr(headers, "get"):
        raw_header = headers.get("retry-after") or headers.get("Retry-After")
        if raw_header:
            try:
                val = float(str(raw_header).strip())
                return val if val >= 0 else None
            except ValueError:
                pass

    msg = str(err)
    for pattern in (_RETRY_AFTER_RE, _TRY_AGAIN_RE):
        match = pattern.search(msg)
        if match:
            try:
                val = float(match.group(1))
                unit = (match.group(2) or "s").lower()
                return round(val / 1000.0 if unit == "ms" else val, 2)
            except ValueError:
                continue
    return None


def _is_timeout_exception(err: Exception, status_code: Optional[int], msg_lower: str) -> bool:
    if isinstance(err, TimeoutError) or status_code in (408, 504):
        return True
    err_type = type(err).__name__.lower()
    if "timeout" in err_type:
        return True
    return any(marker in msg_lower for marker in _TIMEOUT_MARKERS)


def classify_llm_error(
    err: Exception,
    known_secrets: Iterable[str] = (),
    extra_model_unavailable_markers: Iterable[str] = (),
    extra_token_limit_markers: Iterable[str] = (),
) -> LLMErrorInfo:
    """Classifies an exception into a normalized, secret-safe LLMErrorInfo."""
    status_code = get_http_status_code(err)
    raw_msg = f"{type(err).__name__}: {err}"
    msg_lower = raw_msg.lower()
    safe_msg = redact_secrets(raw_msg, known_secrets=known_secrets)
    retry_after = extract_retry_after_seconds(err)

    if isinstance(err, ValueError) and "empty response" in msg_lower:
        return LLMErrorInfo(
            category=ErrorCategory.EMPTY_RESPONSE,
            safe_message=safe_msg,
            status_code=status_code,
        )

    if status_code == 401 or any(marker in msg_lower for marker in _AUTHENTICATION_MARKERS):
        return LLMErrorInfo(
            category=ErrorCategory.AUTHENTICATION,
            safe_message=safe_msg,
            status_code=status_code,
            permanent_key_failure=True,
        )

    if status_code == 402 or any(marker in msg_lower for marker in _BILLING_MARKERS):
        return LLMErrorInfo(
            category=ErrorCategory.BILLING_EXHAUSTED,
            safe_message=safe_msg,
            status_code=status_code,
            permanent_key_failure=True,
        )

    # 403/410 for gated, retired, or account/tier-ineligible models should skip the model without penalizing the key.
    # Check BEFORE the generic 403 "api key" branch (e.g., SeaLion says "model ... is not available for this API key").
    if status_code == 410 or (
        status_code == 403
        and any(
            marker in msg_lower
            for marker in (
                "gated",
                "access to model",
                "restricted repo",
                "is not available for this api key",
                "is not available for your account",
                "is not available on your usage tier",
                "plus subscription required",
                "has been retired",
            )
        )
    ):
        return LLMErrorInfo(
            category=ErrorCategory.MODEL_UNAVAILABLE,
            safe_message=safe_msg,
            status_code=status_code,
            skip_model=True,
        )

    # 403 specifically tied to key/account revocation should permanently mark the key failed.
    if status_code == 403 and any(
        marker in msg_lower for marker in ("api key", "api_key", "expired", "revoked", "suspended", "deactivated", "billing")
    ):
        return LLMErrorInfo(
            category=ErrorCategory.AUTHENTICATION,
            safe_message=safe_msg,
            status_code=status_code,
            permanent_key_failure=True,
        )

    if _is_timeout_exception(err, status_code, msg_lower):
        return LLMErrorInfo(
            category=ErrorCategory.TIMEOUT,
            safe_message=safe_msg,
            status_code=status_code,
        )

    if status_code == 413 or any(
        marker in msg_lower for marker in (*_TOKEN_LIMIT_MARKERS, *extra_token_limit_markers)
    ):
        return LLMErrorInfo(
            category=ErrorCategory.TOKEN_LIMIT,
            safe_message=safe_msg,
            status_code=status_code,
            skip_model=True,
        )

    if status_code == 429 or any(marker in msg_lower for marker in _RATE_LIMIT_MARKERS):
        return LLMErrorInfo(
            category=ErrorCategory.RATE_LIMIT,
            safe_message=safe_msg,
            status_code=status_code,
            retry_after_seconds=retry_after,
        )

    if status_code == 404 or any(
        marker in msg_lower for marker in (*_MODEL_UNAVAILABLE_MARKERS, *extra_model_unavailable_markers)
    ):
        return LLMErrorInfo(
            category=ErrorCategory.MODEL_UNAVAILABLE,
            safe_message=safe_msg,
            status_code=status_code,
            skip_model=True,
        )

    return LLMErrorInfo(
        category=ErrorCategory.PROVIDER_ERROR,
        safe_message=safe_msg,
        status_code=status_code,
        retry_after_seconds=retry_after,
    )
