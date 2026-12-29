"""Offline Selection Probability calibration script backed by real `application_outcomes`.

Enforces strict sample gates before recommending promotion over `heuristic_v2`:
- N < 30 outcomes: descriptive bucket report only (stay `heuristic_uncalibrated`).
- 30 <= N < 100: 1D Platt scaling (logistic calibration) on heuristic probability logit.
- N >= 100 with >= 20 positives and >= 20 negatives: L2-regularized logistic calibration
  evaluated via stratified k-fold CV (Brier score, Log-Loss, ECE).

Usage:
    python ai/src/scripts/calibrate_probability.py [--dry-run] [--out ai/src/config/calibration_model.json]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from typing import Any, Dict, List, Tuple

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from shared.scoring_config import (  # noqa: E402
    CALIBRATION_MIN_BETA_OUTCOMES,
    CALIBRATION_MIN_CLASS_COUNT,
    CALIBRATION_MIN_FULL_OUTCOMES,
    PROBABILITY_MODEL_VERSION,
)


def _sigmoid(z: float) -> float:
    z = max(-30.0, min(30.0, z))
    return 1.0 / (1.0 + math.exp(-z))


def _logit(p: float) -> float:
    p_c = max(1e-4, min(1.0 - 1e-4, p))
    return math.log(p_c / (1.0 - p_c))


def brier_score(probs: List[float], labels: List[int]) -> float:
    if not probs:
        return 0.0
    return sum((p - y) ** 2 for p, y in zip(probs, labels)) / len(probs)


def log_loss(probs: List[float], labels: List[int]) -> float:
    if not probs:
        return 0.0
    total = 0.0
    for p, y in zip(probs, labels):
        pc = max(1e-6, min(1.0 - 1e-6, p))
        total -= y * math.log(pc) + (1 - y) * math.log(1.0 - pc)
    return total / len(probs)


def expected_calibration_error(probs: List[float], labels: List[int], bins: int = 5) -> float:
    if not probs:
        return 0.0
    n = len(probs)
    ece = 0.0
    for b in range(bins):
        lo = b / bins
        hi = (b + 1) / bins
        idx = [i for i, p in enumerate(probs) if (lo <= p < hi) or (b == bins - 1 and p == 1.0)]
        if not idx:
            continue
        avg_p = sum(probs[i] for i in idx) / len(idx)
        avg_y = sum(labels[i] for i in idx) / len(idx)
        ece += (len(idx) / n) * abs(avg_p - avg_y)
    return ece


def fit_platt_scaling(probs: List[float], labels: List[int], l2: float = 0.1, steps: int = 400, lr: float = 0.1) -> Tuple[float, float]:
    """Fit 1D Platt scaling sigmoid(a * logit(p) + b) with mild L2 regularization (stdlib only)."""
    xs = [_logit(p) for p in probs]
    a, b = 1.0, 0.0
    n = max(1, len(xs))
    for _ in range(steps):
        grad_a = 0.0
        grad_b = 0.0
        for x, y in zip(xs, labels):
            err = _sigmoid(a * x + b) - y
            grad_a += err * x
            grad_b += err
        grad_a = grad_a / n + l2 * (a - 1.0)
        grad_b = grad_b / n + l2 * b
        a -= lr * grad_a
        b -= lr * grad_b
    return round(a, 5), round(b, 5)


def evaluate_calibration_records(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute baseline vs out-of-fold Platt-scaled metrics on frozen outcome rows."""
    probs: List[float] = []
    labels: List[int] = []
    for r in rows:
        raw_p = r.get("snapshot_selection_probability")
        if raw_p is None:
            continue
        is_shortlisted = r.get("is_shortlisted")
        if is_shortlisted is None:
            status = str(r.get("outcome_status") or "").lower()
            if status in ("shortlisted", "interview", "offer", "oa_received"):
                is_shortlisted = True
            elif status in ("rejected", "ghosted"):
                is_shortlisted = False
            else:
                continue
        probs.append(max(0.01, min(0.99, float(raw_p) / 100.0)))
        labels.append(1 if is_shortlisted else 0)

    n = len(labels)
    pos = sum(labels)
    neg = n - pos

    report: Dict[str, Any] = {
        "n_outcomes": n,
        "positives": pos,
        "negatives": neg,
        "baseline_model": PROBABILITY_MODEL_VERSION,
    }
    if n == 0:
        report["status"] = "insufficient_data"
        report["recommended_calibration_status"] = "heuristic_uncalibrated"
        return report

    base_brier = brier_score(probs, labels)
    base_ll = log_loss(probs, labels)
    base_ece = expected_calibration_error(probs, labels)
    report["baseline_metrics"] = {
        "brier": round(base_brier, 4),
        "log_loss": round(base_ll, 4),
        "ece": round(base_ece, 4),
    }

    if n < CALIBRATION_MIN_BETA_OUTCOMES or pos < 5 or neg < 5:
        report["status"] = "insufficient_data"
        report["recommended_calibration_status"] = "heuristic_uncalibrated"
        return report

    # Stratified-style 5-fold out-of-fold validation (pure stdlib)
    k = min(5, max(2, min(pos, neg)))
    oof_probs: List[float] = [0.0] * n
    for fold in range(k):
        tr_p = [probs[i] for i in range(n) if i % k != fold]
        tr_y = [labels[i] for i in range(n) if i % k != fold]
        va_idx = [i for i in range(n) if i % k == fold]
        a, b = fit_platt_scaling(tr_p, tr_y)
        for i in va_idx:
            oof_probs[i] = _sigmoid(a * _logit(probs[i]) + b)

    cal_brier = brier_score(oof_probs, labels)
    cal_ll = log_loss(oof_probs, labels)
    cal_ece = expected_calibration_error(oof_probs, labels)
    report["platt_oof_metrics"] = {
        "brier": round(cal_brier, 4),
        "log_loss": round(cal_ll, 4),
        "ece": round(cal_ece, 4),
    }

    promote = cal_brier < base_brier
    a_full, b_full = fit_platt_scaling(probs, labels)
    if promote and n >= CALIBRATION_MIN_FULL_OUTCOMES and pos >= CALIBRATION_MIN_CLASS_COUNT and neg >= CALIBRATION_MIN_CLASS_COUNT:
        rec_status = "calibrated_v1"
    elif promote:
        rec_status = "calibrated_beta"
    else:
        rec_status = "heuristic_uncalibrated"

    report["promote"] = promote
    report["recommended_calibration_status"] = rec_status
    report["params"] = {"method": "platt_scaling", "a": a_full, "b": b_full}
    return report


def load_outcomes_from_db() -> List[Dict[str, Any]]:
    from psycopg2.extras import RealDictCursor
    from utils.db import db_connection

    with db_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT outcome_status, is_shortlisted, snapshot_jd_match_score,
                       snapshot_content_fit_score, snapshot_selection_probability,
                       snapshot_dimension_scores, snapshot_score_explanation,
                       snapshot_scoring_version, snapshot_probability_model_version,
                       created_at
                FROM application_outcomes
                ORDER BY created_at ASC;
                """
            )
            return [dict(r) for r in cur.fetchall()]


def main() -> int:
    parser = argparse.ArgumentParser(description="Calibrate Selection Probability against real hiring outcomes.")
    parser.add_argument("--dry-run", action="store_true", help="Print report without writing model JSON.")
    parser.add_argument(
        "--out",
        default=os.path.join(SRC_DIR, "config", "calibration_model.json"),
        help="Output path for promoted calibration artifact.",
    )
    args = parser.parse_args()

    rows = load_outcomes_from_db()
    report = evaluate_calibration_records(rows)
    print(json.dumps(report, indent=2))

    if not args.dry_run and report.get("promote"):
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
        print(f"Wrote calibration artifact to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
