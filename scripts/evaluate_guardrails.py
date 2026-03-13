#!/usr/bin/env python3
"""Evaluate A/B experiment rows against baseline guardrails."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Dict, Any


def read_baseline(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def to_float(row: dict, key: str) -> float:
    val = row.get(key, "")
    if val is None or val == "":
        raise ValueError(f"Missing value for {key}")
    return float(val)


def evaluate_row(row: dict, baseline: dict) -> dict:
    avd = to_float(row, "avd_48h")
    retention = to_float(row, "retention_30s")
    ctr = to_float(row, "ctr_48h")

    base_avd = float(baseline["avd_48h"])
    base_ret = float(baseline["retention_30s"])
    base_ctr = float(baseline["ctr_48h"])

    avd_drop = (base_avd - avd) / base_avd if base_avd else 0.0
    ret_drop = (base_ret - retention) / base_ret if base_ret else 0.0
    ctr_uplift_pp = (ctr - base_ctr) * 100.0

    max_avd_drop = float(baseline["guardrail_thresholds"]["avd_max_drop_pct"])
    max_ret_drop = float(baseline["guardrail_thresholds"]["retention30_max_drop_pct"])

    avd_ok = avd_drop <= max_avd_drop
    ret_ok = ret_drop <= max_ret_drop
    guardrails_ok = avd_ok and ret_ok

    return {
        "experiment_id": row.get("experiment_id", ""),
        "video_id": row.get("video_id", ""),
        "winner": row.get("winner", ""),
        "ctr_uplift_pp": round(ctr_uplift_pp, 3),
        "avd_drop_pct": round(avd_drop * 100.0, 3),
        "retention_drop_pct": round(ret_drop * 100.0, 3),
        "guardrails_ok": guardrails_ok,
        "decision": "winner" if guardrails_ok else "kill",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate thumbnail experiment guardrails")
    parser.add_argument("--baseline", required=True, type=Path, help="baseline_metrics_v1.json")
    parser.add_argument("--log", required=True, type=Path, help="ab_experiment_log_v1.csv")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("reports/guardrail_evaluation.csv"),
        help="output CSV report",
    )
    args = parser.parse_args()

    if not args.baseline.exists():
        print(f"ERROR: baseline not found: {args.baseline}")
        return 2
    if not args.log.exists():
        print(f"ERROR: log not found: {args.log}")
        return 2

    baseline = read_baseline(args.baseline)

    rows_out = []
    with args.log.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if not row.get("experiment_id"):
                continue
            rows_out.append(evaluate_row(row, baseline))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "experiment_id",
        "video_id",
        "winner",
        "ctr_uplift_pp",
        "avd_drop_pct",
        "retention_drop_pct",
        "guardrails_ok",
        "decision",
    ]

    with args.out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows_out)

    print(f"Saved report: {args.out}")
    for row in rows_out:
        status = "PASS" if row["guardrails_ok"] else "FAIL"
        print(
            f"{status} {row['experiment_id']} video={row['video_id']} "
            f"winner={row['winner']} ctr_uplift_pp={row['ctr_uplift_pp']} "
            f"avd_drop={row['avd_drop_pct']}% ret_drop={row['retention_drop_pct']}% "
            f"decision={row['decision']}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
