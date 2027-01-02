"""Check the local API and its mounted files without invoking a provider."""

from http.client import HTTPConnection
from pathlib import Path

import os


def check_history(root: Path) -> None:
    if (root / ".restore-in-progress").exists():
        raise OSError(f"Unfinished restore. Check recovery files in {root / '.restore-rescue'}")
    history = root / "history/history.db"
    # A fresh checkout has no history directory. Never silently replace a
    # missing or truncated file in an existing one with an empty database.
    if history.parent.exists() and (not history.is_file() or not history.stat().st_size):
        raise OSError(f"Cannot open missing or empty history: {history}")


def check_storage(root: Path) -> None:
    check_history(root)
    for name in ("item_bank.jsonl", "learner/learner.db", "knowledge_graph/knowledge_graph.json"):
        path = root / name
        if not path.is_file() or not path.stat().st_size or not os.access(path, os.R_OK):
            raise OSError(f"Missing, empty or unreadable: {path}")

    # A clean install creates history on first use. WAL and bank updates need writable directories.
    for name in ("history/history.db", "learner/learner.db", "item_bank.jsonl"):
        path = root / name
        directory = path.parent if path.parent.exists() else root
        if not directory.is_dir() or not os.access(directory, os.W_OK | os.X_OK):
            raise OSError(f"Cannot write in {directory}")
        if path.exists() and (not path.is_file() or not os.access(path, os.R_OK | os.W_OK)):
            raise OSError(f"Cannot read or update {path}")


if __name__ == "__main__":
    check_storage(Path(__file__).resolve().parents[2] / "artifacts")
    api = HTTPConnection("127.0.0.1", 8000, timeout=3)
    api.request("GET", "/docs")
    if api.getresponse().status != 200:
        raise SystemExit("API did not return 200 for /docs")
