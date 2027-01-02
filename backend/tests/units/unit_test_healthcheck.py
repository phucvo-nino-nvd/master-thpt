import os

import pytest

from scripts.healthcheck import check_storage


@pytest.fixture
def artifacts(tmp_path):
    for name in ("item_bank.jsonl", "learner/learner.db", "knowledge_graph/knowledge_graph.json"):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"fixture")
    return tmp_path


def test_health_does_not_initialize_history(artifacts):
    check_storage(artifacts)
    assert not (artifacts / "history").exists()


@pytest.mark.parametrize("empty", [False, True])
def test_an_existing_history_directory_requires_a_database(artifacts, empty):
    (artifacts / "history").mkdir()
    if empty:
        (artifacts / "history/history.db").touch()
    with pytest.raises(OSError, match="missing or empty history"):
        check_storage(artifacts)


@pytest.mark.parametrize("name", ["item_bank.jsonl", "learner/learner.db", "knowledge_graph/knowledge_graph.json"])
def test_empty_or_missing_file_is_unhealthy(artifacts, name):
    path = artifacts / name
    path.write_bytes(b"")
    with pytest.raises(OSError, match="empty"):
        check_storage(artifacts)
    path.unlink()
    with pytest.raises(OSError, match="Missing"):
        check_storage(artifacts)


@pytest.mark.parametrize("name", [".", "history", "learner", "history/history.db", "learner/learner.db", "item_bank.jsonl"])
def test_read_only_storage_is_unhealthy(artifacts, monkeypatch, name):
    (artifacts / "history").mkdir()
    (artifacts / "history/history.db").write_bytes(b"fixture")
    monkeypatch.setattr(os, "access", lambda path, mode: path != artifacts / name or not mode & os.W_OK)
    with pytest.raises(OSError, match="Cannot"):
        check_storage(artifacts)
