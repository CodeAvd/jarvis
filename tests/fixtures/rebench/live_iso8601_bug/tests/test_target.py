from __future__ import annotations

from datetime import datetime, timezone

from app.iso8601_parser import parse_iso8601


def test_parse_zulu_timestamp_returns_utc_datetime() -> None:
    parsed = parse_iso8601("2025-01-02T03:04:05Z")

    assert parsed == datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
