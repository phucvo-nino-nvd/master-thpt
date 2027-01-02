from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from secrets import choice
from sqlite3 import Connection, Row
from statistics import fmean
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid.utils import b64urlencode

import json
import requests

from history.db import begin_write, get_connection, push_key
from history.main import local_day, runs_of, streak_days
from roles.learner.db import attach_to
from roles.learner.mastery import update_mastery
from roles.learner.service import ERROR_CONFIDENCE_THRESHOLD, knowledge_of, passed, quest_groups
from roles.tagger.main import node_names, save_tags
from roles.teacher.rubric import score_on_ten
from .schema import Account, AccountSettings, AccountUpdate, ActivityDay, ClassRequest, DailyTask


VIETNAM = ZoneInfo("Asia/Ho_Chi_Minh")
XP_PER_CORRECT = 4
XP_PER_CUP = 10
XP_PER_EXAM = 20
XP_PER_COMBO = 30
SECONDS_PER_QUESTION = 90
COMBO_TARGET = 3
ERROR_PHRASES = {
    "wrong_concept": "dùng nhầm khái niệm",
    "wrong_formula": "nhớ sai công thức",
    "wrong_condition": "bỏ sót điều kiện",
    "wrong_setup": "đặt sai hướng làm",
    "algebra_error": "biến đổi sai",
    "calculation_error": "tính toán sai",
    "misread_question": "đọc nhầm đề",
    "reasoning_error": "lập luận chưa chặt",
    "final_value_error": "sai ở bước kết luận",
    "format_error": "ghi đáp án sai định dạng",
}


def cups_of(user_id: str) -> int:
    path, _ = quest_groups()
    stage_ids = {stage["id"] for stage in path}
    runs = [run for run in runs_of(user_id=user_id) if run["mode"] == "checkpoint" and run["exam_id"] in stage_ids]
    knowledge = knowledge_of(sorted({answer["question_id"] for run in runs for answer in run["answers"]}))

    return len({run["exam_id"] for run in runs if passed(run["answers"], knowledge)})


def profile_of(user_id: str) -> AccountUpdate:
    with get_connection() as conn:
        row = conn.execute("SELECT data FROM account_profile WHERE user_id = ?", (user_id,)).fetchone()

    return AccountUpdate.model_validate_json(row["data"]) if row else AccountUpdate()


def settings_of(user_id: str) -> AccountSettings:
    return profile_of(user_id).settings


def combo_days(answers) -> dict[str, int]:
    best: dict[str, int] = {}
    run: dict[str, int] = {}

    for answer in answers:
        day = answer["day"]
        run[day] = run.get(day, 0) + 1 if answer["correct"] else 0
        best[day] = max(best.get(day, 0), run[day])

    return best


def account_of(user_id: str, plan: Literal["free", "pro"] = "free") -> Account:
    if not user_id:
        raise ValueError("Missing account owner")

    answered = """(
        (json_type(q.student_answer) = 'text' AND TRIM(json_extract(q.student_answer, '$')) != '')
        OR (json_type(q.student_answer) = 'array' AND json_array_length(q.student_answer) > 0)
    )"""

    with get_connection() as conn:
        begin_write(conn, user_id)
        conn.execute("INSERT OR IGNORE INTO account_profile (user_id) VALUES (?)", (user_id,))
        profile = conn.execute("SELECT data, created_at FROM account_profile WHERE user_id = ?", (user_id,)).fetchone()
        settings = AccountUpdate.model_validate_json(profile["data"])
        zone = ZoneInfo(settings.settings.timezone)
        today = datetime.now(zone).date()
        joined = conn.execute("SELECT MIN(created_at) FROM history WHERE user_id = ?", (user_id,)).fetchone()[0]
        rows = conn.execute(
            f"""
            SELECT q.answered_at, q.correct
            FROM history_question q
            JOIN history h ON h.id = q.history_id
            WHERE h.user_id = ? AND {answered}
            ORDER BY q.answered_at, q.rowid
            """,
            (user_id,),
        ).fetchall()
        exams = conn.execute(
            f"""
            SELECT COUNT(DISTINCT h.exam_id)
            FROM history h
            WHERE h.user_id = ? AND h.mode = 'exam'
              AND EXISTS (SELECT 1 FROM history_question q WHERE q.history_id = h.id)
              AND NOT EXISTS (SELECT 1 FROM history_question q WHERE q.history_id = h.id AND NOT {answered})
            """,
            (user_id,),
        ).fetchone()[0]

    answers = [
        {"day": day.isoformat(), "correct": row["correct"]} for row in rows
        if (day := local_day(row["answered_at"], zone)) <= today
    ]
    learned = Counter(answer["day"] for answer in answers)
    kept_today = today.isoformat() in learned

    monday = today - timedelta(days=today.weekday())
    today_correct = sum(row["correct"] for row in answers if row["day"] == today.isoformat())
    joined_at = min(profile["created_at"], joined) if joined else profile["created_at"]
    daily_target = round(settings.settings.minutes * 60 / SECONDS_PER_QUESTION)
    combos = combo_days(answers)
    xp = (
        sum(row["correct"] for row in answers) * XP_PER_CORRECT
        + cups_of(user_id) * XP_PER_CUP
        + exams * XP_PER_EXAM
        + sum(best >= COMBO_TARGET for best in combos.values()) * XP_PER_COMBO
    )

    return Account(
        **settings.model_dump(),
        plan=plan,
        joined_at=joined_at.replace(" ", "T") + "Z",
        xp=xp,
        streak=streak_days(set(learned), today),
        kept_today=kept_today,
        week=[(monday + timedelta(days=i)).isoformat() in learned for i in range(7)],
        daily=[
            DailyTask(
                id="insight",
                title=f"Trả lời đúng {daily_target} câu · +{daily_target * XP_PER_CORRECT} XP",
                current=min(daily_target, today_correct),
                target=daily_target,
            ),
            DailyTask(
                id="combo",
                title=f"Trả lời đúng {COMBO_TARGET} câu liên tiếp · +{XP_PER_COMBO} XP",
                current=min(COMBO_TARGET, combos.get(today.isoformat(), 0)),
                target=COMBO_TARGET,
            ),
        ],
        activity=[ActivityDay(date=day, count=count) for day, count in learned.items()],
    )


def save_account(user_id: str, request: AccountUpdate) -> None:
    if not user_id:
        raise ValueError("Missing account owner")

    patch = request.model_dump(exclude_unset=True)
    with get_connection() as conn:
        begin_write(conn, user_id)
        conn.execute("INSERT OR IGNORE INTO account_profile (user_id) VALUES (?)", (user_id,))
        row = conn.execute("SELECT data FROM account_profile WHERE user_id = ?", (user_id,)).fetchone()
        current = json.loads(row["data"])
        if "role" in patch and patch["role"] != current.get("role", "student"):
            if current or conn.execute("SELECT 1 FROM history WHERE user_id = ? LIMIT 1", (user_id,)).fetchone():
                raise PermissionError("Tài khoản đã có vai trò. Hãy đăng nhập bằng tài khoản phù hợp.")
        if "settings" in patch:
            patch["settings"] = {**current.get("settings", {}), **patch["settings"]}
        merged = AccountUpdate.model_validate({**current, **patch})
        conn.execute("UPDATE account_profile SET data = ? WHERE user_id = ?", (merged.model_dump_json(), user_id))


def classes_of(user_id: str, profile: AccountUpdate) -> list[dict]:
    with get_connection() as conn:
        conn.execute("BEGIN")
        if profile.role == "student":
            rows = conn.execute("""
                SELECT c.id, c.name, c.grade,
                       COALESCE(NULLIF(json_extract(p.data, '$.name'), ''), c.teacher_name) AS teacher_name
                FROM classes c JOIN account_profile p ON p.user_id = c.teacher_id
                JOIN class_members m ON m.class_id = c.id
                WHERE m.student_id = ? ORDER BY m.rowid DESC
            """, (user_id,))
            return with_assignments(conn, {row["id"]: dict(row) for row in rows}, user_id)

        rows = conn.execute(
            "SELECT id, name, grade, teacher_name, invite_code FROM classes WHERE teacher_id = ? ORDER BY rowid DESC",
            (user_id,),
        )
        classes = {row["id"]: {**row, "teacher_name": profile.name or row["teacher_name"], "students": []} for row in rows}
        members = conn.execute(
            """
            SELECT m.class_id, m.id, COALESCE(NULLIF(json_extract(p.data, '$.name'), ''), m.student_name) AS name
            FROM class_members m
            JOIN account_profile p ON p.user_id = m.student_id
            JOIN classes c ON c.id = m.class_id
            WHERE c.teacher_id = ? ORDER BY m.rowid DESC
            """,
            (user_id,),
        )
        for row in members:
            classes[row["class_id"]]["students"].append({"id": row["id"], "name": row["name"]})
        return with_assignments(conn, classes)


def assignment_summary(row: Row, *, teacher: bool) -> dict:
    summary = {key: row[key] for key in ("id", "title", "duration", "count")}
    if row["deadline"] is not None:
        summary["deadline"] = row["deadline"]
    if teacher and row["member_ids"] is not None:
        summary["member_ids"] = json.loads(row["member_ids"])
    return summary


def with_assignments(conn: Connection, classes: dict[str, dict], student_id: str | None = None) -> list[dict]:
    rows = conn.execute(
        """
        WITH completed AS (
            SELECT h.exam_id, h.id AS history_id,
                   ROW_NUMBER() OVER (PARTITION BY h.exam_id ORDER BY h.created_at DESC, h.rowid DESC) AS latest
            FROM history h
            JOIN class_assignments w ON w.id = h.exam_id
            JOIN history_question q ON q.history_id = h.id
            WHERE :student IS NOT NULL AND h.user_id = :student AND h.mode = 'exam'
            GROUP BY h.id HAVING COUNT(*) = w.count
        )
        SELECT a.class_id, a.id, a.title, a.duration, a.count, a.member_ids, a.deadline, completed.history_id
        FROM class_assignments a
        LEFT JOIN completed ON completed.exam_id = a.id AND completed.latest = 1
        WHERE a.class_id IN (SELECT value FROM json_each(:classes))
          AND (:student IS NULL OR EXISTS (
              SELECT 1 FROM assignment_members WHERE assignment_id = a.id AND student_id = :student
          ))
        ORDER BY a.rowid DESC
        """,
        {"classes": json.dumps(list(classes)), "student": student_id},
    )
    for row in rows:
        summary = assignment_summary(row, teacher=student_id is None)
        if row["history_id"]:
            summary["submitted"] = True
            summary["history_id"] = row["history_id"]
        classes[row["class_id"]].setdefault("assignments", []).append(summary)
    return list(classes.values())


def push_public_key() -> str:
    return b64urlencode(push_key().public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))


def save_subscription(user_id: str, endpoint: str) -> None:
    with get_connection() as conn:
        begin_write(conn, user_id)
        conn.execute("INSERT OR IGNORE INTO account_profile (user_id) VALUES (?)", (user_id,))
        count = conn.execute(
            "SELECT COUNT(*) FROM push_subscription WHERE user_id = ? AND endpoint != ?", (user_id, endpoint)
        ).fetchone()[0]
        if count >= 10:
            raise ValueError("Mỗi tài khoản chỉ nhận thông báo trên tối đa 10 thiết bị.")
        conn.execute("DELETE FROM push_subscription WHERE endpoint = ? AND user_id != ?", (endpoint, user_id))
        conn.execute("INSERT OR IGNORE INTO push_subscription (user_id, endpoint) VALUES (?, ?)", (user_id, endpoint))


def remove_subscription(user_id: str, endpoint: str) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM push_subscription WHERE user_id = ? AND endpoint = ?", (user_id, endpoint))


def remind_assignments(grading: dict[str, str]) -> None:
    pending = defaultdict(dict)
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT s.id, s.user_id, s.endpoint, a.id AS assignment, a.deadline
            FROM push_subscription s JOIN account_profile p ON p.user_id = s.user_id
            JOIN assignment_members m ON m.student_id = s.user_id
            JOIN class_assignments a ON a.id = m.assignment_id
            LEFT JOIN push_delivery d ON d.subscription_id = s.id AND d.assignment_id = a.id
            WHERE d.subscription_id IS NULL
              AND COALESCE(json_extract(p.data, '$.role'), 'student') = 'student'
              AND COALESCE(json_extract(p.data, '$.settings.remind'), 1)
              AND julianday(a.deadline) > julianday(:now) AND julianday(a.deadline) <= julianday(:now, '+1 hour')
              AND NOT EXISTS (
                  SELECT 1 FROM history h JOIN history_question q ON q.history_id = h.id
                  WHERE h.user_id = s.user_id AND h.exam_id = a.id AND h.mode = 'exam'
                  GROUP BY h.id HAVING COUNT(*) = a.count
              )
            """,
            {"now": datetime.now(timezone.utc).isoformat()},
        )
        for row in rows:
            if grading.get(row["user_id"]) != row["assignment"]:
                pending[row["id"], row["endpoint"]][row["assignment"]] = datetime.fromisoformat(row["deadline"])

    if not pending:
        return
    key = push_key()
    for (device, endpoint), assignments in pending.items():
        ttl = int((min(assignments.values()) - datetime.now(timezone.utc)).total_seconds())
        if ttl <= 0:
            continue
        headers = key.sign({"aud": f"https://{urlsplit(endpoint).hostname}", "sub": "https://masterthpt.pages.dev"})
        headers["TTL"] = str(ttl)
        try:
            response = requests.post(endpoint, data=b"", headers=headers, allow_redirects=False, timeout=5)
        except requests.RequestException:
            continue
        with get_connection() as conn:
            if response.status_code in (404, 410):
                conn.execute("DELETE FROM push_subscription WHERE id = ?", (device,))
            elif 200 <= response.status_code < 300:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO push_delivery
                    SELECT s.id, a.id FROM push_subscription s CROSS JOIN class_assignments a
                    WHERE s.id = ? AND a.id IN (SELECT value FROM json_each(?))
                    """, (device, json.dumps(list(assignments))),
                )


def valid_members(conn: Connection, class_id: str, member_ids: list[str] | None) -> bool:
    if member_ids is None:
        return True
    count = conn.execute(
        "SELECT COUNT(*) FROM class_members WHERE class_id = ? AND id IN (SELECT value FROM json_each(?))",
        (class_id, json.dumps(member_ids)),
    ).fetchone()[0]
    return count == len(member_ids) > 0


def class_grade(user_id: str, class_id: str, member_ids: list[str] | None = None) -> int | None:
    with get_connection() as conn:
        row = conn.execute("SELECT grade FROM classes WHERE id = ? AND teacher_id = ?", (class_id, user_id)).fetchone()
        if row and not valid_members(conn, class_id, member_ids):
            raise ValueError("Danh sách học sinh bị trùng hoặc có em không thuộc lớp.")
    return row["grade"] if row else None


def class_scores(
    conn: Connection, class_id: str, *, assignment_id: str | None = None,
    start: datetime | None = None, end: datetime | None = None,
):
    rows = conn.execute(
        """
        SELECT m.id, h.id AS history_id, h.exam_id, h.created_at,
               SUM(q.score) AS earned, SUM(q.max_score) AS maximum
        FROM class_assignments a
        JOIN history h ON h.exam_id = a.id AND h.mode = 'exam'
        JOIN assignment_members m ON m.assignment_id = a.id AND m.student_id = h.user_id
        JOIN history_question q ON q.history_id = h.id
        WHERE a.class_id = :class_id AND (:assignment IS NULL OR a.id = :assignment)
          AND (:first IS NULL OR (h.created_at >= datetime(:first) AND h.created_at < datetime(:last)))
        GROUP BY h.id HAVING COUNT(*) = a.count
        ORDER BY h.created_at, h.rowid
        """,
        {
            "class_id": class_id, "assignment": assignment_id,
            "first": start.isoformat() if start else None, "last": end.isoformat() if end else None,
        },
    )
    for row in rows:
        score = score_on_ten(row["earned"], row["maximum"]) if row["maximum"] else round(row["earned"], 2)
        yield row, score


def assignment_results(user_id: str, class_id: str, assignment_id: str, grading: set[str]) -> dict | None:
    with get_connection() as conn:
        conn.execute("BEGIN")
        work = conn.execute(
            """
            SELECT 1 FROM class_assignments a JOIN classes c ON c.id = a.class_id
            WHERE c.teacher_id = ? AND c.id = ? AND a.id = ?
            """,
            (user_id, class_id, assignment_id),
        ).fetchone()
        if not work:
            return None
        scores = {row["id"]: score for row, score in class_scores(conn, class_id, assignment_id=assignment_id)}
        members = conn.execute(
            """
            SELECT m.id, m.student_id, COALESCE(NULLIF(json_extract(p.data, '$.name'), ''), m.student_name) AS name
            FROM assignment_members m JOIN account_profile p ON p.user_id = m.student_id
            WHERE m.assignment_id = ? ORDER BY m.position DESC
            """,
            (assignment_id,),
        )
        students = []
        for member in members:
            active = member["student_id"] in grading
            score = None if active else scores.get(member["id"])
            status = "grading" if active else "graded" if score is not None else "missing"
            students.append({"id": member["id"], "name": member["name"], "status": status, "score": score})

    marks = [s["score"] for s in students if s["score"] is not None]
    pending = sum(s["status"] == "grading" for s in students)
    submitted = len(marks) + pending
    return {
        "total": len(students), "submitted": submitted, "grading": pending,
        "graded": len(marks), "missing": len(students) - submitted,
        "average": round(fmean(marks), 2) if marks else None, "students": students,
    }


def topic_evidence(conn: Connection, attempts: dict[tuple[str, str], str]) -> tuple[dict, list[dict]]:
    by_history = {history_id: pair for pair, history_id in attempts.items()}
    rows = conn.execute(
        """
        SELECT q.history_id, q.question_id, q.correct, q.error_type, q.error_confidence,
               (SELECT json_group_array(knowledge_id) FROM learner.question_knowledge
                WHERE question_id = q.question_id) AS tags
        FROM json_each(?) run
        JOIN history_question q ON q.history_id = run.value
        WHERE (
            (json_type(q.student_answer) = 'text' AND json_array_length(q.part_correct) = 0
             AND trim(json_extract(q.student_answer, '$'), ' ,' || char(9, 10, 13)) != '')
            OR (json_array_length(q.student_answer) > 0
                AND json_array_length(q.student_answer) = json_array_length(q.part_correct)
                AND NOT EXISTS (SELECT 1 FROM json_each(q.student_answer) WHERE type NOT IN ('true', 'false')))
          )
        ORDER BY run.key DESC
        """,
        (json.dumps(list(by_history)),),
    )
    evidence = defaultdict(dict)
    errors = {}
    labels = {**ERROR_PHRASES, "other": "Lỗi khác", "unknown": "Chưa xác định nguyên nhân"}
    for row in rows:
        member, assignment = by_history[row["history_id"]]
        tags = json.loads(row["tags"])
        for tag in tags:
            entry = evidence[tag].setdefault(member, {"wrong": 0, "total": 0, "assignments": []})
            entry["total"] += 1
            if not row["correct"]:
                entry["wrong"] += 1
                if assignment not in entry["assignments"]:
                    entry["assignments"].append(assignment)
        if not row["correct"]:
            kind = row["error_type"]
            if kind not in labels or (row["error_confidence"] or 0) < ERROR_CONFIDENCE_THRESHOLD:
                kind = "unknown"
            question = errors.setdefault((assignment, row["question_id"]), {"topic_ids": tags, "groups": defaultdict(list)})
            question["groups"][kind].append(member)

    cases = []
    for item in conn.execute(
        """
        SELECT a.id, q.key + 1 AS number, json_extract(q.value, '$.id') AS question_id
        FROM class_assignments a, json_each(a.items) q
        WHERE a.id IN (SELECT value FROM json_each(?))
        ORDER BY a.rowid DESC, q.key
        """,
        (json.dumps(list({assignment for assignment, _ in errors})),),
    ):
        question = errors.get((item["id"], item["question_id"]))
        if question:
            cases.append({
                "assignment_id": item["id"], "number": item["number"], "topic_ids": question["topic_ids"],
                "groups": [
                    {"error_type": kind, "name": labels[kind].capitalize(), "ids": ids}
                    for kind, ids in question["groups"].items()
                ],
            })
    return evidence, cases


def class_mastery(conn: Connection, class_id: str, start: datetime, end: datetime) -> dict:
    first = start.astimezone(VIETNAM).strftime("%G-W%V")
    last = (end - timedelta(seconds=1)).astimezone(VIETNAM).strftime("%G-W%V")
    rows = conn.execute(
        """
        SELECT m.id, h.week, h.knowledge_id, h.mastery
        FROM class_members m JOIN learner.mastery_history h
          ON h.class_id = m.class_id AND h.user_id = m.student_id
        WHERE m.class_id = ? AND h.week BETWEEN ? AND ? ORDER BY h.week
        """,
        (class_id, first if start.tzinfo == VIETNAM else "", last),
    )
    if start.tzinfo == VIETNAM:
        return {(r["week"], r["id"], r["knowledge_id"]): r["mastery"] for r in rows}

    states = {}
    for row in rows:
        key = row["id"], row["knowledge_id"]
        if row["week"] < first:
            states[key] = row["mastery"]
        else:
            states.setdefault(key, None)
    baseline = datetime.combine(date.fromisoformat(first), time.min, VIETNAM)
    answers = conn.execute(
        """
        SELECT m.id, k.knowledge_id, h.created_at, q.correct
        FROM class_assignments a
        JOIN history h ON h.exam_id = a.id AND h.mode = 'exam'
        JOIN assignment_members m ON m.assignment_id = a.id AND m.student_id = h.user_id
        JOIN history_question q ON q.history_id = h.id
        JOIN learner.question_knowledge k ON k.question_id = q.question_id
        WHERE a.class_id = ? AND h.created_at >= datetime(?) AND h.created_at < datetime(?)
        ORDER BY h.created_at, h.rowid, q.rowid
        """, (class_id, baseline.isoformat(), end.isoformat()),
    )
    snapshots = {}
    for row in answers:
        key = row["id"], row["knowledge_id"]
        if key in states:
            states[key] = update_mastery(states[key], correct=row["correct"])
            day = local_day(row["created_at"], start.tzinfo)
            if day >= start.date():
                snapshots[day.strftime("%G-W%V"), *key] = states[key]
    return snapshots


def class_dashboard(
    user_id: str, class_id: str, monday: date | None, zone: ZoneInfo = VIETNAM, *, grading: dict[str, str] | None = None,
) -> dict | None:
    if monday is None:
        today = datetime.now(zone).date()
        monday = today - timedelta(days=today.weekday())
    dates = [monday - timedelta(weeks=i) for i in reversed(range(6))]
    start = datetime.combine(dates[0], time.min, zone)
    end = datetime.combine(monday + timedelta(weeks=1), time.min, zone)
    weeks = [day.strftime("%G-W%V") for day in dates]
    scores = defaultdict(dict)
    attempts = {}
    levels = defaultdict(lambda: defaultdict(list))
    topics = defaultdict(list)

    with get_connection() as conn:
        attach_to(conn)
        conn.execute("BEGIN")
        if not conn.execute("SELECT 1 FROM classes WHERE id = ? AND teacher_id = ?", (class_id, user_id)).fetchone():
            return None
        for row, score in class_scores(conn, class_id, start=start, end=end):
            week = local_day(row["created_at"], zone).strftime("%G-W%V")
            pair = (row["id"], row["exam_id"])
            scores[week][pair] = score
            if week == weeks[-1]:
                attempts[pair] = row["history_id"]
        evidence, errors = topic_evidence(conn, attempts)

        missing = defaultdict(list)
        for row in conn.execute(
            """
            SELECT m.id, m.student_id, a.id AS assignment_id
            FROM class_assignments a JOIN assignment_members m ON m.assignment_id = a.id
            WHERE a.class_id = :class_id AND (m.student_id, a.id) NOT IN (
                SELECT h.user_id, h.exam_id
                FROM history h JOIN class_assignments w ON w.id = h.exam_id
                JOIN history_question q ON q.history_id = h.id
                WHERE w.class_id = :class_id AND h.mode = 'exam'
                GROUP BY h.id HAVING COUNT(*) = w.count
            )
            ORDER BY a.rowid DESC
            """, {"class_id": class_id},
        ):
            if not grading or grading.get(row["student_id"]) != row["assignment_id"]:
                missing[row["id"]].append(row["assignment_id"])

        for (week, member, topic), mastery in class_mastery(conn, class_id, start, end).items():
            levels[week][member].append(mastery)
            if week == weeks[-1]:
                topics[topic].append(mastery)

    weekly = []
    for week, day in zip(weeks, dates):
        marks = scores[week].values()
        skills = levels[week].values()
        weekly.append({
            "week": week, "date": day.isoformat(), "graded": len(marks),
            "score": round(fmean(marks), 2) if marks else None,
            "mastery": round(100 * fmean(map(fmean, skills))) if skills else None,
        })

    marks_by_student = defaultdict(list)
    for (member, _), score in scores[weeks[-1]].items():
        marks_by_student[member].append(score)
    skills_by_student = levels[weeks[-1]]
    names = node_names()
    summaries = []
    for key in sorted(topics.keys() | evidence.keys()):
        values = topics[key]
        answers = evidence[key]
        summaries.append({
            "id": key, "name": names.get(key, key), "count": len(values),
            "mastery": round(100 * fmean(values)) if values else None,
            "answered": len(answers),
            "mistakes": {member: entry for member, entry in answers.items() if entry["wrong"]},
        })
    summaries.sort(key=lambda t: (-len(t["mistakes"]), t["mastery"] is None, t["mastery"]))
    return {
        "class_id": class_id, "weekly": weekly, "topics": summaries, "error_groups": errors,
        "missing_assignments": missing,
        "students": {
            member: {
                "score": round(fmean(marks_by_student[member]), 2) if member in marks_by_student else None,
                "mastery": round(100 * fmean(skills_by_student[member])) if member in skills_by_student else None,
            }
            for member in marks_by_student.keys() | skills_by_student.keys()
        },
    }


def save_assignment(
    user_id: str, class_id: str, assignment_id: str, title: str, duration: int, items: list[dict],
    tags: dict[str, list[str]], member_ids: list[str] | None = None, deadline: str | None = None,
) -> dict | None:
    params = {
        "assignment": assignment_id, "class_id": class_id, "teacher": user_id,
        "title": title, "duration": duration, "count": len(items), "items": json.dumps(items, ensure_ascii=False),
        "members": json.dumps(member_ids) if member_ids is not None else None, "deadline": deadline,
    }
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not valid_members(conn, class_id, member_ids):
            return None
        inserted = conn.execute(
            """
            INSERT INTO class_assignments (id, class_id, title, duration, count, items, member_ids, deadline)
            SELECT :assignment, id, :title, :duration, :count, :items, :members, :deadline FROM classes
            WHERE id = :class_id AND teacher_id = :teacher
              AND (:deadline IS NULL OR julianday(:deadline) > julianday('now'))
            RETURNING id, title, duration, count, member_ids, deadline
            """,
            params,
        ).fetchone()
        if not inserted:
            return None
        save_tags(tags)
        return assignment_summary(inserted, teacher=True)


def assignment_of(user_id: str, assignment_id: str, *, review: bool = False, preview: bool = False) -> dict | None:
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT a.id, a.class_id, a.title, a.duration, c.grade, a.items, a.deadline, c.teacher_id = :user AS owner
            FROM class_assignments a JOIN classes c ON c.id = a.class_id
            WHERE a.id = :assignment AND (
                (:preview AND c.teacher_id = :user)
                OR EXISTS (SELECT 1 FROM assignment_members WHERE assignment_id = a.id AND student_id = :user)
                OR (:review AND EXISTS (
                    SELECT 1 FROM history h
                    WHERE h.exam_id = a.id AND h.user_id = :user AND h.mode = 'exam'
                    AND a.count = (
                        SELECT COUNT(*) FROM json_each(a.items) item
                        JOIN history_question q ON q.history_id = h.id AND q.question_id = json_extract(item.value, '$.id')
                    )
                ))
            )
            """,
            {"assignment": assignment_id, "user": user_id, "preview": preview, "review": review},
        ).fetchone()
        return {**row, "items": json.loads(row["items"])} if row else None


def new_invite_code(conn: Connection) -> str:
    while True:
        code = "".join(choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
        if not conn.execute("SELECT 1 FROM classes WHERE invite_code = ?", (code,)).fetchone():
            return code


def create_class(user_id: str, request: ClassRequest) -> dict:
    name = " ".join(request.name.split())
    class_id = str(uuid4())
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        code = new_invite_code(conn)
        conn.execute(
            "INSERT INTO classes (id, teacher_id, teacher_name, name, name_key, grade, invite_code) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (class_id, user_id, request.teacher_name, name, name.casefold(), request.grade, code),
        )
        return {**request.model_dump(), "name": name, "id": class_id, "invite_code": code, "students": []}


def rotate_invite(user_id: str, class_id: str) -> str | None:
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        code = new_invite_code(conn)
        changed = conn.execute(
            "UPDATE classes SET invite_code = ? WHERE id = ? AND teacher_id = ?", (code, class_id, user_id)
        )
        return code if changed.rowcount else None


def invited_class(user_id: str, code: str, student_name: str | None = None) -> dict | None:
    with get_connection() as conn:
        if student_name is not None:
            begin_write(conn, user_id)
        row = conn.execute(
            """
            SELECT c.id, c.name, c.grade,
                   COALESCE(NULLIF(json_extract(p.data, '$.name'), ''), c.teacher_name) AS teacher_name
            FROM classes c JOIN account_profile p ON p.user_id = c.teacher_id
            WHERE c.invite_code = ?
            """,
            (code.upper(),),
        ).fetchone()
        if not row:
            return None
        if student_name is None:
            joined = conn.execute(
                "SELECT 1 FROM class_members WHERE class_id = ? AND student_id = ?", (row["id"], user_id)
            ).fetchone()
            return {**row, "joined": bool(joined)}

        student = conn.execute(
            """
            INSERT INTO account_profile (user_id, data) VALUES (?, '{"role":"student"}')
            ON CONFLICT(user_id) DO UPDATE SET data = json_set(data, '$.role', 'student')
            WHERE COALESCE(json_extract(data, '$.role'), 'student') = 'student'
            """,
            (user_id,),
        )
        if not student.rowcount:
            return None
        conn.execute(
            """
            INSERT INTO class_members (id, class_id, student_id, student_name) VALUES (?, ?, ?, ?)
            ON CONFLICT(class_id, student_id) DO NOTHING
            """,
            (str(uuid4()), row["id"], user_id, student_name),
        )
        return dict(row)


def remove_class_member(user_id: str, class_id: str, member_id: str) -> bool:
    with get_connection() as conn:
        if member_id == "me":
            removed = conn.execute("DELETE FROM class_members WHERE class_id = ? AND student_id = ?", (class_id, user_id))
        else:
            removed = conn.execute(
                """
                DELETE FROM class_members WHERE id = ? AND class_id = ?
                AND class_id IN (SELECT id FROM classes WHERE teacher_id = ?)
                """,
                (member_id, class_id, user_id),
            )
        return bool(removed.rowcount)
