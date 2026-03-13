#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <video_id> [publish_date] [topic]"
  exit 1
fi

VIDEO_ID="$1"
PUBLISH_DATE="${2:-2026-03-05}"
TOPIC="${3:-TBD topic}"

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VIDEO_DIR="$ROOT_DIR/thumbnails/$VIDEO_ID"

mkdir -p "$VIDEO_DIR"/{brief,assets,variants,final,ab_results}

cp "$ROOT_DIR/templates/thumbnail_brief_v1.json" "$VIDEO_DIR/brief/thumbnail_brief_v1.json"
cp "$ROOT_DIR/templates/variant_manifest_v1.csv" "$VIDEO_DIR/variants/variant_manifest_v1.csv"
cp "$ROOT_DIR/templates/ab_experiment_log_v1.csv" "$VIDEO_DIR/ab_results/ab_experiment_log_v1.csv"

python3 - <<PY
import json
from pathlib import Path

brief_path = Path(r"$VIDEO_DIR/brief/thumbnail_brief_v1.json")
data = json.loads(brief_path.read_text(encoding="utf-8"))
data["video_id"] = "$VIDEO_ID"
data["publish_date"] = "$PUBLISH_DATE"
data["topic"] = "$TOPIC"
brief_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY

echo "Initialized: $VIDEO_DIR"
