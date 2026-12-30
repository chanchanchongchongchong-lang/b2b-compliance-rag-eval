#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compute human-vs-LLM-Judge agreement, Cohen's kappa, 95% Wilson CI, Fisher exact p,
and paired McNemar exact p for b2b-compliance-rag-eval."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Dict, List, Tuple


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> Tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)
    return (max(0.0, center - half), min(1.0, center + half))


def exact_mcnemar_p(b: int, c: int) -> float:
    """Two-sided exact binomial McNemar p-value for discordant pairs (b improved, c regressed)."""
    n = b + c
    if n == 0:
        return 1.0
    m = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, m + 1)) / (2 ** n)
    return min(1.0, 2.0 * tail)


def exact_fisher_two_sided(a: int, b: int, c: int, d: int) -> float:
    """Two-sided Fisher's exact test for 2x2 table [[a, b], [c, d]]."""
    row1 = a + b
    row2 = c + d
    col1 = a + c
    total = row1 + row2

    def hypergeom(x: int) -> float:
        return (math.comb(col1, x) * math.comb(total - col1, row1 - x)) / math.comb(total, row1)

    p_obs = hypergeom(a)
    lo = max(0, row1 - (total - col1))
    hi = min(row1, col1)
    p_val = sum(hypergeom(x) for x in range(lo, hi + 1) if hypergeom(x) <= p_obs + 1e-12)
    return min(1.0, p_val)


def cohens_kappa(tp: int, fp: int, fn: int, tn: int) -> Tuple[float, float]:
    n = tp + fp + fn + tn
    if n == 0:
        return (0.0, 0.0)
    po = (tp + tn) / n
    p_yes_j = (tp + fp) / n
    p_yes_h = (tp + fn) / n
    p_no_j = (fn + tn) / n
    p_no_h = (fp + tn) / n
    pe = p_yes_j * p_yes_h + p_no_j * p_no_h
    kappa = 1.0 if abs(1.0 - pe) < 1e-12 else (po - pe) / (1.0 - pe)
    return (po, kappa)


def main() -> int:
    parser = argparse.ArgumentParser(description="Compute human calibration & paired stats")
    parser.add_argument("--scoresheet", required=True, help="Filled 20Q CSV scoresheet")
    parser.add_argument("--baseline", default="eval/runs/baseline_raw.jsonl")
    parser.add_argument("--after", default="eval/runs/after_raw.jsonl")
    parser.add_argument("--out-json", default="eval_reports/calibration_stats.json")
    args = parser.parse_args()

    base_rows = {r["id"]: r for r in (json.loads(ln) for ln in Path(args.baseline).read_text(encoding="utf-8").splitlines() if ln.strip())}
    after_rows = {r["id"]: r for r in (json.loads(ln) for ln in Path(args.after).read_text(encoding="utf-8").splitlines() if ln.strip())}

    n_total = len(after_rows)
    base_pass = sum(1 for r in base_rows.values() if r.get("final_verdict") == "PASS")
    after_pass = sum(1 for r in after_rows.values() if r.get("final_verdict") == "PASS")
    b_improved = sum(1 for cid in after_rows if base_rows[cid].get("final_verdict") != "PASS" and after_rows[cid].get("final_verdict") == "PASS")
    c_regressed = sum(1 for cid in after_rows if base_rows[cid].get("final_verdict") == "PASS" and after_rows[cid].get("final_verdict") != "PASS")

    base_ci = wilson_ci(base_pass, n_total)
    after_ci = wilson_ci(after_pass, n_total)
    fisher_p = exact_fisher_two_sided(base_pass, n_total - base_pass, after_pass, n_total - after_pass)
    mcnemar_p = exact_mcnemar_p(b_improved, c_regressed)

    tp = fp = fn = tn = 0
    disagreements: List[Dict[str, str]] = []
    with Path(args.scoresheet).open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            cid = row["case_id"].strip()
            raw_h = row["human_verdict_1_pass_0_fail"].strip().upper()
            if raw_h in {"1", "PASS", "P", "Y", "YES"}:
                h_pass = True
            elif raw_h in {"0", "FAIL", "F", "N", "NO"}:
                h_pass = False
            else:
                raise SystemExit(f"ERROR: Unscored row {cid} -> {raw_h!r}")
            j_pass = after_rows[cid].get("final_verdict") == "PASS"
            if j_pass and h_pass:
                tp += 1
            elif j_pass and not h_pass:
                fp += 1
                disagreements.append({"case_id": cid, "judge": "PASS", "human": "FAIL", "notes": row.get("human_notes", "")})
            elif not j_pass and h_pass:
                fn += 1
                disagreements.append({"case_id": cid, "judge": "FAIL", "human": "PASS", "notes": row.get("human_notes", "")})
            else:
                tn += 1

    po, kappa = cohens_kappa(tp, fp, fn, tn)
    summary = {
        "n_total": n_total,
        "baseline_pass": base_pass,
        "baseline_wilson_95": [round(base_ci[0], 4), round(base_ci[1], 4)],
        "after_pass": after_pass,
        "after_wilson_95": [round(after_ci[0], 4), round(after_ci[1], 4)],
        "paired_improved_b": b_improved,
        "paired_regressed_c": c_regressed,
        "fisher_exact_two_sided_p": round(fisher_p, 4),
        "mcnemar_exact_two_sided_p": round(mcnemar_p, 4),
        "human_sample_n": tp + fp + fn + tn,
        "confusion_judge_vs_human": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "raw_agreement": round(po, 4),
        "cohens_kappa": round(kappa, 4),
        "disagreements": disagreements,
    }
    Path(args.out_json).write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
