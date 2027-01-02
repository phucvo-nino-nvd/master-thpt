from __future__ import annotations

from contextlib import closing
from functools import cache
from pathlib import Path
from secrets import token_bytes
from threading import Lock
from py_vapid import Vapid

import sqlite3


DELETED_ACCOUNT = "account deleted"
ROOT_DIR = Path(__file__).resolve().parents[2]
DB_PATH = ROOT_DIR / "artifacts" / "history" / "history.db"
init_lock = Lock()


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")

    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with init_lock, closing(get_connection()) as conn, conn:
        conn.execute("PRAGMA journal_mode=WAL")
        queue = {row["name"] for row in conn.execute("PRAGMA table_info(crawl_queue)")}
        if queue and "user_id" not in queue:
            conn.execute("DROP TABLE crawl_queue")

        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS account_profile (
                user_id TEXT PRIMARY KEY,
                data TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS deleted_user (
                user_id TEXT PRIMARY KEY
            );

            CREATE TABLE IF NOT EXISTS classes (
                id TEXT PRIMARY KEY,
                teacher_id TEXT NOT NULL REFERENCES account_profile(user_id) ON DELETE CASCADE,
                teacher_name TEXT NOT NULL,
                name TEXT NOT NULL,
                name_key TEXT NOT NULL,
                grade INTEGER NOT NULL CHECK (grade IN (10, 11, 12)),
                invite_code TEXT NOT NULL UNIQUE,
                UNIQUE (teacher_id, grade, name_key)
            );

            CREATE TABLE IF NOT EXISTS class_members (
                id TEXT PRIMARY KEY,
                class_id TEXT NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
                student_id TEXT NOT NULL REFERENCES account_profile(user_id) ON DELETE CASCADE,
                student_name TEXT NOT NULL,
                joined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (class_id, student_id)
            );

            CREATE INDEX IF NOT EXISTS class_members_student ON class_members(student_id);

            CREATE TABLE IF NOT EXISTS class_assignments (
                id TEXT PRIMARY KEY,
                class_id TEXT NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                duration INTEGER NOT NULL CHECK (duration > 0),
                count INTEGER NOT NULL CHECK (count > 0),
                items TEXT NOT NULL,
                member_ids TEXT,
                deadline TEXT
            );

            CREATE INDEX IF NOT EXISTS class_assignments_class ON class_assignments(class_id);

            CREATE TABLE IF NOT EXISTS push_key (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                secret BLOB NOT NULL
            );

            CREATE TABLE IF NOT EXISTS push_subscription (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL REFERENCES account_profile(user_id) ON DELETE CASCADE,
                endpoint TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS push_delivery (
                subscription_id INTEGER NOT NULL REFERENCES push_subscription(id) ON DELETE CASCADE,
                assignment_id TEXT NOT NULL REFERENCES class_assignments(id) ON DELETE CASCADE,
                PRIMARY KEY (subscription_id, assignment_id)
            );

            CREATE TABLE IF NOT EXISTS history (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL DEFAULT '',
                exam_id TEXT NOT NULL,
                mode TEXT NOT NULL,
                duration_seconds INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                outcome TEXT,

                CHECK (mode IN ('exam', 'practice', 'placement', 'checkpoint', 'obstacle', 'review', 'skip'))
            );

            CREATE TABLE IF NOT EXISTS history_question (
                history_id TEXT NOT NULL REFERENCES history(id) ON DELETE CASCADE,
                question_id TEXT NOT NULL,
                student_answer TEXT NOT NULL,
                correct INTEGER NOT NULL,
                part_correct TEXT NOT NULL DEFAULT '[]',
                score REAL NOT NULL,
                max_score REAL,
                feedback TEXT NOT NULL,
                error_type TEXT,
                error_confidence REAL,
                grading_trace TEXT,
                answered_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                PRIMARY KEY (history_id, question_id),
                CHECK (correct IN (0, 1))
            );

            CREATE TABLE IF NOT EXISTS history_stock (
                history_id TEXT NOT NULL REFERENCES history(id) ON DELETE CASCADE,
                knowledge_id TEXT NOT NULL,
                PRIMARY KEY (history_id, knowledge_id)
            );

            CREATE TABLE IF NOT EXISTS chat_feedback_key (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                secret BLOB NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_feedback (
                user_id TEXT NOT NULL,
                reply_id TEXT NOT NULL,
                question_id TEXT NOT NULL,
                prompt TEXT NOT NULL,
                response TEXT NOT NULL,
                model TEXT NOT NULL,
                rating TEXT NOT NULL CHECK (rating IN ('up', 'down')),
                reasons TEXT NOT NULL,
                details TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                PRIMARY KEY (user_id, reply_id)
            );

            CREATE TABLE IF NOT EXISTS crawl_queue (
                user_id TEXT NOT NULL,
                url TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                score REAL NOT NULL DEFAULT 0.0,
                concept TEXT NOT NULL DEFAULT '',
                grade INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                PRIMARY KEY (user_id, url)
            );
            """
        )

        conn.execute("BEGIN IMMEDIATE")
        if "max_score" not in {row["name"] for row in conn.execute("PRAGMA table_info(history_question)")}:
            conn.execute("ALTER TABLE history_question ADD COLUMN max_score REAL")
        if "outcome" not in {row["name"] for row in conn.execute("PRAGMA table_info(history)")}:
            conn.execute("ALTER TABLE history ADD COLUMN outcome TEXT")
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(class_assignments)")}
        if "member_ids" not in columns:
            conn.execute("ALTER TABLE class_assignments ADD COLUMN member_ids TEXT")
        if "deadline" not in columns:
            conn.execute("ALTER TABLE class_assignments ADD COLUMN deadline TEXT")
        conn.execute("""
            CREATE VIEW IF NOT EXISTS assignment_members AS
            SELECT a.id AS assignment_id, m.id, m.student_id, m.student_name, m.rowid AS position
            FROM class_assignments a JOIN class_members m ON m.class_id = a.class_id
            WHERE a.member_ids IS NULL OR m.id IN (SELECT value FROM json_each(a.member_ids))
        """)

        # These inserts can be triggered by requests authenticated before deletion,
        # including profile reads and class joins. Check inside the write itself.
        for table in ("account_profile", "history", "chat_feedback", "crawl_queue"):
            action = "IGNORE" if table == "crawl_queue" else f"ABORT, '{DELETED_ACCOUNT}'"
            conn.execute(f"""
                CREATE TRIGGER IF NOT EXISTS block_deleted_{table}
                BEFORE INSERT ON {table}
                WHEN EXISTS (SELECT 1 FROM deleted_user WHERE user_id = NEW.user_id)
                BEGIN SELECT RAISE({action}); END
            """)


def user_deleted(user_id: str) -> bool:
    init_db()
    with get_connection() as conn:
        return conn.execute("SELECT 1 FROM deleted_user WHERE user_id = ?", (user_id,)).fetchone() is not None


def push_key() -> Vapid:
    with get_connection() as conn:
        row = conn.execute("SELECT secret FROM push_key WHERE id = 1").fetchone()
        if not row:
            key = Vapid()
            key.generate_keys()
            conn.execute("INSERT OR IGNORE INTO push_key VALUES (1, ?)", (key.private_pem(),))
            row = conn.execute("SELECT secret FROM push_key WHERE id = 1").fetchone()
        return Vapid.from_pem(row["secret"])


@cache
def feedback_key() -> bytes:
    with get_connection() as conn:
        conn.execute("INSERT OR IGNORE INTO chat_feedback_key VALUES (1, ?)", (token_bytes(32),))
        return conn.execute("SELECT secret FROM chat_feedback_key WHERE id = 1").fetchone()[0]
