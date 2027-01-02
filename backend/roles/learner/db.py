from __future__ import annotations

from contextlib import closing
from pathlib import Path
from threading import Lock

import sqlite3


ROOT_DIR = Path(__file__).resolve().parents[3]
DB_PATH = ROOT_DIR / "artifacts" / "learner" / "learner.db"
init_lock = Lock()


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    return conn


def attach_to(connection: sqlite3.Connection) -> None:
    connection.execute("ATTACH DATABASE ? AS learner", (str(DB_PATH),))


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with init_lock, closing(get_connection()) as conn, conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS question_knowledge (
                question_id TEXT NOT NULL,
                knowledge_id TEXT NOT NULL,
                PRIMARY KEY (question_id, knowledge_id)
            );

            CREATE TABLE IF NOT EXISTS knowledge_state (
                user_id TEXT NOT NULL,
                knowledge_id TEXT NOT NULL,
                type TEXT NOT NULL DEFAULT 'overall',
                mastery REAL,
                attempts INTEGER NOT NULL DEFAULT 0,
                correct INTEGER NOT NULL DEFAULT 0,
                incorrect INTEGER NOT NULL DEFAULT 0,
                last_attempt_at TEXT,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                PRIMARY KEY (user_id, knowledge_id, type),
                CHECK (
                    mastery IS NULL
                    OR mastery BETWEEN 0.0 AND 1.0
                )
            );

            CREATE TABLE IF NOT EXISTS mastery_history (
                user_id TEXT NOT NULL,
                class_id TEXT NOT NULL,
                knowledge_id TEXT NOT NULL,
                week TEXT NOT NULL,
                mastery REAL NOT NULL CHECK (mastery BETWEEN 0.0 AND 1.0),
                PRIMARY KEY (user_id, class_id, knowledge_id, week)
            );

            CREATE TABLE IF NOT EXISTS error_state (
                user_id TEXT NOT NULL,
                knowledge_id TEXT NOT NULL,
                type TEXT NOT NULL,
                error_type TEXT NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                recent_count INTEGER NOT NULL DEFAULT 0,
                last_seen TEXT,

                PRIMARY KEY (user_id, knowledge_id, type, error_type),
                CHECK (count >= 0),
                CHECK (recent_count >= 0)
            );
            """
        )
