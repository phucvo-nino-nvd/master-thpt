from __future__ import annotations

from collections.abc import Iterable
from contextlib import closing, nullcontext
from datetime import date, datetime, timedelta, timezone
from dotenv import load_dotenv
from sqlite3 import Connection, Row
from uuid import uuid4
from zoneinfo import ZoneInfo

import json
import os
import re

from roles.crawler.schema import CrawledDoc, CrawlerRequest, CrawlerResponse
from roles.learner.db import attach_to as attach_learner_db
from roles.learner.service import delete_knowledge_rows
from common.schema import Evaluation
from knowledge.bank.main import Item, bank_rows
from roles.teacher.rubric import MAX_POINTS, maximum_score, score_on_ten
from roles.teacher.schema import ChatFeedback
from .db import get_connection, init_db
from .schema import HistoryCreated, HistoryDetail, HistoryItem, HistoryQuestion, Mode


load_dotenv()

REVIEW_DAYS = int(os.getenv("REVIEW_INTERVAL_DAYS", "7"))
MISTAKE_RE = re.compile(r"nhầm|quên|bỏ sót|chưa xét|thiếu", re.IGNORECASE)
STUDENT_RE = re.compile(r"^(?:bạn|em)\s+(?:đã\s+)?", re.IGNORECASE)
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")

SUMMARY_SQL = """
SELECT
    history.id,
    history.exam_id,
    history.mode,
    history.duration_seconds,
    history.created_at,
    COALESCE(SUM(history_question.score), 0.0) AS total_score,
    COALESCE(SUM(history_question.max_score), 0.0) AS maximum_score,
    json_group_array(CASE WHEN history_question.max_score IS NULL THEN history_question.question_id END) AS legacy_ids,
    COALESCE(SUM(history_question.correct), 0) AS correct_count,
    COUNT(history_question.question_id) AS total_questions
FROM history
LEFT JOIN history_question ON history_question.history_id = history.id
"""


def encode(value: str | list[bool | None]) -> str:
    return json.dumps(value, ensure_ascii=False)


def legacy_maximums(rows: list[Row]) -> dict[str, float]:
    ids = {qid for row in rows for qid in json.loads(row["legacy_ids"]) if qid}
    if not ids:
        return {}
    return {
        item["id"]: maximum_score(Item.model_validate(item))
        for item in bank_rows()
        if item["id"] in ids and item.get("type") in MAX_POINTS
    }


def item_of(row: Row, legacy: dict[str, float]) -> HistoryItem:
    ids = [qid for qid in json.loads(row["legacy_ids"]) if qid]
    maximum = row["maximum_score"] + sum(legacy.get(qid, 0.0) for qid in ids)
    # Keep old results intact if a removed question has no recoverable rubric.
    total = score_on_ten(row["total_score"], maximum) if all(qid in legacy for qid in ids) else round(row["total_score"], 2)
    return HistoryItem(
        history_id=row["id"],
        exam_id=row["exam_id"],
        mode=row["mode"],
        total_score=total,
        correct_count=row["correct_count"],
        total_questions=row["total_questions"],
        duration_seconds=row["duration_seconds"],
        # SQLite stores UTC without a suffix, which browsers would read as local time.
        created_at=row["created_at"].replace(" ", "T") + "Z",
    )


def question_of(row: Row) -> HistoryQuestion:
    return HistoryQuestion(
        question_id=row["question_id"],
        student_answer=json.loads(row["student_answer"]),
        evaluation=Evaluation(
            score=row["score"],
            correct=bool(row["correct"]),
            part_correct=json.loads(row["part_correct"]),
            feedback=row["feedback"],
        ),
    )


def start_history(
    exam_id: str,
    mode: Mode = "practice",
    duration_seconds: int | None = None,
    *,
    user_id: str | None = None,
    history_id: str | None = None,
    answers: Iterable[tuple[str, str | list[bool | None], Evaluation, float]] = (),
    outcome: str | None = None,
    connection: Connection | None = None,
) -> HistoryCreated:
    if connection is None:
        init_db()

    history_id = history_id or str(uuid4())

    with nullcontext(connection) if connection is not None else get_connection() as conn:
        conn.execute(
            """
            INSERT INTO history (id, user_id, exam_id, mode, duration_seconds, outcome)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (history_id, user_id or "", exam_id, mode, duration_seconds, outcome),
        )
        for question_id, answer, evaluation, maximum in answers:
            save_answer(history_id, question_id, answer, evaluation, max_score=maximum, connection=conn)

    return HistoryCreated(history_id=history_id)


def save_answer(
    history_id: str,
    question_id: str,
    student_answer: str | list[bool | None],
    evaluation: Evaluation,
    *,
    max_score: float | None = None,
    connection: Connection | None = None,
) -> None:
    with nullcontext(connection) if connection is not None else get_connection() as conn:
        conn.execute(
            """
            INSERT INTO history_question (
                history_id,
                question_id,
                student_answer,
                correct,
                part_correct,
                score,
                max_score,
                feedback
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(history_id, question_id) DO UPDATE SET
                student_answer = excluded.student_answer,
                correct = excluded.correct,
                part_correct = excluded.part_correct,
                score = excluded.score,
                max_score = COALESCE(excluded.max_score, history_question.max_score),
                feedback = excluded.feedback,
                answered_at = CURRENT_TIMESTAMP
            """,
            (
                history_id,
                question_id,
                encode(student_answer),
                int(evaluation.correct),
                encode(evaluation.part_correct),
                evaluation.score,
                max_score,
                evaluation.feedback,
            ),
        )


def list_history(*, user_id: str | None = None) -> list[HistoryItem]:
    with get_connection() as conn:
        query = SUMMARY_SQL + "GROUP BY history.id ORDER BY history.created_at DESC"
        params: tuple[str, ...] = ()
        if user_id:
            query = (
                SUMMARY_SQL
                + "WHERE history.user_id = ? GROUP BY history.id ORDER BY history.created_at DESC"
            )
            params = (user_id,)

        rows = conn.execute(query, params).fetchall()

    legacy = legacy_maximums(rows)
    return [item_of(row, legacy) for row in rows]


def get_history(
    history_id: str,
    *,
    user_id: str | None = None,
    connection: Connection | None = None,
) -> HistoryDetail | None:
    if connection is None:
        init_db()

    with nullcontext(connection) if connection is not None else get_connection() as conn:
        query = SUMMARY_SQL + "WHERE history.id = ? GROUP BY history.id"
        params: tuple[str, ...] = (history_id,)
        if user_id:
            query = SUMMARY_SQL + "WHERE history.id = ? AND history.user_id = ? GROUP BY history.id"
            params = (history_id, user_id)

        row = conn.execute(query, params).fetchone()

        if row is None:
            return None

        answers = conn.execute(
            """
            SELECT question_id, student_answer, correct, part_correct, score, feedback
            FROM history_question
            WHERE history_id = ?
            ORDER BY answered_at, rowid
            """,
            (history_id,),
        ).fetchall()

    return HistoryDetail(
        **item_of(row, legacy_maximums([row])).model_dump(),
        questions=[question_of(answer) for answer in answers],
    )


def attempted_exam_ids(*, user_id: str | None = None) -> set[str]:
    with get_connection() as conn:
        query = "SELECT DISTINCT exam_id FROM history"
        params: tuple[str, ...] = ()
        if user_id:
            query += " WHERE user_id = ?"
            params = (user_id,)

        rows = conn.execute(query, params).fetchall()

    return {row["exam_id"] for row in rows}


def attempted_question_ids(*, user_id: str) -> set[str]:
    """A fresh exercise excludes incorrect and older attempts too."""
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT DISTINCT question_id FROM history_question
               JOIN history ON history.id = history_question.history_id
               WHERE history.user_id = ?""",
            (user_id,),
        )
        return {row["question_id"] for row in rows}


def solved_question_ids(*, user_id: str | None = None) -> set[str]:
    with get_connection() as conn:
        query = """
            SELECT question_id
            FROM history_question
            JOIN history ON history.id = history_question.history_id
            WHERE correct = 1
        """
        params: tuple[str, ...] = ()
        if user_id:
            query += " AND history.user_id = ?"
            params = (user_id,)
        query += " GROUP BY question_id HAVING MAX(answered_at) > datetime('now', ?)"
        rows = conn.execute(query, (*params, f"-{REVIEW_DAYS} days")).fetchall()

    return {row["question_id"] for row in rows}


def runs_of(*, user_id: str | None = None) -> list[dict]:
    with get_connection() as conn:
        query = """
            SELECT
                history.id,
                history.mode,
                history.exam_id,
                history.outcome,
                history_question.question_id,
                history_question.correct,
                history_question.answered_at
            FROM history
            LEFT JOIN history_question ON history_question.history_id = history.id
        """
        params: tuple[str, ...] = ()
        if user_id:
            query += " WHERE history.user_id = ?"
            params = (user_id,)
        query += " ORDER BY history.created_at, history.rowid, history_question.answered_at"
        rows = conn.execute(query, params).fetchall()

    runs: dict[str, dict] = {}

    for row in rows:
        run = runs.setdefault(
            row["id"],
            {"mode": row["mode"], "exam_id": row["exam_id"], "outcome": row["outcome"], "answers": []},
        )

        if row["question_id"] is not None:
            run["answers"].append({
                "question_id": row["question_id"],
                "correct": row["correct"],
                "answered_at": row["answered_at"],
            })

    return list(runs.values())


def local_day(timestamp: str, zone: ZoneInfo) -> date:
    return datetime.fromisoformat(timestamp).replace(tzinfo=timezone.utc).astimezone(zone).date()


def streak_days(days: set[str], today: date) -> int:
    cursor = today if today.isoformat() in days else today - timedelta(days=1)
    count = 0
    while cursor.isoformat() in days:
        count += 1
        cursor -= timedelta(days=1)
    return count


def streak(*, user_id: str | None = None, zone: ZoneInfo | None = None) -> int:
    zone = zone or ZoneInfo("Asia/Ho_Chi_Minh")
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT q.answered_at
            FROM history_question q JOIN history h ON h.id = q.history_id
            WHERE (:user IS NULL OR h.user_id = :user)
              AND ((json_type(q.student_answer) = 'text' AND TRIM(json_extract(q.student_answer, '$')) != '')
                OR (json_type(q.student_answer) = 'array' AND json_array_length(q.student_answer) > 0))
            """,
            {"user": user_id},
        )
        days = {local_day(row["answered_at"], zone).isoformat() for row in rows}
    return streak_days(days, datetime.now(zone).date())


def batches_of(rows: list[Row]) -> list[CrawlerResponse]:
    batches: dict[tuple[str, int], CrawlerResponse] = {}

    for row in rows:
        batch = batches.setdefault(
            (row["concept"], row["grade"]),
            CrawlerResponse(
                request=CrawlerRequest(grade=row["grade"], concept=row["concept"]),
                query="",
                docs=[],
                missing=0,
            ),
        )

        batch.docs.append(
            CrawledDoc(url=row["url"], title=row["title"], score=row["score"])
        )

    return list(batches.values())


def queue_docs(crawled: CrawlerResponse, user_id: str) -> None:
    with get_connection() as conn:
        conn.executemany(
            """
            INSERT INTO crawl_queue (user_id, url, title, score, concept, grade)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, url) DO NOTHING
            """,
            [
                (user_id, doc.url, doc.title, doc.score, crawled.request.concept, crawled.request.grade)
                for doc in crawled.docs
            ],
        )


def queued_docs(user_id: str) -> list[CrawlerResponse]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT url, title, score, concept, grade
            FROM crawl_queue
            WHERE user_id = ?
            ORDER BY created_at, rowid
            """,
            (user_id,),
        ).fetchall()

    return batches_of(rows)


def drop_doc(url: str, user_id: str) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            DELETE FROM crawl_queue
            WHERE user_id = ? AND url = ?
            """,
            (user_id, url),
        )


def take_doc(url: str, user_id: str) -> list[CrawlerResponse]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            DELETE FROM crawl_queue
            WHERE user_id = ? AND url = ?
            RETURNING url, title, score, concept, grade
            """,
            (user_id, url),
        ).fetchall()

    return batches_of(rows)


def get_answer(
    history_id: str,
    question_id: str,
    *,
    user_id: str | None = None,
    connection: Connection | None = None,
) -> HistoryQuestion | None:
    if connection is None:
        init_db()

    with nullcontext(connection) if connection is not None else get_connection() as conn:
        query = """
            SELECT question_id, student_answer, correct, part_correct, score, feedback
            FROM history_question
            JOIN history ON history.id = history_question.history_id
            WHERE history_id = ? AND question_id = ?
        """
        params: tuple[str, ...] = (history_id, question_id)
        if user_id:
            query += " AND history.user_id = ?"
            params = (history_id, question_id, user_id)

        row = conn.execute(query, params).fetchone()

    return None if row is None else question_of(row)


def mistake_note(feedbacks: list[str]) -> str | None:
    for feedback in feedbacks:
        for sentence in SENTENCE_RE.split(feedback.strip()):
            student = STUDENT_RE.match(sentence)
            if student and MISTAKE_RE.search(sentence) and len(sentence) <= 160 and sentence.count("$") <= 4:
                return f"Vì lần trước em {sentence[student.end():].rstrip('.!')}."

    return None


def wrong_feedback(question_ids: list[str], *, user_id: str | None = None) -> list[str]:
    if not question_ids:
        return []

    placeholders = ", ".join("?" * len(question_ids))
    query = f"""
        SELECT history_question.feedback
        FROM history_question
        JOIN history ON history.id = history_question.history_id
        WHERE history_question.correct = 0
            AND history_question.feedback != ''
            AND history_question.question_id IN ({placeholders})
    """
    params: tuple[str, ...] = tuple(question_ids)
    if user_id:
        query += " AND history.user_id = ?"
        params += (user_id,)
    query += " ORDER BY history_question.answered_at DESC LIMIT 5"

    with get_connection() as conn:
        return [row["feedback"] for row in conn.execute(query, params).fetchall()]


def seconds_per_question(*, user_id: str | None = None) -> float | None:
    query = """
        SELECT SUM(duration_seconds) AS seconds, SUM(answered) AS answered
        FROM (
            SELECT history.duration_seconds, COUNT(history_question.question_id) AS answered
            FROM history
            JOIN history_question ON history_question.history_id = history.id
            WHERE history.duration_seconds > 0
    """
    params: tuple[str, ...] = ()
    if user_id:
        query += " AND history.user_id = ?"
        params = (user_id,)
    query += " GROUP BY history.id)"

    with get_connection() as conn:
        row = conn.execute(query, params).fetchone()

    return row["seconds"] / row["answered"] if row["answered"] else None


def save_chat_feedback(user_id: str, feedback: ChatFeedback, model: str) -> None:
    with get_connection() as conn:
        if feedback.rating is None:
            conn.execute("DELETE FROM chat_feedback WHERE user_id = ? AND reply_id = ?", (user_id, feedback.reply_id))
            return

        conn.execute(
            """
            INSERT INTO chat_feedback (user_id, reply_id, question_id, prompt, response, model, rating, reasons, details)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, reply_id) DO UPDATE SET
                rating = excluded.rating,
                reasons = excluded.reasons,
                details = excluded.details
            """,
            (user_id, feedback.reply_id, feedback.question_id, feedback.prompt, feedback.response, model,
             feedback.rating, json.dumps(feedback.reasons, ensure_ascii=False), feedback.details),
        )


def delete_user_history(user_id: str) -> None:
    init_db()

    with closing(get_connection()) as conn, conn:
        attach_learner_db(conn)
        conn.execute("BEGIN IMMEDIATE")
        # Class IDs and private question IDs disappear when the profile cascades.
        conn.execute(
            """
            DELETE FROM learner.question_knowledge WHERE question_id IN (
                SELECT json_extract(item.value, '$.id') FROM class_assignments a
                JOIN classes c ON c.id = a.class_id
                JOIN json_each(a.items) item
                WHERE c.teacher_id = ? AND json_extract(item.value, '$.id') GLOB a.id || ':*'
            )
            """,
            (user_id,),
        )
        conn.execute(
            "DELETE FROM learner.mastery_history WHERE class_id IN (SELECT id FROM classes WHERE teacher_id = ?)",
            (user_id,),
        )
        conn.execute("DELETE FROM history_question WHERE history_id IN (SELECT id FROM history WHERE user_id = ?)", (user_id,))
        conn.execute("DELETE FROM history WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM chat_feedback WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM crawl_queue WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM account_profile WHERE user_id = ?", (user_id,))
        delete_knowledge_rows(conn, user_id)
        # Clerk assigns a new ID on sign-up. Only the retired ID is needed.
        conn.execute("INSERT OR IGNORE INTO deleted_user (user_id) VALUES (?)", (user_id,))
