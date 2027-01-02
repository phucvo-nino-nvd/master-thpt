"""Pytest bootstrap helpers shared across the repository tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    # Keep imports stable regardless of how pytest is launched locally.
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def database_paths(tmp_path, monkeypatch):
    from history import db as history_db
    from roles.learner import db as learner_db

    monkeypatch.setattr(history_db, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(learner_db, "DB_PATH", tmp_path / "learner.db")
