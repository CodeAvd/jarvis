from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .schemas import EvalTaskSpec


def examples_dir() -> Path:
    return Path(__file__).resolve().parent / "examples"


@lru_cache(maxsize=1)
def load_prompt(name: str) -> str:
    return (examples_dir() / name).read_text(encoding="utf-8")


def load_tasks(filename: str) -> list[EvalTaskSpec]:
    payload = json.loads((examples_dir() / filename).read_text(encoding="utf-8"))
    return [EvalTaskSpec.model_validate(item) for item in payload]


def load_sample_tasks() -> list[EvalTaskSpec]:
    return load_tasks("sample_tasks.json")


def load_live_tasks() -> list[EvalTaskSpec]:
    return load_tasks("live_tasks.json")


def load_task_by_id(task_id: str, *, include_live: bool = True) -> EvalTaskSpec:
    catalogs = [load_sample_tasks()]
    if include_live:
        catalogs.append(load_live_tasks())
    for catalog in catalogs:
        for task in catalog:
            if task.task_id == task_id:
                return task
    raise KeyError(f"Unknown rebench task id: {task_id}")
