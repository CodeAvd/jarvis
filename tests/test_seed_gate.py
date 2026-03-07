from __future__ import annotations

import json

import pytest

from jarvis.scripts.seed_importer import _assert_planner_smoke_gate


def test_seed_gate_blocks_without_status(settings):
    with pytest.raises(SystemExit):
        _assert_planner_smoke_gate(settings, dry_run=False)


def test_seed_gate_allows_passed_status(settings):
    settings.planner_smoke_status_path.write_text(
        json.dumps({"passed": True, "successful_runs": 5, "required_runs": 5}),
        encoding="utf-8",
    )

    _assert_planner_smoke_gate(settings, dry_run=False)
