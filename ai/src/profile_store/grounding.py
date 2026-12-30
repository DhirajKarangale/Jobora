"""Generalized post-generation grounding & PII-leak verifier for Resume, Q&A, and Email."""

from __future__ import annotations

import calendar
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from profile_store.computed import compute_owned_skill_index
from profile_store.loader import load_profile_bundle
from profile_store.models import ProfileBundle

_URL_RE = re.compile(r"https?://[^\s)\]>\"']+", re.IGNORECASE)
_NEGATION_PREFIX_RE = re.compile(
    r"\b(?:not|never|haven't|have\s+not|hasn't|has\s+not|don't|do\s+not|no\s+(?:experience|hands-on|production)|without|outside|unlike|missing|lack(?:ing)?)\b[^.;\n]{0,40}$",
    re.IGNORECASE,
)
_GO_LANG_RE = re.compile(
    r"\b(?:golang|Go\s+(?:lang|language|programming|backend|service|services|microservice|microservices|API|APIs|developer|engineer)|(?:with|in|using|and|or)\s+Go\b)"
)


def _collect_verified_urls(bundle: ProfileBundle) -> Set[str]:
    urls: Set[str] = set()
    for link in bundle.identity.links.values():
        urls.add(link.url.rstrip("/").lower())
    for proj in bundle.projects.projects:
        for u in proj.urls.values():
            urls.add(u.rstrip("/").lower())
        for il in proj.inline_links:
            urls.add(il.url.rstrip("/").lower())
    for item in bundle.achievements.items:
        for il in item.links:
            urls.add(il.url.rstrip("/").lower())
    return urls


def _format_inr_variants(amount: float) -> List[str]:
    val = int(round(amount))
    s = str(val)
    out = [s]
    if len(s) > 3:
        # Indian grouping and international grouping for numeric INR values
        head, tail = s[:-3], s[-3:]
        groups: List[str] = []
        while len(head) > 2:
            groups.append(head[-2:])
            head = head[:-2]
        if head:
            groups.append(head)
        out.append(",".join(reversed(groups)) + "," + tail)
        out.append(f"{val:,}")
    return list(dict.fromkeys(out))


def _collect_pii_patterns(bundle: ProfileBundle, channel: str) -> List[Tuple[str, re.Pattern[str]]]:
    """Return `(label, compiled_regex)` pairs that must NOT leak into the given output channel."""
    priv = bundle.private
    pats: List[Tuple[str, re.Pattern[str]]] = []

    def _add_lit(label: str, needle: str) -> None:
        clean = (needle or "").strip()
        if not clean:
            return
        pats.append((label, re.compile(rf"(?<![a-z0-9]){re.escape(clean)}(?![a-z0-9])", re.IGNORECASE)))

    def _add_date_variants(label: str, iso_date: str) -> None:
        parts = iso_date.split("-")
        _add_lit(label, iso_date)
        if len(parts) == 3:
            y, m_str, d_str = parts
            _add_lit(label, f"{d_str}/{m_str}/{y}")
            _add_lit(label, f"{m_str}/{d_str}/{y}")
            _add_lit(label, f"{d_str}-{m_str}-{y}")
            try:
                m_int, d_int = int(m_str), int(d_str)
                mon_full = calendar.month_name[m_int]
                mon_abbr = calendar.month_abbr[m_int]
                mon_pat = rf"(?:{re.escape(mon_full)}|{re.escape(mon_abbr)}\.?)"
                day_pat = rf"0?{d_int}(?:st|nd|rd|th)?"
                # Match "3 Feb 2027", "3rd February 2027", "Feb 3, 2027", "February 3rd, 2027"
                pats.append((
                    label,
                    re.compile(
                        rf"\b(?:{day_pat}\s+{mon_pat},?\s+{y}|{mon_pat}\s+{day_pat},?\s+{y})\b",
                        re.IGNORECASE,
                    ),
                ))
            except (ValueError, IndexError):
                pass

    def _add_lpa_val(label: str, amount_inr: float, *, include_rounded: bool = False) -> None:
        lpa = amount_inr / 100000.0
        exact = f"{lpa:.2f}"
        # Exact 2-decimal LPA figures match with unit or standalone; rounded 1-decimal figures require unit/comp context.
        pats.append((
            label,
            re.compile(
                rf"(?<![0-9.]){re.escape(exact)}(?:\s*(?:lpa|lacs?|lakhs?|l)\b|(?![a-z0-9.]))",
                re.IGNORECASE,
            ),
        ))
        rounded = f"{round(lpa, 1):.1f}"
        if (include_rounded and abs(round(lpa, 1) - lpa) <= 0.05) or abs(lpa - round(lpa, 1)) < 0.005:
            pats.append((
                label,
                re.compile(
                    rf"(?<![0-9.]){re.escape(rounded)}\s*(?:lpa|lacs?|lakhs?|l)\b"
                    rf"|\b(?:ctc|salary|package|compensation|pay|expect\w*|earn\w*|make|current\w*)\b[^.;\n]{{0,24}}(?<![0-9.]){re.escape(rounded)}(?![0-9.])",
                    re.IGNORECASE,
                ),
            ))

    def _add_inr_val(label: str, amount_inr: float) -> None:
        for v in _format_inr_variants(amount_inr):
            _add_lit(label, v)
        if amount_inr >= 1000 and int(round(amount_inr)) % 1000 == 0:
            k_val = int(round(amount_inr)) // 1000
            pats.append((
                label,
                re.compile(rf"(?<![0-9.]){k_val}\s*k(?:\s*(?:/|per\s+)?(?:mo|month|monthly|pm)\b|\b)", re.IGNORECASE),
            ))

    # Always block core secrets from LLM output across all channels
    if priv.date_of_birth:
        _add_date_variants("date_of_birth", priv.date_of_birth)
    if priv.address.line1:
        _add_lit("address", priv.address.line1)
        skip_toks = {
            "phase", "sector", "block", "tower", "floor", "street", "road", "nagar",
            "apartment", "apartments", "building", "colony", "layout", "cross", "main",
            "india", bundle.identity.current_location.city.lower(),
            bundle.identity.current_location.state.lower(),
            bundle.identity.current_location.country.lower(),
        }
        for raw_tok in re.split(r"[,;\-\s]+", priv.address.line1):
            tok = raw_tok.strip(" .")
            if len(tok) >= 5 and tok.isalpha() and tok.lower() not in skip_toks:
                _add_lit("address_locality", tok)
    if priv.address.postal_code:
        _add_lit("postal_code", priv.address.postal_code)
    if priv.legal_name and priv.legal_name.lower() != bundle.identity.display_name.lower():
        _add_lit("legal_name", priv.legal_name)
    if priv.portal_accounts.cutshort_matches_for_id:
        _add_lit("cutshort_matches_for_id", priv.portal_accounts.cutshort_matches_for_id)

    qa_pol = priv.sharing_policy.expose_to_qa
    block_comp = (channel == "qa" and not qa_pol.current_ctc) or (channel == "email" and not priv.sharing_policy.expose_to_email)
    block_lwd = (channel == "qa" and not qa_pol.last_working_day) or (channel == "email" and not priv.sharing_policy.expose_to_email)
    block_notice = (channel == "qa" and not qa_pol.notice_period) or (channel == "email" and not priv.sharing_policy.expose_to_email)
    block_eeo = (channel == "qa" and not qa_pol.eeo_demographics) or (channel == "email" and not priv.sharing_policy.expose_to_email)

    if block_comp:
        cc = priv.compensation_current
        is_inr = (cc.currency or "INR").upper() == "INR"
        if cc.annual_ctc_inr is not None:
            if is_inr:
                _add_lpa_val("current_ctc", cc.annual_ctc_inr, include_rounded=True)
            _add_inr_val("current_ctc", cc.annual_ctc_inr)
        if cc.fixed_inr is not None:
            if is_inr:
                _add_lpa_val("current_ctc_fixed", cc.fixed_inr)
            _add_inr_val("current_ctc_fixed", cc.fixed_inr)
        if cc.variable_inr is not None:
            if is_inr:
                _add_lpa_val("current_ctc_variable", cc.variable_inr)
            _add_inr_val("current_ctc_variable", cc.variable_inr)
        if cc.monthly_in_hand_inr is not None:
            _add_inr_val("monthly_in_hand", cc.monthly_in_hand_inr)

    # Monthly expected figure is NOT approved for Q&A (A5 allows only annual range)
    if channel == "qa":
        exp_ctc = bundle.job_rules.portal_search.get("expected_ctc") or {}
        monthly_exp = exp_ctc.get("monthly_expected_inr") if isinstance(exp_ctc, dict) else None
        if monthly_exp is not None:
            _add_lpa_val("expected_monthly_ctc", float(monthly_exp))
            _add_inr_val("expected_monthly_ctc", float(monthly_exp))

    if block_lwd and priv.availability.last_working_day:
        _add_date_variants("last_working_day", priv.availability.last_working_day)

    if block_notice and priv.availability.notice_period_days is not None:
        days = int(priv.availability.notice_period_days)
        word_nums = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}
        months_approx = max(1, round(days / 30)) if days >= 25 else 0
        if months_approx:
            m_word = word_nums.get(months_approx)
            month_alt = rf"(?:{months_approx}|{m_word})" if m_word else str(months_approx)
            unit_pat = rf"(?:{days}[\s-]*(?:d|days?)|{month_alt}[\s-]*(?:mo|months?))"
        else:
            unit_pat = rf"(?:{days}[\s-]*(?:d|days?))"
        pats.append((
            "notice_period",
            re.compile(
                rf"\b(?:{unit_pat}\s+(?:(?:of\s+)?notice(?:\s+period)?|left|remaining|to\s+go)|"
                rf"notice(?:\s+period)?\s*(?:is|of|:|remains?|left)?\s*{unit_pat}|"
                rf"serving\s+(?:a\s+|my\s+)?notice|"
                rf"(?:join|start|available|onboard)\b[^.;\n]{{0,20}}\b{days}[\s-]*(?:d|days?))\b",
                re.IGNORECASE,
            ),
        ))

    if block_eeo:
        generic_eeo = {"no", "yes", "prefer not to say", "prefer not to answer", "decline", "decline to self-identify"}
        ambiguous_english_eeo = {"straight", "man", "single", "black", "white"}
        for field_name in type(priv.eeo_demographics).model_fields:
            entry = getattr(priv.eeo_demographics, field_name, None)
            if entry is None:
                continue
            vals = [entry.value or ""]
            if field_name in ("sexual_orientation", "pronouns"):
                vals.extend(entry.preferred_options or [])
            for raw_v in dict.fromkeys(v.strip() for v in vals if v and v.strip()):
                rv_low = raw_v.lower()
                if rv_low in generic_eeo:
                    continue
                if field_name in ("sexual_orientation", "pronouns") and rv_low not in ambiguous_english_eeo:
                    _add_lit(f"eeo_{field_name}", raw_v)
                else:
                    # Require EEO/self-ID framing for ambiguous plain words (e.g. "straight answer", "male/female classifier").
                    pats.append((
                        f"eeo_{field_name}",
                        re.compile(
                            rf"(?:\b(?:i\s+am|i'm|identify\s+as|my\s+(?:gender|race|ethnicity|orientation)\s+is)\b|(?:gender|sex|race|ethnicity|orientation)\s*[:=])[^.;\n]{{0,30}}\b{re.escape(raw_v)}\b",
                            re.IGNORECASE,
                        ),
                    ))

    return pats


def verify_text_grounding(
    text: str,
    bundle: Optional[ProfileBundle] = None,
    *,
    channel: str = "qa",
    jd_text: str = "",
) -> Dict[str, Any]:
    """Verify generated Q&A / Email / Resume text against verified profile data.

    Returns `{is_grounded, pii_leaks, unverified_urls, stale_metrics, unowned_skill_claims, banned_phrases}`.
    """
    b = bundle or load_profile_bundle()
    content = text or ""
    low = content.lower()

    pii_leaks: List[str] = []
    for label, pat in _collect_pii_patterns(b, channel):
        if pat.search(content):
            pii_leaks.append(label)

    # Check URLs strictly against verified profile links + any URLs explicitly present in JD
    allowed_urls = _collect_verified_urls(b)
    jd_urls = {u.rstrip("/.,;").lower() for u in _URL_RE.findall(jd_text or "")}
    unverified_urls: List[str] = []
    for raw_u in _URL_RE.findall(content):
        norm_u = raw_u.rstrip("/.,;").lower()
        if norm_u not in allowed_urls and norm_u not in jd_urls:
            unverified_urls.append(raw_u)

    stale_list = [m.lower() for m in (b.achievements.superseded_metrics or [])]
    stale_metrics = [m for m in stale_list if m in low]

    # Check affirmative claims of explicitly non-owned skills (ignore negated mentions & English verb "go"!)
    skill_idx = compute_owned_skill_index(b)
    unowned_skill_claims: List[str] = []
    for bad_skill in sorted(skill_idx["non_owned"]):
        if bad_skill in skill_idx["aliases"] or bad_skill in ("android", "ios", "cad", "ros"):
            continue
        if bad_skill == "go":
            if _GO_LANG_RE.search(content):
                for m in _GO_LANG_RE.finditer(content):
                    prefix = low[max(0, m.start() - 60) : m.start()]
                    if not _NEGATION_PREFIX_RE.search(prefix) and not re.search(
                        r"\b(?:asked\s+about|role\s+asks\s+for|jd\s+mentions|for\s+this\s+role)\b", prefix
                    ):
                        unowned_skill_claims.append("go")
                        break
            continue
        if len(bad_skill) < 2:
            continue
        if len(bad_skill) < 3 and bad_skill not in ("c#", "r"):
            continue
        for m in re.finditer(rf"(?<![a-z0-9+#.]){re.escape(bad_skill)}(?![a-z0-9+#])", low):
            prefix = low[max(0, m.start() - 60) : m.start()]
            if _NEGATION_PREFIX_RE.search(prefix):
                continue
            if re.search(r"\b(?:asked\s+about|role\s+asks\s+for|jd\s+mentions|for\s+this\s+role)\b", prefix):
                continue
            unowned_skill_claims.append(bad_skill)
            break

    # Soft style check for banned phrases
    banned_list = (
        b.communication_rules.qa.banned_phrases
        if channel == "qa"
        else (b.communication_rules.email.banned_phrases if channel == "email" else [])
    )
    banned_hits = [p for p in banned_list if re.search(rf"(?<![a-z0-9]){re.escape(p.lower())}(?![a-z0-9])", low)]

    is_grounded = not pii_leaks and not unverified_urls and not stale_metrics and not unowned_skill_claims
    return {
        "is_grounded": is_grounded,
        "pii_leaks": sorted(set(pii_leaks)),
        "unverified_urls": unverified_urls,
        "stale_metrics": stale_metrics,
        "unowned_skill_claims": unowned_skill_claims,
        "banned_phrases": banned_hits,
    }
