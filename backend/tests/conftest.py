"""Pytest bootstrap helpers shared across the repository tests."""

from __future__ import annotations

import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    # Keep imports stable regardless of how pytest is launched locally.
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def clear_deleted_users():
    from history.db import deleted_users

    yield
    deleted_users.clear()


@pytest.fixture
def database_paths(tmp_path, monkeypatch):
    from history import db as history_db
    from roles.learner import db as learner_db

    monkeypatch.setattr(history_db, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(learner_db, "DB_PATH", tmp_path / "learner.db")


@pytest.fixture
def tagged_bank(database_paths):
    from roles.learner import db

    seed = ROOT.parent / "artifacts" / "learner"
    db.init_db()
    with closing(sqlite3.connect((seed / "learner.db").as_uri() + "?mode=ro&immutable=1", uri=True)) as source:
        links = source.execute("SELECT question_id, knowledge_id FROM question_knowledge WHERE question_id NOT LIKE 'assignment:%'")
        with closing(db.get_connection()) as target, target:
            target.executemany("INSERT INTO question_knowledge VALUES (?, ?)", links)
