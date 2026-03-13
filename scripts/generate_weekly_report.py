#!/usr/bin/env python3
"""Generate weekly markdown report from experiment logs."""

from __future__ import annotations

import csv
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THUMBNAILS_DIR = ROOT / "thumbnails"
REPORTS_DIR = ROOT / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)


def parse_ts(value: str):
    if not value:
        return None
    value = value.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def load_rows() -> list[dict]:
    rows: list[dict] = []
    for csv_path in THUMBNAILS_DIR.glob("*/ab_results/ab_experiment_log_v1.csv"):
        with csv_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row.get("experiment_id"):
                    row["_source"] = str(csv_path)
                    rows.append(row)
    return rows


def to_float(row: dict, key: str):
    raw = row.get(key, "")
    if raw is None or raw == "":
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def main() -> int:
    rows = load_rows()
    now = datetime.now(timezone.utc)
    week_start = now - timedelta(days=7)

    week_rows = []
    for row in rows:
        end_ts = parse_ts(row.get("end_ts", ""))
        if end_ts and end_ts >= week_start:
            week_rows.append(row)

    winners = Counter(row.get("winner", "unknown") for row in week_rows)
    decisions = Counter(row.get("decision_reason", "unknown") for row in week_rows)

    ctr_values = [to_float(r, "ctr_48h") for r in week_rows]
    ctr_values = [v for v in ctr_values if v is not None]
    avg_ctr = sum(ctr_values) / len(ctr_values) if ctr_values else None

    out = REPORTS_DIR / "weekly_thumbnail_report.md"
    with out.open("w", encoding="utf-8") as f:
        f.write("# Weekly Thumbnail Report\n\n")
        f.write(f"Generated at: {now.isoformat()}\n\n")
        f.write(f"Experiments completed last 7 days: **{len(week_rows)}**\n\n")

        if avg_ctr is not None:
            f.write(f"Average CTR_48h (last 7 days): **{avg_ctr:.4f}**\n\n")

        f.write("## Winner distribution\n\n")
        if winners:
            for winner, count in winners.items():
                f.write(f"- {winner}: {count}\n")
        else:
            f.write("- No completed experiments\n")

        f.write("\n## Decision distribution\n\n")
        if decisions:
            for decision, count in decisions.items():
                f.write(f"- {decision}: {count}\n")
        else:
            f.write("- No decisions logged\n")

        f.write("\n## Completed experiments\n\n")
        if week_rows:
            f.write("| experiment_id | video_id | winner | watch_time_share | ctr_48h | retention_30s | decision_reason |\n")
            f.write("|---|---|---|---|---|---|---|\n")
            for row in week_rows:
                f.write(
                    "| {experiment_id} | {video_id} | {winner} | {watch_time_share} | {ctr_48h} | {retention_30s} | {decision_reason} |\n".format(
                        experiment_id=row.get("experiment_id", ""),
                        video_id=row.get("video_id", ""),
                        winner=row.get("winner", ""),
                        watch_time_share=row.get("watch_time_share", ""),
                        ctr_48h=row.get("ctr_48h", ""),
                        retention_30s=row.get("retention_30s", ""),
                        decision_reason=row.get("decision_reason", ""),
                    )
                )
        else:
            f.write("No experiments found for the last 7 days.\n")

    print(f"Saved report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
