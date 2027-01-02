"""Back up or restore a stopped MASTER THPT instance. Use a separate snapshot directory."""

from contextlib import closing
from pathlib import Path

import argparse
import hashlib
import json
import shutil
import sqlite3
import tempfile


DATABASES = {"history/history.db": "history", "learner/learner.db": "question_knowledge"}
BANK = "item_bank.jsonl"
FILES = (*DATABASES, BANK)
SIDECARS = tuple(name + suffix for name in DATABASES for suffix in ("-wal", "-shm", "-journal"))


def counts(path: Path, table: str) -> dict[str, int]:
    # Only read standalone snapshots this way. A live database may need its WAL.
    with closing(sqlite3.connect(path.resolve().as_uri() + "?immutable=1", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError(f"Integrity check failed: {path}")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError(f"Foreign key check failed: {path}")
        names = db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*'")
        rows = {}
        for (name,) in names:
            quoted = name.replace('"', '""')
            rows[name] = db.execute(f'SELECT count(*) FROM "{quoted}"').fetchone()[0]
        if table not in rows:
            raise ValueError(f"Missing table {table}: {path}")
        return rows


def bank_count(path: Path) -> int:
    count = 0
    with path.open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            item = json.loads(line)
            if not isinstance(item, dict) or not item.get("id"):
                raise ValueError(f"Invalid question at line {number}")
            count += 1
    if not count:
        raise ValueError("Empty question bank")
    return count


def manifest(root: Path) -> dict:
    files = {}
    for name in FILES:
        path = root / name
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        rows = bank_count(path) if name == BANK else counts(path, DATABASES[name])
        files[name] = {"sha256": digest, "rows": rows}
    return {"version": 1, "files": files}


def backup(artifacts: Path, snapshot: Path) -> None:
    if (artifacts / ".restore-in-progress").exists():
        raise ValueError(f"Unfinished restore in {artifacts}")
    snapshot.mkdir(mode=0o700)
    try:
        for name in DATABASES:
            target = snapshot / name
            target.parent.mkdir()
            uri = (artifacts / name).resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as source, closing(sqlite3.connect(target)) as dest:
                source.backup(dest)
        shutil.copyfile(artifacts / BANK, snapshot / BANK)
        data = json.dumps(manifest(snapshot), indent=2, sort_keys=True)
        (snapshot / "manifest.json").write_text(data + "\n", encoding="utf-8")
    except BaseException:
        shutil.rmtree(snapshot)
        raise


def verify(snapshot: Path, *, installed: Path | None = None) -> None:
    root = installed or snapshot
    if any((root / name).exists() for name in SIDECARS):
        raise ValueError("Unexpected SQLite sidecar in snapshot")
    expected = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    if manifest(root) != expected:
        raise ValueError("Snapshot does not match manifest")


def restore(snapshot: Path, artifacts: Path, *, replace: bool = False) -> None:
    if snapshot.resolve() == artifacts.resolve():
        raise ValueError("Use a separate restore directory")
    marker = artifacts / ".restore-in-progress"
    if marker.exists():
        raise FileExistsError(f"Unfinished restore in {artifacts}")
    verify(snapshot)
    artifacts.mkdir(mode=0o700, exist_ok=True)
    existing = []
    for name in (*FILES, *SIDECARS):
        path = artifacts / name
        if path.parent.is_symlink() or path.is_symlink():
            raise ValueError(f"Refusing symlink: {path}")
        if path.exists():
            if not replace or not path.is_file():
                raise FileExistsError(f"Refusing to overwrite {path}")
            existing.append(path)

    with tempfile.TemporaryDirectory(dir=artifacts) as directory:
        stage = Path(directory)
        for name in (*FILES, "manifest.json"):
            target = stage / name
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(snapshot / name, target)
            target.chmod(0o600)
        verify(stage)

        # Keep originals outside the automatic cleanup of the staging directory.
        recovery = artifacts / ".restore-rescue"
        recovery.mkdir(mode=0o700)
        marker.touch(mode=0o600, exist_ok=False)
        retired = []
        installed = []
        try:
            for old in existing:
                saved = old.rename(recovery / ("old-" + old.name))
                retired.append((saved, old))
            for name in FILES:
                target = artifacts / name
                target.parent.mkdir(exist_ok=True)
                (stage / name).rename(target)
                installed.append(target)
            verify(stage, installed=artifacts)
        except BaseException as error:
            failed = []
            for target in reversed(installed):
                try:
                    target.unlink()
                except OSError:
                    failed.append(target)
            for saved, old in reversed(retired):
                try:
                    saved.rename(old)
                except OSError:
                    failed.append(old)
            if failed:
                raise OSError(
                    f"Rollback incomplete for {', '.join(map(str, failed))}. "
                    f"Keep the server stopped. Recovery files: {recovery}"
                ) from error
            recovery.rmdir()
            marker.unlink()
            raise
        shutil.rmtree(recovery)
        marker.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("backup", "verify", "restore"):
        command = commands.add_parser(action)
        command.add_argument("snapshot", type=Path)
        if action != "verify":
            command.add_argument("--artifacts", type=Path, required=True)
        if action == "restore":
            command.add_argument("--replace", action="store_true", help="Overwrite existing files and remove sidecars")
    args = parser.parse_args()
    try:
        if args.action == "backup":
            backup(args.artifacts, args.snapshot)
        elif args.action == "restore":
            restore(args.snapshot, args.artifacts, replace=args.replace)
        else:
            verify(args.snapshot)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{args.action} failed: {error}\n")
    print(f"{args.action} OK: {args.snapshot}")


if __name__ == "__main__":
    main()
