from contextlib import closing, ExitStack
from pathlib import Path

import hashlib
import json
import runpy
import shutil
import sqlite3
import subprocess
import sys

import pytest

from scripts import healthcheck, snapshot


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "artifacts"
    with ExitStack() as stack:
        for name, table in snapshot.DATABASES.items():
            path = root / name
            path.parent.mkdir(parents=True)
            db = stack.enter_context(closing(sqlite3.connect(path)))
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(f"CREATE TABLE {table}(id INTEGER)")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            db.execute(f"INSERT INTO {table} VALUES (42)")
            db.commit()
            # Keep this committed row exclusively in the WAL until the test ends.
            assert snapshot.counts(path, table) == {table: 0}
        (root / snapshot.BANK).write_text('{"id":"a"}\n\n{"id":"b"}\n', encoding="utf-8")
        yield root


@pytest.fixture
def saved(source, tmp_path):
    path = tmp_path / "snapshot"
    snapshot.backup(source, path)
    return path


def test_committed_wal_rows_and_bank_survive_restore(saved, tmp_path):
    dest = tmp_path / "restored"
    snapshot.restore(saved, dest)
    expected = json.loads((saved / "manifest.json").read_text())
    assert snapshot.manifest(dest) == expected
    assert expected["files"][snapshot.BANK]["rows"] == 2
    for name, table in snapshot.DATABASES.items():
        path = dest / name
        assert expected["files"][name] == {
            "rows": {table: 1},
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
        with closing(sqlite3.connect(path)) as db:
            assert db.execute(f"SELECT id FROM {table}").fetchone() == (42,)


def test_never_overwrite_backup_or_restore_in_place(saved, source):
    with pytest.raises(FileExistsError):
        snapshot.backup(source, saved)
    with pytest.raises(ValueError, match="separate"):
        snapshot.restore(saved, saved, replace=True)
    snapshot.verify(saved)


@pytest.mark.parametrize("name", [*snapshot.FILES, *snapshot.SIDECARS])
def test_existing_files_require_replace_and_no_old_sidecars_survive(saved, tmp_path, name):
    dest = tmp_path / "restored"
    existing = dest / name
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"old")
    with pytest.raises(FileExistsError):
        snapshot.restore(saved, dest)
    assert existing.read_bytes() == b"old"
    snapshot.restore(saved, dest, replace=True)
    assert not any((dest / path).exists() for path in snapshot.SIDECARS)
    assert snapshot.manifest(dest) == snapshot.manifest(saved)


@pytest.mark.parametrize("damage", ["sha256", "rows", "sidecar", "integrity"])
def test_invalid_snapshot_leaves_existing_files_alone(saved, tmp_path, damage):
    dest = tmp_path / "restored"
    dest.mkdir()
    (dest / snapshot.BANK).write_bytes(b"old")
    if damage == "sha256":
        (saved / snapshot.BANK).write_text('{"id":"a"}\n{"id":"c"}\n')
    elif damage == "rows":
        path = saved / "manifest.json"
        data = json.loads(path.read_text())
        data["files"][snapshot.BANK]["rows"] += 1
        path.write_text(json.dumps(data))
    elif damage == "sidecar":
        (saved / snapshot.SIDECARS[0]).touch()
    else:
        with closing(sqlite3.connect(saved / "history/history.db")) as db:
            # Leave an orphan page that only an integrity check will detect.
            db.execute("CREATE TABLE orphan(id INTEGER)")
            db.execute("PRAGMA writable_schema=ON")
            db.execute("DELETE FROM sqlite_schema WHERE name='orphan'")
            db.commit()
        with pytest.raises(ValueError, match="Integrity check"):
            snapshot.verify(saved)
    with pytest.raises(ValueError):
        snapshot.restore(saved, dest, replace=True)
    assert (dest / snapshot.BANK).read_bytes() == b"old"
    assert not (dest / "history").exists()


@pytest.mark.parametrize("invalid", ["", "{", "{}", "[]"])
def test_no_partial_snapshot_for_a_broken_bank(source, tmp_path, invalid):
    (source / snapshot.BANK).write_text(invalid)
    with pytest.raises(ValueError):
        snapshot.backup(source, tmp_path / "broken")
    assert not (tmp_path / "broken").exists()


def test_missing_database_is_not_created(tmp_path):
    with pytest.raises(sqlite3.Error):
        snapshot.backup(tmp_path, tmp_path / "broken")
    assert not list(tmp_path.iterdir())


def test_reject_restore_through_directory_symlink(saved, tmp_path):
    dest = tmp_path / "restored"
    dest.mkdir()
    (dest / "learner").symlink_to(saved / "learner")
    with pytest.raises(ValueError, match="symlink"):
        snapshot.restore(saved, dest, replace=True)


def test_rename_failure_rolls_back_all_files(saved, tmp_path, monkeypatch):
    dest = tmp_path / "restored"
    for name in (*snapshot.FILES, *snapshot.SIDECARS):
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"old")

    rename = Path.rename

    def fail_last_install(path, target):
        if path.name == snapshot.BANK and target == dest / snapshot.BANK:
            raise OSError("install failed")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", fail_last_install)
    with pytest.raises(OSError, match="install failed"):
        snapshot.restore(saved, dest, replace=True)
    for name in (*snapshot.FILES, *snapshot.SIDECARS):
        assert (dest / name).read_bytes() == b"old"
    assert not (dest / ".restore-in-progress").exists()


def test_failed_install_and_rollback_keep_the_only_copy_of_newer_history(saved, tmp_path, monkeypatch):
    dest = tmp_path / "active"
    history = dest / "history/history.db"
    history.parent.mkdir(parents=True)
    history.write_bytes(b"newer than snapshot")
    rename = Path.rename

    def fail_both(path, target):
        if target == history:
            raise PermissionError("cannot install or move back")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", fail_both)
    with pytest.raises(OSError, match="Rollback incomplete") as exc:
        snapshot.restore(saved, dest, replace=True)
    recovery = dest / ".restore-rescue"
    assert (dest / ".restore-in-progress").is_file()
    assert str(history) in str(exc.value) and str(recovery) in str(exc.value)
    assert recovery.stat().st_mode & 0o777 == 0o700
    assert (recovery / "old-history.db").read_bytes() == b"newer than snapshot"
    with pytest.raises(OSError, match="Unfinished restore"):
        healthcheck.check_storage(dest)
    with pytest.raises(FileExistsError):
        snapshot.restore(saved, dest, replace=True)


def test_interrupted_restore_stops_api_and_health_check(saved, tmp_path):
    root = tmp_path / "copy"
    root.mkdir()
    dest = root / "artifacts"
    snapshot.restore(saved, dest)
    backend = Path(snapshot.__file__).resolve().parents[1]
    # Terminate after the first rename, bypassing all Python cleanup.
    result = subprocess.run([sys.executable, "-c", """
import os, sys
from pathlib import Path
from scripts import snapshot
rename = Path.rename
def interrupted(path, target):
    rename(path, target)
    os._exit(17)
Path.rename = interrupted
snapshot.restore(Path(sys.argv[1]), Path(sys.argv[2]), replace=True)
""", saved, dest], cwd=backend, timeout=10)
    assert result.returncode == 17
    assert (dest / ".restore-in-progress").is_file()
    assert (dest / ".restore-rescue/old-history.db").is_file()
    with pytest.raises(OSError, match="Unfinished restore"):
        healthcheck.check_storage(dest)
    with pytest.raises(ValueError, match="Unfinished restore"):
        snapshot.backup(dest, tmp_path / "incomplete")
    api = root / "backend/api/router.py"
    api.parent.mkdir(parents=True)
    shutil.copyfile(backend / "api/router.py", api)
    with pytest.raises(OSError, match="Unfinished restore"):
        runpy.run_path(str(api), run_name="api.startup_test")
    assert not (dest / "history/history.db").exists()


def test_installed_files_are_verified_before_discarding_old_data(saved, tmp_path, monkeypatch):
    dest = tmp_path / "active"
    dest.mkdir()
    bank = dest / snapshot.BANK
    bank.write_bytes(b"original")
    rename = Path.rename

    def corrupt_install(path, target):
        result = rename(path, target)
        if target == bank and path.parent.name != ".restore-rescue":
            bank.write_text('{"id":"changed"}')
        return result

    monkeypatch.setattr(Path, "rename", corrupt_install)
    with pytest.raises(ValueError, match="manifest"):
        snapshot.restore(saved, dest, replace=True)
    assert bank.read_bytes() == b"original"
    assert not (dest / ".restore-in-progress").exists()


def test_backup_rejects_orphan_rows(source, tmp_path):
    with sqlite3.connect(source / "history/history.db") as db:
        db.execute("CREATE UNIQUE INDEX history_id ON history(id)")
        db.execute("CREATE TABLE child(parent INTEGER REFERENCES history(id))")
        db.execute("INSERT INTO child VALUES (999)")
    with pytest.raises(ValueError, match="Foreign key"):
        snapshot.backup(source, tmp_path / "inconsistent")
