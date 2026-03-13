from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.iso8601_parser import parse_iso8601


def test_parse_explicit_offset_stays_intact() -> None:
    parsed = parse_iso8601("2025-01-02T03:04:05+02:30")

    assert parsed.utcoffset() == timedelta(hours=2, minutes=30)


def test_parse_date_only_defaults_to_midnight_utc() -> None:
    parsed = parse_iso8601("2025-01-02")

    assert parsed == datetime(2025, 1, 2, 0, 0, 0, tzinfo=timezone.utc)
