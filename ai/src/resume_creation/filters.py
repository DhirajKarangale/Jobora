import re
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

# Known job portal domains whose job links are NOT direct company application links.
JOB_PORTAL_DOMAINS = (
    "linkedin.com",
    "naukri.com",
    "naukri.in",
    "wellfound.com",
    "angel.co",
    "cutshort.io",
    "instahyre.com",
    "indeed.com",
    "glassdoor.com",
    "glassdoor.co.in",
    "foundit.in",
    "monster.com",
    "monsterindia.com",
    "shine.com",
    "timesjobs.com",
    "hirist.com",
    "hirist.tech",
    "internshala.com",
    "dice.com",
    "ziprecruiter.com",
    "simplyhired.com",
    "ambitionbox.com",
    "apna.co",
    "workindia.in",
    "jobgether.com",
    "hirect.in",
    "weekday.works",
)

_TRACKING_PARAM_NAMES = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "utm_id", "utm_name",
    "source", "src", "ref", "refid", "reference", "referrer", "referral",
    "trk", "trkinfo", "trackingid", "gh_src", "lever-source", "ashby_src",
    "fbclid", "gclid", "msclkid", "mc_cid", "mc_eid", "_ga", "_gl",
    "ebp", "recommendedflavor", "sid", "vjs",
})

_REDIRECT_PARAM_NAMES = ("url", "target", "redirect", "redirect_url", "dest")


def _unwrap_redirect_url(raw_url: str) -> Optional[str]:
    current = raw_url.strip()
    if not current or current.lower() in ("about:blank", "#"):
        return None

    for _ in range(3):
        try:
            parsed = urlparse(current)
        except ValueError:
            return None
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            return None

        host = parsed.hostname.lower() if parsed.hostname else ""
        path = parsed.path.lower()
        is_gateway = (
            (host.endswith("linkedin.com") and path.startswith(("/safety/go", "/redir/")))
            or "/gateway" in path
            or "/redirect" in path
        )
        if not is_gateway:
            return current

        query = parse_qs(parsed.query)
        target: Optional[str] = None
        for key in _REDIRECT_PARAM_NAMES:
            values = query.get(key)
            if values and values[0].strip():
                candidate = unquote(values[0].strip())
                if candidate.lower().startswith(("http://", "https://")):
                    target = candidate
                    break
        if target:
            current = target
            continue
        if host.endswith("linkedin.com") and path.startswith("/safety/go"):
            return None
        return current

    return current


def _is_job_portal_host(host: str, path: str) -> bool:
    clean_host = host.lower().strip()
    if clean_host.startswith("www."):
        clean_host = clean_host[4:]

    for domain in JOB_PORTAL_DOMAINS:
        if clean_host == domain or clean_host.endswith("." + domain):
            return True
    if (clean_host == "ycombinator.com" or clean_host.endswith(".ycombinator.com")) and path.lower().startswith("/jobs"):
        return True
    return False


def _normalize_url_for_comparison(url: str) -> Tuple[str, str, Tuple[Tuple[str, str], ...]]:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]

    path = re.sub(r"/+", "/", parsed.path or "/").rstrip("/").lower()
    path = re.sub(r"/(?:apply|application)$", "", path) or "/"

    kept_params = []
    for key, values in parse_qs(parsed.query, keep_blank_values=False).items():
        lk = key.lower()
        if lk.startswith("utm_") or lk in _TRACKING_PARAM_NAMES:
            continue
        for val in values:
            lv = val.strip().lower()
            if lv:
                kept_params.append((lk, lv))
    kept_params.sort()
    return host, path, tuple(kept_params)


def check_direct_company_apply_link(job: Dict[str, Any]) -> Tuple[bool, str]:
    """Return (is_direct_company_link, reason) for a job record before any resume operation."""
    raw_apply = str(job.get("apply_link") or job.get("link") or "").strip()
    raw_portal = str(job.get("portal_link") or "").strip()

    if not raw_apply:
        return False, "Missing apply_link."

    unwrapped_apply = _unwrap_redirect_url(raw_apply)
    if not unwrapped_apply:
        return False, f"Invalid or non-direct apply_link: '{raw_apply}'."

    apply_host, apply_path, apply_params = _normalize_url_for_comparison(unwrapped_apply)
    if not apply_host:
        return False, f"Invalid apply_link host: '{raw_apply}'."

    if raw_portal:
        unwrapped_portal = _unwrap_redirect_url(raw_portal)
        if unwrapped_portal:
            portal_host, portal_path, portal_params = _normalize_url_for_comparison(unwrapped_portal)
            if (apply_host, apply_path, apply_params) == (portal_host, portal_path, portal_params):
                return False, f"apply_link matches portal_link ('{unwrapped_apply}')."
            if apply_host == portal_host and apply_path == portal_path and not apply_params:
                return False, f"apply_link matches portal_link ('{unwrapped_apply}')."

    if _is_job_portal_host(apply_host, apply_path):
        return False, f"apply_link points to job portal '{apply_host}'."

    return True, "Direct company application link."


def has_direct_company_apply_link(job: Dict[str, Any]) -> bool:
    allowed, _ = check_direct_company_apply_link(job)
    return allowed
