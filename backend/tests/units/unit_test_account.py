from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from uuid import uuid4
import json
import re
import socket
import sqlite3
import zlib

import pytest
from fastapi.testclient import TestClient

from api import account
from api.schema import AccountUpdate
from history import db
from roles.learner import db as learner_db
from roles.learner.service import knowledge_of


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 10, 3, 5, tzinfo=timezone.utc).astimezone(tz)


@pytest.fixture
def client(database_paths, monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Network calls are forbidden")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    db.feedback_key.cache_clear()
    monkeypatch.setattr(account, "datetime", FixedClock)

    from api import router

    creds = SimpleNamespace(decoded={"sub": "user-a"})
    router.app.dependency_overrides[router.clerk_guard] = lambda: creds
    with TestClient(router.app) as http:
        yield http, creds
    router.app.dependency_overrides.clear()
    db.feedback_key.cache_clear()


def answer(user_id, history_id, question_id, when, value="A", correct=True):
    with db.get_connection() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO history (id, user_id, exam_id, mode, created_at) VALUES (?, ?, 'exam', 'exam', ?)",
            (history_id, user_id, when),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO history_question
                (history_id, question_id, student_answer, correct, score, feedback, answered_at)
            VALUES (?, ?, ?, ?, 1, '', ?)
            """,
            (history_id, question_id, json.dumps(value), correct, when),
        )


def test_database_setup_finishes_before_requests(client, monkeypatch):
    http, _ = client
    assert db.DB_PATH.is_file() and learner_db.DB_PATH.is_file()
    statements = []
    connect = sqlite3.connect

    def traced(*args, **kwargs):
        conn = connect(*args, **kwargs)
        conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(sqlite3, "connect", traced)
    with db.get_connection() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("SELECT COUNT(*) FROM history_stock").fetchone()[0] == 0
    with learner_db.get_connection() as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    account.save_account("user-a", AccountUpdate(role="teacher"))
    room = http.post("/api/classes", json={"name": "12A", "grade": 12, "teacher_name": "An"}).json()
    for path in ("/api/me", "/api/history", f"/api/classes/{room['id']}/dashboard"):
        assert http.get(path).status_code == 200
    assert not any(sql.strip().upper().startswith(("CREATE ", "ALTER ", "PRAGMA JOURNAL_MODE=")) for sql in statements)


def test_new_account_has_empty_activity_and_complete_defaults(client):
    http, _ = client
    response = http.get("/api/me")
    assert response.status_code == 200
    data = response.json()
    assert data["activity"] == []
    assert data["streak"] == data["xp"] == 0
    assert data["week"] == [False] * 7
    assert data["kept_today"] is False
    assert data["plan"] == "free"
    assert data["role"] == "student"
    assert data["settings"] == {"remind": True, "sound": True, "minutes": 20, "manual": True, "timezone": "Asia/Ho_Chi_Minh"}
    assert data["joined_at"].endswith("Z")
    assert http.get("/api/me").json()["joined_at"] == data["joined_at"]


def test_role_is_saved_once_per_owner_and_survives_profile_edits(client):
    http, creds = client
    http.get("/api/me")
    assert http.patch("/api/me", json={"role": "teacher"}).json()["role"] == "teacher"
    assert http.patch("/api/me", json={"name": "Minh Anh"}).json()["role"] == "teacher"
    assert http.patch("/api/me", json={"role": "student", "goal": 7}).status_code == 409
    profile = http.get("/api/me").json()
    assert profile["role"] == "teacher" and profile["goal"] is None
    creds.decoded = {"sub": "user-b"}
    assert http.patch("/api/me", json={"role": "student"}).json()["role"] == "student"
    assert http.patch("/api/me", json={"role": "teacher"}).status_code == 409


def test_existing_student_history_keeps_student_role(client):
    http, _ = client
    answer("user-a", "a1", "q1", "2026-10-03 01:00:00")
    assert http.patch("/api/me", json={"role": "teacher"}).status_code == 409
    assert http.get("/api/me").json()["role"] == "student"


def test_class_invite_rotation_membership_and_owner_permissions(client):
    http, creds = client
    path = "/api/classes"
    body = {"name": " 12A1 ", "grade": 12, "teacher_name": "Tên dự phòng"}
    account.save_account("user-a", AccountUpdate(role="teacher", name="Thầy An"))
    classroom = http.post(path, json=body).json()
    room = f"{path}/{classroom['id']}"
    code = classroom["invite_code"]
    preview = {key: classroom[key] for key in ("id", "name", "grade", "teacher_name")}
    assert preview["name"] == "12A1" and preview["teacher_name"] == "Thầy An"
    assert classroom["students"] == [] and len(code) == 6
    assert http.post(path, json={**body, "name": "12a1"}).status_code == 409
    assert http.post(path, json={**body, "name": "  "}).status_code == 422
    assert http.post(path, json={**body, "grade": 9}).status_code == 422
    assert http.post(path + "/preview", json={"code": code}).status_code == 403
    join = {"code": code.lower(), "student_name": "Minh Anh"}
    assert http.post(path + "/join", json=join).status_code == 403

    creds.decoded = {"sub": "student"}
    assert http.post(path, json=body).status_code == 403
    assert http.get(path).json() == []
    assert http.post(path + "/preview", json={"code": code}).json() == {**preview, "joined": False}
    assert http.get(path).json() == []
    assert http.post(room + "/invite").status_code == 403
    assert http.post(path + "/join", json={**join, "student_id": "another"}).status_code == 422
    assert http.post(path + "/join", json=join).json() == preview
    assert http.post(path + "/join", json=join).json() == preview
    assert http.get(room + "/dashboard").status_code == 403
    assert http.post(path + "/preview", json={"code": code}).json() == {**preview, "joined": True}
    assert http.get(path).json() == [preview]
    assert http.patch("/api/me", json={"role": "teacher"}).status_code == 409

    creds.decoded = {"sub": "user-a"}
    [member] = http.get(path).json()[0]["students"]
    assert member == {"id": member["id"], "name": "Minh Anh"} and member["id"] != "student"
    remove = f"{room}/members/{member['id']}"
    creds.decoded = {"sub": "user-b"}
    account.save_account("user-b", AccountUpdate(role="teacher"))
    assert http.get(path).json() == []
    assert http.post(room + "/invite").status_code == 404
    assert http.get(room + "/dashboard").status_code == 404
    assert http.delete(remove).status_code == 404
    assert http.post(path, json=body).json()["teacher_name"] == body["teacher_name"]

    creds.decoded = {"sub": "user-a"}
    new_code = http.post(room + "/invite").json()["invite_code"]
    assert new_code != code
    assert http.get(path).json() == [{**classroom, "invite_code": new_code, "students": [member]}]
    creds.decoded = {"sub": "student"}
    assert http.get(path).json() == [preview]
    assert http.delete(remove).status_code == 403
    assert http.delete(room + "/members/me").status_code == 204
    assert http.get(path).json() == []
    assert http.post(path + "/preview", json={"code": code}).status_code == 404
    assert http.post(path + "/join", json=join).status_code == 404
    account.save_account("student", AccountUpdate(name="Mai"))
    assert http.post(path + "/join", json={**join, "code": new_code}).json() == preview
    creds.decoded = {"sub": "user-a"}
    [member] = http.get(path).json()[0]["students"]
    assert member["name"] == "Mai"
    assert http.delete(f"{room}/members/{member['id']}").status_code == 204
    assert http.get(path).json()[0]["students"] == []
    creds.decoded = {}
    assert http.get(path).status_code == 401


def test_one_teacher_manages_multiple_classes_independently(client):
    http, creds = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    path = "/api/classes"
    first, second = [
        http.post(path, json={"name": name, "grade": 12, "teacher_name": "An"}).json()
        for name in ("12A1", "12A2")
    ]
    assert first["invite_code"] != second["invite_code"]
    for student, room in [("Mai", first), ("Minh", first), ("Minh", second)]:
        creds.decoded = {"sub": student}
        assert http.post(path + "/join", json={"code": room["invite_code"], "student_name": student}).status_code == 200
    creds.decoded = {"sub": "user-a"}
    rooms = {c["name"]: c for c in http.get(path).json()}
    assert {s["name"] for s in rooms["12A1"]["students"]} == {"Mai", "Minh"}
    minh = rooms["12A2"]["students"][0]["id"]
    assert http.delete(f"{path}/{first['id']}/members/{minh}").status_code == 404
    assert http.delete(f"{path}/{second['id']}/members/{minh}").status_code == 204
    assert http.post(f"{path}/{first['id']}/invite").status_code == 200
    after = {c["name"]: c for c in http.get(path).json()}
    assert after["12A1"]["students"] == rooms["12A1"]["students"]
    assert after["12A2"] == second


def test_class_dashboard_uses_latest_grades_and_class_mastery_per_vietnam_week(client):
    http, _ = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    first, second = [
        http.post("/api/classes", json={"name": name, "grade": 12, "teacher_name": "An"}).json()
        for name in ("12A1", "12A2")
    ]
    path = f"/api/classes/{first['id']}/dashboard"
    assert http.get(path + "?week=2025-W53").status_code == 422
    empty = http.get(path).json()
    assert empty["class_id"] == first["id"] and empty["students"] == {} and empty["topics"] == []
    assert empty["error_groups"] == []
    assert [row["week"] for row in empty["weekly"]] == [f"2026-W{i}" for i in range(35, 41)]
    assert all(row["score"] is row["mastery"] is None and row["graded"] == 0 for row in empty["weekly"])

    for room, sheet in [(first, "assignment:a"), (second, "assignment:b")]:
        account.invited_class("student", room["invite_code"], "Mai")
        account.save_assignment("user-a", room["id"], sheet, "Phiếu", 15, [{"id": sheet + ":1"}], {})
    members = {room["id"]: room["students"][0]["id"] for room in http.get("/api/classes").json()}
    member = members[first["id"]]
    assert http.get(path).json()["missing_assignments"] == {member: ["assignment:a"]}
    with db.get_connection() as conn:
        for run, sheet, mode, when, score in [
            ("past", "assignment:a", "exam", "2026-09-27 16:59:59", 0),
            ("first", "assignment:a", "exam", "2026-09-27 17:00:00", 0.5),
            ("retry", "assignment:a", "exam", "2026-09-28 09:00:00", 0.8),
            ("other", "assignment:b", "exam", "2026-09-29 09:00:00", 0.4),
            ("solo", "assignment:a", "practice", "2026-09-30 09:00:00", 1),
        ]:
            conn.execute(
                "INSERT INTO history (id, user_id, exam_id, mode, created_at) VALUES (?, 'student', ?, ?, ?)",
                (run, sheet, mode, when),
            )
            conn.execute("""
                INSERT INTO history_question
                    (history_id, question_id, student_answer, correct, score, max_score, feedback, answered_at)
                VALUES (?, ?, '"A"', 0, ?, 1, '', ?)
            """, (run, sheet + ":1", score, when))
    with learner_db.get_connection() as conn:
        conn.executemany("INSERT INTO mastery_history VALUES ('student', ?, 'DAO_HAM', ?, ?)", [
            (first["id"], "2026-W39", 0.2), (first["id"], "2026-W40", 0.7),
            (second["id"], "2026-W40", 0.3), ("", "2026-W40", 1),
        ])

    data = http.get(path).json()
    assert data["weekly"][-2:] == [
        {"week": "2026-W39", "date": "2026-09-21", "score": 0, "graded": 1, "mastery": 20},
        {"week": "2026-W40", "date": "2026-09-28", "score": 8, "graded": 1, "mastery": 70},
    ]
    assert data["topics"] == [{
        "id": "DAO_HAM", "name": "Đạo hàm", "mastery": 70, "count": 1, "answered": 0, "mistakes": {},
    }]
    assert data["students"] == {member: {"score": 8, "mastery": 70}}
    past = http.get(path + "?week=2026-W39").json()
    assert past["weekly"][-1] == data["weekly"][-2]
    assert past["students"] == {member: {"score": 0, "mastery": 20}}
    assert past["topics"][0]["mastery"] == 20
    other = http.get(f"/api/classes/{second['id']}/dashboard").json()
    assert other["students"] == {members[second["id"]]: {"score": 4, "mastery": 30}}
    gap = http.get(path + "?week=2026-W41").json()
    assert gap["students"] == {} and gap["topics"] == []
    assert gap["weekly"][-1] == {"week": "2026-W41", "date": "2026-10-05", "score": None, "graded": 0, "mastery": None}
    assert http.get(path + "?week=2026-W40").json() == data


def test_teacher_timezone_regroups_scores_retries_and_mastery_without_rewriting_history(client):
    from common.schema import Evaluation
    from history.main import start_history

    http, _ = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    room = http.post("/api/classes", json={"name": "12A", "teacher_name": "An", "grade": 12}).json()
    account.invited_class("student", room["invite_code"], "Mai")
    sheet = "assignment:math"
    account.save_assignment("user-a", room["id"], sheet, "Phiếu", 15, [{"id": "q"}], {"q": ["DAO_HAM"]})
    for when, correct in [
        ("2026-09-27 20:00:00", False), ("2026-09-28 06:59:59", True), ("2026-09-28 07:00:00", False),
    ]:
        result = Evaluation(correct=correct, score=float(correct), feedback="")
        run = start_history(sheet, "exam", user_id="student", answers=[("q", "A", result, 1)])
        with db.get_connection() as conn:
            conn.execute("UPDATE history SET created_at = ? WHERE id = ?", (when, run.history_id))
    with learner_db.get_connection() as conn:
        conn.executemany("INSERT INTO mastery_history VALUES ('student', ?, 'DAO_HAM', ?, ?)", [
            (room["id"], "2026-W33", 0.4), (room["id"], "2026-W40", 0.33),
        ])
    path = f"/api/classes/{room['id']}/dashboard"
    before = http.get(path).json()
    assert before["weekly"][-2]["graded"] == 0
    assert before["weekly"][-1]["mastery"] == 33
    http.patch("/api/me", json={"settings": {"timezone": "America/Los_Angeles"}})
    weeks = http.get(path).json()["weekly"]
    assert [(w["score"], w["mastery"], w["graded"]) for w in weeks[-2:]] == [(10, 44, 1), (0, 33, 1)]
    previous = http.get(path + "?week=2026-W39").json()
    assert previous["weekly"][-1] == weeks[-2]
    assert previous["topics"][0]["mistakes"] == {}
    http.patch("/api/me", json={"settings": {"timezone": "Asia/Ho_Chi_Minh"}})
    assert http.get(path).json() == before


def test_topic_evidence_counts_students_once_per_week_and_only_complete_answers(client):
    from common.schema import Evaluation
    from history.main import start_history

    http, creds = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    first, second = [
        http.post("/api/classes", json={"name": name, "grade": 12, "teacher_name": "An"}).json()
        for name in ("12A", "12B")
    ]
    for name in ("Mai", "Minh", "Nam"):
        account.invited_class(name.lower(), first["invite_code"], name)
    account.invited_class("mai", second["invite_code"], "Mai")
    room = next(c for c in http.get("/api/classes").json() if c["id"] == first["id"])
    members = {s["name"]: s["id"] for s in room["students"]}
    for room, sheet in [(first, "a"), (first, "b"), (second, "c")]:
        exam = "assignment:" + sheet
        account.save_assignment(
            "user-a", room["id"], exam, "Phiếu", 15, [{"id": "shared"}, {"id": exam + ":2"}],
            {"shared": ["DAO_HAM", "LOGARIT"], exam + ":2": ["LOGARIT"]},
        )

    def submit(user, sheet, choice, parts, when="2026-09-27 17:00:00", mode="exam"):
        exam = "assignment:" + sheet
        attempt = start_history(exam, mode, user_id=user, answers=[
            ("shared", choice, Evaluation(correct=choice == "B", score=0, feedback="private"), 1),
            (exam + ":2", parts, Evaluation(
                correct=parts == [False, False], score=0, feedback="", part_correct=[v is False for v in parts],
            ), 1),
        ])
        with db.get_connection() as conn:
            conn.execute("UPDATE history SET created_at = ? WHERE id = ?", (when, attempt.history_id))

    submit("mai", "a", "B", [False, False], "2026-09-27 16:59:59")
    submit("mai", "a", "B", [False, False])
    submit("mai", "a", "A", [False, False])
    submit("mai", "b", "A", [True, None])
    submit("minh", "a", "B", [True, False])
    submit("nam", "a", "  ", [None, None])
    submit("mai", "c", "A", [True, True])
    submit("minh", "b", "A", [True, True], mode="practice")

    path = f"/api/classes/{first['id']}/dashboard"
    data = http.get(path).json()
    assert data["weekly"][-1]["graded"] == 4
    log, derivative = data["topics"]
    assert log["id"] == "LOGARIT" and log["answered"] == 2 and log["mastery"] is None
    assert log["mistakes"] == {
        members["Mai"]: {"wrong": 2, "total": 3, "assignments": ["assignment:b", "assignment:a"]},
        members["Minh"]: {"wrong": 1, "total": 2, "assignments": ["assignment:a"]},
    }
    assert derivative["id"] == "DAO_HAM" and derivative["answered"] == 2
    assert derivative["mistakes"] == {members["Mai"]: {"wrong": 2, "total": 2, "assignments": ["assignment:b", "assignment:a"]}}
    assert [(q["assignment_id"], q["number"], q["groups"][0]["ids"]) for q in data["error_groups"]] == [
        ("assignment:b", 1, [members["Mai"]]),
        ("assignment:a", 1, [members["Mai"]]),
        ("assignment:a", 2, [members["Minh"]]),
    ]
    assert set(data["error_groups"][0]["topic_ids"]) == {"DAO_HAM", "LOGARIT"}
    assert "private" not in json.dumps(data)
    assert http.get(path).json() == data
    past = http.get(path + "?week=2026-W39").json()
    assert len(past["topics"]) == 2 and all(t["answered"] == 1 and not t["mistakes"] for t in past["topics"])
    assert past["error_groups"] == []
    creds.decoded = {"sub": "mai"}
    assert http.get(path).status_code == 403
    account.save_account("user-b", AccountUpdate(role="teacher"))
    creds.decoded = {"sub": "user-b"}
    assert http.get(path).status_code == 404


def test_class_error_groups_use_grading_and_transcript_without_changing_scores(client, monkeypatch):
    from api import router
    from common.schema import Evaluation
    from roles.learner import main as learner
    from roles.learner.schema import ErrorDiagnosis

    http, creds = client
    monkeypatch.setattr(router, "graded", {})
    classify = Mock(return_value={"diagnosis": ErrorDiagnosis(error_type="wrong_setup", confidence=0.9)})
    monkeypatch.setattr(learner, "classify", classify)
    account.save_account("user-a", AccountUpdate(role="teacher"))
    room = http.post("/api/classes", json={"name": "12A", "grade": 12, "teacher_name": "An"}).json()
    for name in ("Mai", "Nam"):
        account.invited_class(name.lower(), room["invite_code"], name)
    members = {s["name"]: s["id"] for s in http.get("/api/classes").json()[0]["students"]}
    path = f"/api/classes/{room['id']}"
    sheet = http.post(path + "/assignments", json={
        "title": "Phiếu", "duration": 15, "tags": [["DAO_HAM"]],
        "questions": [{"type": "short", "text": "Đạo hàm của x tại 1? ![Hình](hinh-1)", "answer": "1",
                       "figures": ["data:image/png;base64,iVBORw0KGgo="]}],
    }).json()
    qid = sheet["id"] + ":1"
    body = {"exam_id": sheet["id"], "answers": [{"question_id": qid, "student_answer": "0"}]}
    creds.decoded = {"sub": "mai"}
    result = http.post("/api/exams/submit", json=body).json()["result"]
    history_id = result["history_id"]
    history = http.get(f"/api/history/{history_id}").json()
    week = datetime.fromisoformat(history["created_at"]).astimezone(account.VIETNAM).strftime("%G-W%V")

    def dashboard():
        creds.decoded = {"sub": "user-a"}
        return http.get(path + "/dashboard", params={"week": week}).json()

    assert dashboard()["error_groups"][0]["groups"][0]["error_type"] == "wrong_setup"
    assert "base64" not in classify.call_args.args[0]
    creds.decoded = {"sub": "nam"}
    with monkeypatch.context() as patch:
        patch.setattr(router, "key_evaluation", lambda *args: None)
        patch.setattr(router, "grade", lambda *args, **kwargs: {
            "final_evaluations": [Evaluation(correct=False, score=0, feedback="private")],
            "error_diagnoses": [ErrorDiagnosis(error_type="wrong_formula", confidence=0.9)],
        })
        assert http.post("/api/exams/submit", json=body).status_code == 200
    before = dashboard()
    payload = {"history_id": history_id, "transcripts": [{"question_id": qid, "transcript": "private"}]}
    creds.decoded = {"sub": "nam"}
    assert http.post("/api/learner/diagnose", json=payload).status_code == 404
    for confidence, expected in [(0.1, "unknown"), (0.95, "calculation_error"), (0.95, "calculation_error")]:
        creds.decoded = {"sub": "mai"}
        diagnosis = ErrorDiagnosis(error_type="calculation_error", confidence=confidence)
        monkeypatch.setattr(router.main, "diagnose_transcript", lambda state: diagnosis)
        assert http.post("/api/learner/diagnose", json=payload).status_code == 200
        assert http.get(f"/api/history/{history_id}").json() == history
        data = dashboard()
        case, = data["error_groups"]
        assert {g["error_type"]: g["ids"] for g in case["groups"]} == {
            expected: [members["Mai"]], "wrong_formula": [members["Nam"]],
        }
        assert "private" not in json.dumps(data)
        assert data == {**before, "error_groups": [case]}
    creds.decoded = {"sub": "mai"}
    body["answers"][0]["student_answer"] = "1"
    assert http.post("/api/exams/submit", json=body).json()["result"]["total_score"] == 10
    classify.assert_called_once()
    group, = dashboard()["error_groups"][0]["groups"]
    assert group["ids"] == [members["Nam"]]


def test_keyed_assignment_diagnoses_run_after_scoring_and_preserve_transcripts(client, monkeypatch):
    from fastapi import BackgroundTasks
    from api import router
    from api.schema import SubmitRequest
    from roles.learner.schema import ErrorDiagnosis

    http, creds = client
    monkeypatch.setattr(router, "graded", {})
    account.save_account("user-a", AccountUpdate(role="teacher"))
    room = http.post("/api/classes", json={"name": "12A", "grade": 12, "teacher_name": "An"}).json()
    account.invited_class("mai", room["invite_code"], "Mai")
    questions = [{"type": "short", "text": f"{n} + 1?", "answer": str(n + 1)} for n in range(4)]
    questions += [{"type": "binary", "text": "2 là số chẵn.", "answer": "Đúng"}] * 2
    sheet = http.post(f"/api/classes/{room['id']}/assignments", json={
        "title": "Phiếu", "duration": 15, "tags": [["DAO_HAM"]] * len(questions), "questions": questions,
    }).json()
    creds.decoded = {"sub": "mai"}
    body = SubmitRequest(exam_id=sheet["id"], attempt_id=uuid4(), answers=[
        {"question_id": f"{sheet['id']}:{i}", "student_answer": value}
        for i, value in enumerate(["1", " ", "7", "8", [None], [False]], 1)
    ])
    diagnosis = ErrorDiagnosis(error_type="wrong_setup", confidence=0.9)
    classify = Mock(side_effect=[TimeoutError(), diagnosis, diagnosis])
    monkeypatch.setattr(router.main, "diagnose_answer", classify)
    tasks = BackgroundTasks()
    result = router.post_exam_submit(body, tasks, creds).result
    classify.assert_not_called()
    assert result.correct_count == 1 and "mai" not in router.main.grading
    assert router.post_exam_submit(body, tasks, creds).result == result
    task, = tasks.tasks
    before = http.get(f"/api/history/{result.history_id}").json()
    with db.get_connection() as conn:
        router.save_diagnoses(conn, result.history_id, {
            body.answers[3].question_id: ErrorDiagnosis(error_type="wrong_formula", confidence=0.95),
        })
    task.func(*task.args, **task.kwargs)
    assert [call.args[1] for call in classify.call_args_list] == ["7", "8", [False]]
    assert http.get(f"/api/history/{result.history_id}").json() == before
    with db.get_connection() as conn:
        assert dict(conn.execute("SELECT question_id, error_type FROM history_question WHERE error_type IS NOT NULL")) == {
            body.answers[3].question_id: "wrong_formula", body.answers[5].question_id: "wrong_setup",
        }
    with learner_db.get_connection() as conn:
        assert conn.execute("SELECT attempts FROM knowledge_state WHERE type = 'overall'").fetchone()[0] == 6


def test_assignment_results_require_owner_and_matching_class(client):
    http, creds = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    first, second = [
        http.post("/api/classes", json={"name": name, "grade": 12, "teacher_name": "An"}).json()
        for name in ("12A1", "12A2")
    ]
    account.save_assignment("user-a", first["id"], "assignment:a", "Phiếu", 15, [{"id": "q1"}], {})
    path = f"/api/classes/{first['id']}/assignments/assignment:a/results"
    assert http.get(path).json() == {
        "total": 0, "submitted": 0, "grading": 0, "graded": 0, "missing": 0, "average": None, "students": [],
    }
    assert http.get(f"/api/classes/{second['id']}/assignments/assignment:a/results").status_code == 404
    account.invited_class("student", first["invite_code"], "Mai")
    creds.decoded = {"sub": "student"}
    assert http.get(path).status_code == 403
    account.save_account("user-b", AccountUpdate(role="teacher"))
    creds.decoded = {"sub": "user-b"}
    assert http.get(path).status_code == 404


def test_assignment_results_count_each_student_once_through_regrading(client, monkeypatch):
    import main
    from common.schema import Evaluation
    from history.main import start_history

    http, creds = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    room = http.post("/api/classes", json={"name": "12A1", "grade": 12, "teacher_name": "An"}).json()
    for name in ("Mai", "Minh", "Nam"):
        account.invited_class(name.lower(), room["invite_code"], name)
    members = {s["name"]: s for s in http.get("/api/classes").json()[0]["students"]}
    exam_id = "assignment:a"
    questions = [{"id": f"{exam_id}:{i}"} for i in (1, 2)]
    account.save_assignment("user-a", room["id"], exam_id, "Phiếu", 15, questions, {})
    path = f"/api/classes/{room['id']}/assignments/{exam_id}/results"

    def submit(student, *scores, mode="exam"):
        return start_history(exam_id, mode, user_id=student, answers=[
            (q["id"], "A", Evaluation(score=score, correct=score == maximum, feedback=""), maximum)
            for q, score, maximum in zip(questions, scores, (1, 0.25))
        ]).history_id

    def results():
        data = http.get(path).json()
        data["students"].sort(key=lambda s: s["name"])
        return data

    submit("mai", 1, 0)
    submit("nam", 1, 0.25, mode="practice")
    submit("nam", 1)
    monkeypatch.setitem(main.grading, "nam", "assignment:b")
    monkeypatch.setitem(main.grading, "minh", exam_id)
    dashboard = f"/api/classes/{room['id']}/dashboard"
    assert http.get(dashboard).json()["missing_assignments"] == {members["Nam"]["id"]: [exam_id]}
    pending = results()
    assert pending == {
        "total": 3, "submitted": 2, "grading": 1, "graded": 1, "missing": 1, "average": 8,
        "students": [
            {**members["Mai"], "status": "graded", "score": 8},
            {**members["Minh"], "status": "grading", "score": None},
            {**members["Nam"], "status": "missing", "score": None},
        ],
    }
    submit("minh", 0.5, 0.25)
    monkeypatch.delitem(main.grading, "minh")
    graded = results()
    assert (graded["submitted"], graded["grading"], graded["graded"], graded["average"]) == (2, 0, 2, 7)
    assert {**members["Minh"], "status": "graded", "score": 6} in graded["students"]
    assert results() == graded
    monkeypatch.setitem(main.grading, "minh", exam_id)
    assert results() == pending
    latest = submit("minh", 0, 0)
    monkeypatch.delitem(main.grading, "minh")
    retry = results()
    assert (retry["submitted"], retry["graded"], retry["average"]) == (2, 2, 4)
    assert {**members["Minh"], "status": "graded", "score": 0} in retry["students"]
    assert http.get(dashboard).json()["missing_assignments"] == {members["Nam"]["id"]: [exam_id]}
    submit("minh", 1)
    submit("minh", 1, 0.25, mode="practice")
    assert "history_id" not in http.get("/api/classes").json()[0]["assignments"][0]
    creds.decoded = {"sub": "minh"}
    assert http.get("/api/classes").json()[0]["assignments"][0]["history_id"] == latest


def test_classes_follow_profile_deletion_without_touching_other_users(client):
    from history.main import delete_user_history

    http, creds = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    codes = [
        http.post("/api/classes", json={"name": name, "grade": 12, "teacher_name": "An"}).json()["invite_code"]
        for name in ("12A1", "12A2")
    ]
    for student in ("first", "second"):
        creds.decoded = {"sub": student}
        for code in codes:
            assert http.post("/api/classes/join", json={"code": code, "student_name": student}).status_code == 200
        assert len(http.get("/api/classes").json()) == 2
    delete_user_history("first")
    creds.decoded = {"sub": "user-a"}
    assert [[s["name"] for s in c["students"]] for c in http.get("/api/classes").json()] == [["second"], ["second"]]
    delete_user_history("user-a")
    creds.decoded = {"sub": "second"}
    assert http.get("/api/classes").json() == []


@pytest.mark.parametrize("removed_by_teacher", [False, True])
def test_class_worksheet_is_private_and_reveals_answers_only_on_review(client, monkeypatch, removed_by_teacher):
    import main

    tag = Mock(return_value=[["DAO_HAM"], ["LOGARIT"], ["XAC_SUAT"]])
    monkeypatch.setattr(main, "tag_with_llm", tag)
    http, creds = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    room = http.post("/api/classes", json={"name": "12A1", "grade": 12, "teacher_name": "An"}).json()
    path = f"/api/classes/{room['id']}/assignments"
    join = {"code": room["invite_code"], "student_name": "Mai"}
    creds.decoded = {"sub": "student"}
    assert http.post("/api/classes/join", json=join).status_code == 200
    sheet = {"title": "Phiếu ôn tập", "duration": 15, "questions": [
        {"type": "choice", "text": "Chọn chữ B.", "options": ["A", "B", "C", "D"], "answer": "B"},
        {"type": "short", "text": "Ký hiệu số hạng đầu của dãy là gì?", "answer": "u_1"},
        {"type": "binary", "text": "2 là số chẵn. ![Hình](hinh-1)", "answer": "Đúng",
         "figures": ["data:image/png;base64,iVBORw0KGgo="]},
    ]}
    assert http.post(path, json=sheet).status_code == 403
    creds.decoded = {"sub": "user-b"}
    account.save_account("user-b", AccountUpdate(role="teacher"))
    assert http.post(path, json=sheet).status_code in (403, 404)
    tag.assert_not_called()
    creds.decoded = {"sub": "user-a"}
    response = http.post(path, json=sheet)
    assert response.status_code == 200
    assignment = response.json()
    exam_id = assignment["id"]
    tag.assert_called_once()
    assert "base64" not in tag.call_args.args[0][-1].model_dump_json()
    assert exam_id.startswith("assignment:")
    assert (assignment["title"], assignment["count"], assignment["duration"]) == (sheet["title"], 3, 15)
    assert http.get("/api/classes").json()[0]["assignments"] == [assignment]

    creds.decoded = {"sub": "student"}
    assert http.get("/api/classes").json()[0]["assignments"] == [assignment]
    url = f"/api/documents/{exam_id}"
    questions = http.get(url).json()["questions"]
    assert sheet["questions"][-1]["figures"][0] in questions[-1]["parts"][0]["content"]
    keys = {"multiple_choice": "B", "short_answer": "u_1", "true_false": [True]}
    assert {q["type"] for q in questions} == set(keys)
    assert not any(q.get("answer") or q.get("solution") or any(p.get("solution") for p in q["parts"]) for q in questions)
    answers = [{"question_id": q["id"], "student_answer": keys[q["type"]]} for q in questions]
    body = {"exam_id": exam_id, "mode": "exam", "answers": answers}
    creds.decoded = {"sub": "user-a"}
    preview = http.get(url).json()
    assert preview["title"] == sheet["title"]
    assert [q["answer"] for q in preview["questions"]] == ["B", "u_1", [True]]
    assert http.post("/api/exams/submit", json=body).status_code == 404
    creds.decoded = {"sub": "user-b"}
    assert http.get(url).status_code == 404
    creds.decoded = {"sub": "outsider"}
    assert http.get(url).status_code in (403, 404)
    assert http.post("/api/exams/submit", json=body).status_code in (403, 404)
    assert http.get("/api/history").json() == []
    creds.decoded = {"sub": "student"}
    assert http.post("/api/exams/submit", json={**body, "answers": answers[:-1]}).status_code in (400, 422)
    result = http.post("/api/exams/submit", json=body).json()["result"]
    assert result["total_score"] == 10 and result["correct_count"] == 3
    with learner_db.get_connection() as conn:
        mastery = conn.execute("SELECT class_id, knowledge_id FROM mastery_history WHERE user_id = 'student'").fetchall()
        assert {tuple(row) for row in mastery} == {
            (scope, topic) for scope in ("", room["id"]) for topic in ("DAO_HAM", "LOGARIT", "XAC_SUAT")
        }
    history = http.get(f"/api/history/{result['history_id']}").json()
    assert history["exam_id"] == exam_id and history["total_score"] == 10
    creds.decoded = {"sub": "user-a"}
    week = datetime.fromisoformat(history["created_at"]).astimezone(account.VIETNAM).strftime("%G-W%V")
    dashboard = http.get(f"/api/classes/{room['id']}/dashboard", params={"week": week}).json()
    assert dashboard["weekly"][-1]["score"] == 10
    assert len(dashboard["topics"]) == 3 and all(t["answered"] == 1 and not t["mistakes"] for t in dashboard["topics"])
    creds.decoded = {"sub": "student"}
    review = http.get(url, params={"history_id": result["history_id"]}).json()
    assert {q["type"]: q["answer"] for q in review["questions"]} == keys
    member_id = "me"
    if removed_by_teacher:
        creds.decoded = {"sub": "user-a"}
        member_id = http.get("/api/classes").json()[0]["students"][0]["id"]
    assert http.delete(f"/api/classes/{room['id']}/members/{member_id}").status_code == 204
    creds.decoded = {"sub": "student"}
    assert http.get("/api/classes").json() == []
    assert http.get(url).status_code == 404
    assert http.get(url, params={"history_id": result["history_id"]}).json() == review
    assert http.post("/api/exams/submit", json=body).status_code == 404
    creds.decoded = {"sub": "classmate"}
    assert http.post("/api/classes/join", json={**join, "student_name": "Nam"}).status_code == 200
    assert http.get(url).json()["questions"] == questions
    target = {"history_id": result["history_id"], "question_id": questions[-1]["id"]}
    for user in ("classmate", "user-a", "user-b", "outsider"):
        creds.decoded = {"sub": user, "pla": "u:pro"}
        assert http.get("/api/history").json() == []
        assert http.get(f"/api/history/{result['history_id']}").status_code == 404
        assert http.get(url, params={"history_id": result["history_id"]}).status_code == 404
        assert http.post("/api/solutions", json=target).status_code == 404
        assert http.post("/api/learner/diagnose", json={"history_id": result["history_id"], "transcripts": []}).status_code == 404
    creds.decoded = {"sub": "user-a"}
    member = http.get("/api/classes").json()[0]["students"][0]
    assert http.delete(f"/api/classes/{room['id']}/members/{member['id']}").status_code == 204
    for user in ("classmate", "user-b", "outsider"):
        creds.decoded = {"sub": user, "pla": "u:pro"}
        assert http.get(url).status_code == 404
        assert http.get(url, params={"history_id": result["history_id"]}).status_code == 404
        question = {"question_id": target["question_id"]}
        assert http.post("/api/hints", json=question).status_code == 404
        assert http.post("/api/teacher/chat", json={**question, "message": "Hình gì?"}).status_code == 404


def test_group_worksheet_is_visible_and_counted_only_for_selected_class_members(client):
    http, creds = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    first, second = [
        http.post("/api/classes", json={"name": name, "grade": 12, "teacher_name": "An"}).json()
        for name in ("12A", "12B")
    ]
    for name in ("Mai", "Minh", "Nam"):
        account.invited_class(name, first["invite_code"], name)
    account.invited_class("Mai", second["invite_code"], "Mai")
    rooms = {room["id"]: room for room in http.get("/api/classes").json()}
    members = {s["name"]: s["id"] for s in rooms[first["id"]]["students"]}
    foreign = rooms[second["id"]]["students"][0]["id"]
    path = f"/api/classes/{first['id']}/assignments"

    def assignments():
        return next(c["assignments"] for c in http.get("/api/classes").json() if c["id"] == first["id"])

    sheet = {"title": "Phiếu bổ sung", "duration": 15, "tags": [["DAO_HAM"]],
             "questions": [{"type": "short", "text": "Đạo hàm của x?", "answer": "1"}]}
    mai = members["Mai"]
    for invalid in (None, [], [""], [mai, mai], [mai, foreign], [mai, "Nam"]):
        assert http.post(path, json={**sheet, "member_ids": invalid}).status_code == 422

    whole = http.post(path, json=sheet).json()
    selected = [mai, members["Minh"]]
    work = http.post(path, json={**sheet, "member_ids": selected}).json()
    assert set(work["member_ids"]) == set(selected)
    assert assignments() == [work, whole]
    account.invited_class("Lan", first["invite_code"], "Lan")
    url = f"/api/documents/{work['id']}"
    for name in ("Mai", "Minh"):
        creds.decoded = {"sub": name}
        assert assignments() == [{k: v for k, v in work.items() if k != "member_ids"}, whole]
        question, = http.get(url).json()["questions"]
    body = {"exam_id": work["id"], "answers": [{"question_id": question["id"], "student_answer": "1"}]}
    result = http.post("/api/exams/submit", json=body).json()["result"]
    assert assignments()[0]["submitted"] is True
    assert assignments()[0]["history_id"] == result["history_id"]
    assert "submitted" not in assignments()[1]
    creds.decoded = {"sub": "Mai"}
    assert "submitted" not in assignments()[0]
    assert "history_id" not in assignments()[0]
    for name in ("Nam", "Lan"):
        creds.decoded = {"sub": name}
        assert assignments() == [whole]
        assert http.get(url).status_code == 404
        assert http.get(url, params={"history_id": result["history_id"]}).status_code == 404
        assert http.post("/api/exams/submit", json=body).status_code == 404

    creds.decoded = {"sub": "user-a"}
    assert assignments() == [work, whole]
    results = http.get(f"{path}/{work['id']}/results").json()
    assert {s["id"] for s in results["students"]} == set(selected)
    assert (results["total"], results["missing"], results["graded"], results["average"]) == (2, 1, 1, 10)
    roster = http.get(f"{path}/{whole['id']}/results").json()
    assert roster["total"] == 4
    dashboard = http.get(f"/api/classes/{first['id']}/dashboard?week=2020-W01").json()
    assert dashboard["missing_assignments"] == {
        s["id"]: [work["id"], whole["id"]] if s["id"] == mai else [whole["id"]]
        for s in roster["students"]
    }


def test_teacher_can_assign_shared_document_without_sending_questions(client, tmp_path, monkeypatch):
    import main
    from knowledge.bank import main as bank

    http, creds = client
    main.save_tags({"q1": ["DAO_HAM", "LOGARIT"]})
    tag = Mock(return_value=[["TICH_PHAN"]])
    monkeypatch.setattr(main, "tag_with_llm", tag)
    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "items.jsonl")
    item = bank.Item(id="q1", source_url="https://example.org/12", source_title="Đề chung", grade=12,
                     type="short_answer", number="1", content="5 - 2 bằng bao nhiêu?", solution="Kết quả: 3")
    bank.ITEM_BANK_PATH.write_text(item.model_dump_json(), encoding="utf-8")
    account.save_account("user-a", AccountUpdate(role="teacher"))
    room = http.post("/api/classes", json={"name": "12A1", "grade": 12, "teacher_name": "An"}).json()
    creds.decoded = {"sub": "student"}
    assert http.post("/api/classes/join", json={"code": room["invite_code"], "student_name": "Mai"}).status_code == 200
    creds.decoded = {"sub": "user-a"}
    document, = http.get("/api/documents").json()
    path = f"/api/classes/{room['id']}/assignments"
    response = http.post(path, json={"document_id": document["id"]})
    assert response.status_code == 200
    assignment = response.json()
    assert assignment["title"] == item.source_title and assignment["count"] == 1
    member = http.get("/api/classes").json()[0]["students"][0]["id"]
    group = http.post(path, json={
        "document_id": document["id"], "member_ids": [member], "deadline": "2099-10-03T14:00:00.000Z",
    }).json()
    assert group["member_ids"] == [member] and group["count"] == 1
    tag.assert_not_called()
    copied = {"type": "short", "text": item.content, "answer": "3"}
    edited = {**copied, "text": "Tính tích phân từ 0 đến 3 của hàm 1."}
    work = http.post(path, json={"title": "Đề sửa", "duration": 15, "questions": [copied, edited]}).json()
    first, second = (f"{work['id']}:{i}" for i in (1, 2))
    tag.assert_called_once()
    assert [q.id for q in tag.call_args.args[0]] == [second]
    assert knowledge_of([first, second]) == {first: ["DAO_HAM", "LOGARIT"], second: ["TICH_PHAN"]}
    assert bank.load_items() == [item.model_dump()]
    bank.ITEM_BANK_PATH.write_text("", encoding="utf-8")
    saved = http.get(f"/api/documents/{group['id']}").json()
    assert saved["deadline"] == group["deadline"]
    assert saved["questions"][0]["content"] == item.content
    assert saved["questions"][0]["answer"] == "3"
    creds.decoded = {"sub": "student"}
    question, = http.get(f"/api/documents/{assignment['id']}").json()["questions"]
    assert question["content"] == item.content and not question.get("answer")


def test_class_worksheet_deadline_blocks_late_submissions_and_keeps_graded_history(client):
    http, creds = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    room = http.post("/api/classes", json={"name": "12A", "grade": 12, "teacher_name": "An"}).json()
    account.invited_class("mai", room["invite_code"], "Mai")
    path = f"/api/classes/{room['id']}/assignments"
    sheet = {"title": "Phiếu", "duration": 15, "tags": [["DAO_HAM"]],
             "questions": [{"type": "short", "text": "Đạo hàm của x?", "answer": "1"}]}
    past = "2000-10-03T14:00:00.000Z"
    future = "2099-10-03T14:00:00.000Z"
    for invalid in (None, "invalid", past, future[:-1]):
        assert http.post(path, json={**sheet, "deadline": invalid}).status_code == 422
    work = http.post(path, json={**sheet, "deadline": future}).json()
    assert datetime.fromisoformat(work["deadline"]) == datetime.fromisoformat(future)
    assert http.get("/api/classes").json()[0]["assignments"] == [work]

    creds.decoded = {"sub": "mai"}
    assert http.get("/api/classes").json()[0]["assignments"] == [work]
    url = f"/api/documents/{work['id']}"
    exam = http.get(url).json()
    assert exam["deadline"] == work["deadline"]
    question, = exam["questions"]
    body = {"exam_id": work["id"], "attempt_id": str(uuid4()), "answers": [{"question_id": question["id"], "student_answer": "1"}]}
    result = http.post("/api/exams/submit", json=body).json()["result"]
    history = http.get("/api/history").json()
    with db.get_connection() as conn:
        conn.execute("UPDATE class_assignments SET deadline = ? WHERE id = ?", (past, work["id"]))
    assert http.post("/api/exams/submit", json=body).json()["result"]["history_id"] == result["history_id"]
    body["attempt_id"] = str(uuid4())
    body["answers"][0]["student_answer"] = "0"
    assert http.post("/api/exams/submit", json=body).status_code == 403
    assert http.get("/api/history").json() == history
    review_id = http.get("/api/classes").json()[0]["assignments"][0]["history_id"]
    assert review_id == result["history_id"]
    assert http.get(url, params={"history_id": review_id}).status_code == 200
    creds.decoded = {"sub": "user-a"}
    assert http.get(url).json()["questions"][0]["answer"] == "1"
    account.invited_class("nam", room["invite_code"], "Nam")
    results = http.get(f"{path}/{work['id']}/results").json()
    assert results["average"] == 10
    nam = next(s["id"] for s in results["students"] if s["name"] == "Nam")
    assert http.get(f"/api/classes/{room['id']}/dashboard").json()["missing_assignments"] == {nam: [work["id"]]}


def test_push_public_key_and_subscription_belong_to_authenticated_students(client):
    http, creds = client
    path = "/api/push/subscription"
    device = {"endpoint": "https://fcm.googleapis.com/fcm/send/test-device"}
    key = http.get("/api/push/key").json()
    assert set(key) == {"public_key"} and len(key["public_key"]) == 87
    assert http.get("/api/push/key").json() == key
    worker = http.get("/api/push/sw.js")
    assert worker.headers["service-worker-allowed"] == "/" and "javascript" in worker.headers["content-type"]
    for url in (
        "http://fcm.googleapis.com/fcm/send/abc", "https://fcm.googleapis.com.example.org/fcm/send/abc",
        "https://fcm.googleapis.com/wp/../other", "https://updates.push.services.mozilla.com/wpush/%2e%2e/other",
        "https://fcm.googleapis.com@localhost/wp/abc", "https://localhost/wp/abc",
        "https://jmt17.google.com/other/abc", "https://jmt17.google.com.example.org/fcm/send/abc",
    ):
        assert http.put(path, json={"endpoint": url}).status_code == 422
    for url in (
        "https://updates.push.services.mozilla.com/wpush/v3/a.bc/123%3D",
        "https://fcm.googleapis.com/wp/id:test.foo-bar?x=1",
        "https://jmt17.google.com/fcm/send/id:test-device",
        "https://wns2-test.notify.windows.com/w/?token=abc%3D",
    ):
        assert http.put(path, json={"endpoint": url}).status_code == 204
        assert http.request("DELETE", path, json={"endpoint": url}).status_code == 204
    assert http.put(path, json=device).status_code == 204
    creds.decoded = {"sub": "user-b"}
    assert http.put(path, json=device).status_code == 204
    creds.decoded = {"sub": "user-a"}
    assert http.request("DELETE", path, json=device).status_code == 204
    with db.get_connection() as conn:
        assert [row["user_id"] for row in conn.execute("SELECT user_id FROM push_subscription")] == ["user-b"]
    creds.decoded = {"sub": "user-b"}
    assert http.request("DELETE", path, json=device).status_code == 204
    with db.get_connection() as conn:
        assert not conn.execute("SELECT 1 FROM push_subscription").fetchone()
    account.save_account("teacher", AccountUpdate(role="teacher"))
    creds.decoded = {"sub": "teacher"}
    assert http.get("/api/push/key").status_code == http.put(path, json=device).status_code == 403


def test_push_reminders_filter_students_and_deadlines_and_retry_failed_delivery(client, monkeypatch):
    http, _ = client
    post = Mock(return_value=SimpleNamespace(status_code=201))
    monkeypatch.setattr(account.requests, "post", post)
    account.save_account("user-a", AccountUpdate(role="teacher"))
    room = http.post("/api/classes", json={"name": "12A", "grade": 12, "teacher_name": "An"}).json()
    prefix = "https://fcm.googleapis.com/fcm/send/"
    for student in ("Mai", "Nam", "Lan"):
        account.invited_class(student, room["invite_code"], student)
        account.save_subscription(student, prefix + student)
    account.save_account("Nam", AccountUpdate(settings={"remind": False}))
    members = {s["name"]: s["id"] for s in http.get("/api/classes").json()[0]["students"]}
    selected = json.dumps([members["Mai"], members["Nam"]])
    answer("Mai", "done", "q", "2026-10-03 04:00:00")
    with db.get_connection() as conn:
        conn.execute("UPDATE history SET exam_id = 'graded' WHERE id = 'done'")
        conn.executemany("""
            INSERT INTO class_assignments (id, class_id, title, duration, count, items, member_ids, deadline)
            VALUES (?, ?, 'Phiếu', 15, 1, '[]', ?, ?)
        """, [(sheet, room["id"], selected, f"2026-10-03T{clock}Z") for sheet, clock in [
            ("expired", "05:00:00"), ("later", "06:00:01"), ("graded", "05:10:00"),
            ("grading", "05:15:00"), ("soon", "05:30:00"), ("boundary", "06:00:00"),
        ]])
    grading = {"Mai": "grading"}
    account.remind_assignments(grading)
    account.save_subscription("Mai", prefix + "Mai")
    account.remind_assignments(grading)
    post.assert_called_once()
    assert post.call_args.args == (prefix + "Mai",)
    assert post.call_args.kwargs["headers"]["TTL"] == "1800" and not post.call_args.kwargs["allow_redirects"]
    with db.get_connection() as conn:
        assert {r["assignment_id"] for r in conn.execute("SELECT assignment_id FROM push_delivery")} == {"soon", "boundary"}
    post.return_value.status_code = 503
    account.remind_assignments({})
    post.return_value.status_code = 410
    account.remind_assignments({})
    account.remind_assignments({})
    assert post.call_count == 3
    with db.get_connection() as conn:
        assert {r["user_id"] for r in conn.execute("SELECT user_id FROM push_subscription")} == {"Nam", "Lan"}


def test_teacher_completes_missing_tags_before_publishing(client, monkeypatch):
    import main

    tag = Mock(return_value=[["DAO_HAM"], []])
    monkeypatch.setattr(main, "tag_with_llm", tag)
    http, creds = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    room = http.post("/api/classes", json={"name": "12A1", "grade": 12, "teacher_name": "An"}).json()
    path = f"/api/classes/{room['id']}/assignments"
    account.invited_class("mai", room["invite_code"], "Mai")
    member_id = http.get("/api/classes").json()[0]["students"][0]["id"]
    sheet = {"title": "Phiếu", "duration": 15, "member_ids": [member_id], "deadline": "2099-10-03T21:00:00+07:00", "questions": [
        {"type": "short", "text": "Đạo hàm của hàm hằng?", "answer": "0"},
        {"type": "short", "text": "Tính log cơ số 2 của 8.", "answer": "3"},
    ]}
    response = http.post(path, json=sheet)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "missing_tags" and detail["tags"] == [["DAO_HAM"], []]
    assert [q["index"] for q in detail["questions"]] == [1]
    assert "LOGARIT" in {t["id"] for t in detail["topics"]}
    for invalid in ([["DAO_HAM"]], detail["tags"], [["DAO_HAM"], ["unknown"]]):
        assert http.post(path, json={**sheet, "tags": invalid}).status_code == 422
    assert not http.get("/api/classes").json()[0].get("assignments")
    with learner_db.get_connection() as conn:
        assert not conn.execute("SELECT 1 FROM question_knowledge").fetchone()

    detail["tags"][1] = ["LOGARIT", "LOGARIT", "TICH_PHAN"]
    with monkeypatch.context() as failing:
        failing.setattr(account, "save_tags", Mock(side_effect=RuntimeError("Tag storage failed")))
        with pytest.raises(RuntimeError, match="Tag storage failed"):
            http.post(path, json={**sheet, "tags": detail["tags"]})
    assert not http.get("/api/classes").json()[0].get("assignments")
    response = http.post(path, json={**sheet, "tags": detail["tags"]})
    tag.assert_called_once()
    assert response.status_code == 200
    work = response.json()
    assert work["member_ids"] == [member_id] and work["deadline"] == "2099-10-03T14:00:00Z"
    assert http.get("/api/classes").json()[0]["assignments"] == [work]
    first, second = (f"{work['id']}:{i}" for i in (1, 2))
    assert knowledge_of([first, second]) == {first: ["DAO_HAM"], second: ["LOGARIT", "TICH_PHAN"]}


def test_tagger_outage_allows_manual_tags_without_changing_shared_bank(client, tmp_path, monkeypatch):
    import main
    from knowledge.bank import main as bank

    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "items.jsonl")
    item = bank.Item(id="q2", source_url="https://example.org/12", source_title="Đề chung", grade=12,
                     type="short_answer", number="2", content="Tính đạo hàm của x.", solution="Kết quả: 1")
    bank.ITEM_BANK_PATH.write_text(item.model_dump_json(), encoding="utf-8")
    tag = Mock(side_effect=TimeoutError())
    with learner_db.get_connection() as conn:
        conn.execute("INSERT INTO question_knowledge VALUES (?, ?)", (item.id, "OLD_TOPIC"))
    monkeypatch.setattr(main, "tag_with_llm", tag)
    http, creds = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    room = http.post("/api/classes", json={"name": "12A1", "grade": 12, "teacher_name": "An"}).json()
    path = f"/api/classes/{room['id']}/assignments"
    body = {"document_id": http.get("/api/documents").json()[0]["id"]}
    response = http.post(path, json=body)
    assert response.status_code == 422 and response.json()["detail"]["tags"] == [[]]
    creds.decoded = {"sub": "student"}
    assert http.post("/api/classes/join", json={"code": room["invite_code"], "student_name": "Mai"}).status_code == 200
    assert not http.get("/api/classes").json()[0].get("assignments")
    creds.decoded = {"sub": "user-a"}
    work = http.post(path, json={**body, "tags": [["DAO_HAM"]]}).json()
    tag.assert_called_once()
    creds.decoded = {"sub": "student"}
    question, = http.get(f"/api/documents/{work['id']}").json()["questions"]
    assert knowledge_of([item.id, question["id"]]) == {item.id: ["OLD_TOPIC"], question["id"]: ["DAO_HAM"]}
    result = http.post("/api/exams/submit", json={"exam_id": work["id"], "answers": [
        {"question_id": question["id"], "student_answer": "1"}
    ]}).json()["result"]
    assert result["total_score"] == 10


def test_ingest_approve_keeps_url_flow_and_guards_uploads(client, monkeypatch):
    from api import router

    http, _ = client
    approve = Mock()
    monkeypatch.setattr(router, "approve", approve)
    path, url = "/api/ingest/approve", "https://toanmath.com/test.pdf"
    files = {"file": ("test.pdf", b"%PDF-test", "application/pdf")}
    assert http.post(path).status_code == 422
    assert http.post(path, files=files).status_code == 403
    assert http.post(path, params={"url": url}).json() == {"manual": True, "batches": []}
    account.save_account("user-a", AccountUpdate(role="teacher"))
    assert http.post(path, files=files, params={"url": url}).status_code == 422
    assert http.post(path, files={"file": ("test.pdf", b"bad", "application/pdf")}).status_code == 415
    approve.assert_called_once_with(url, "user-a")


def test_hint_uses_the_last_step_without_changing_the_stream(client, monkeypatch):
    from api import router
    from knowledge.bank.main import Item
    from roles.teacher import main as teacher

    http, _ = client
    question = Item(id="q", number="1", type="short_answer", content="Tính tổng.", source_title="QA", source_url="qa", solution="Kết quả: 42")
    monkeypatch.setattr(router, "find_item", lambda _: question)
    model = Mock()
    step = "Hãy nhóm các số hạng có cùng dấu trong $x+y$."
    check = "Em kiểm tra tổng bằng phép tính nào?"
    concept = "Hãy chọn một quy tắc phù hợp với biểu thức $x+y$."
    invalid = [{}, None, {"hint": None}, {"hint": 42}, {"hint": " \t "}, {"hint": "..."}, RuntimeError("offline")]
    model.invoke.side_effect = [{"hint": concept}, {"hint": step}, {"hint": check}, *invalid]
    monkeypatch.setattr(teacher, "hinter", lambda: model)
    previous = "Thay số vào biểu thức."
    expected_chunks = ([concept], ["Hãy nhóm các số hạng có cùng dấu trong ___."], [check])
    for level, expected in enumerate(expected_chunks, 1):
        body = {"question_id": "q", "level": level, "previous_hint": previous}
        response = http.post("/api/hints", json=body)
        assert response.status_code == 200
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line]
        assert events[-1] == {"type": "done", "content": ""}
        assert [event["content"] for event in events[:-1]] == expected
        prompt = model.invoke.call_args.args[0]
        assert (previous in prompt) == (level > 1)
        assert question.solution not in prompt
        assert prompt.endswith(teacher.HINT_LEVELS[level - 1])
    for _ in invalid:
        response = http.post("/api/hints", json=body)
        assert [json.loads(line[6:])["type"] for line in response.text.splitlines() if line] == ["error"]
        assert "offline" not in response.text and "RuntimeError" not in response.text
    monkeypatch.setattr(router, "give_hint", lambda *_: iter([{"type": "content", "content": "dở"}, {"type": "error", "content": "offline"}]))
    assert '"done"' not in http.post("/api/hints", json=body).text


@pytest.mark.parametrize("level, leak", [
    (1, "Chọn đáp án C."),
    (1, "Em hãy chọn **B**."),
    (1, "Hãy chọn câu thứ ba."),
    (1, "Khoanh C."),
    (1, "C là đáp án."),
    (2, "B mới là phương án phù hợp."),
    (3, r"Em có chọn $\textbf{C}$ không?"),
    (1, "Em nên chọn luôn C."),
    (1, "Em cứ lấy C nhé."),
    (1, "Khoanh ngay vào chữ cái **D**."),
    (2, "Em hãy chọn vị trí thứ ba."),
    (2, "Em hãy khoanh vị trí số hai."),
    (3, "Em có chọn vị trí thứ ba?"),
    (3, "Em có đánh dấu vào vị trí cuối cùng?"),
    (2, "Em hãy khoanh ô thứ ba."),
    (3, "Em có khoanh ô thứ ba?"),
    (2, "Hãy chọn ý cuối cùng."),
    (3, "Em có chọn câu thứ ba?"),
    (2, "Viết đạo hàm của tổng là $y'=f'(x)+g'(x)$, rồi thay $f'(x)=x$ và $g'(x)=x^2$. Sau khi thay, biểu thức sẽ là $y'=x+x^2$."),
    (2, "Em hãy chọn C."),
    (2, "Ta được x + x²."),
    (2, "Kết quả là 42."),
    (2, "Kết quả là bốn."),
    (3, "Ta được $f'(x)+g'(x)=x+x^2$. Vì vậy, nhận dạng biểu thức $x+x^2$."),
    (3, "Em được x + x²?"),
    (3, "Chọn C?"),
    (3, "Kết quả là 42?"),
])
def test_hint_never_streams_a_rejected_answer(monkeypatch, level, leak):
    from knowledge.bank.main import Item
    from roles.teacher import main as teacher

    item = Item(id="q", number="2", type="multiple_choice", content="Tính tổng.", source_title="QA", source_url="qa")
    model = Mock()
    model.stream.return_value = iter([{"hint": leak}])
    model.invoke.return_value = {"hint": leak}
    monkeypatch.setattr(teacher, "hinter", lambda: model)
    messages = list(teacher.give_hint(item, level))
    assert len(messages) == 1
    assert messages[0]["content"] == teacher.HINT_QUESTIONS[level - 1]
    assert messages[0]["content"].endswith("?")
    assert leak not in messages[0]["content"]
    assert not any(char in messages[0]["content"] for char in "$=^+²")
    model.stream.assert_not_called()


def test_hint_distinguishes_the_key_from_other_numbers():
    from knowledge.bank.main import Item
    from roles.teacher.main import points_to_answer

    item = Item(id="q", number="1", type="short_answer", content="Tính tổng.", source_title="QA", source_url="qa", solution="Kết quả: 1990")
    assert points_to_answer(item, "Em điền 1.990 nhé.")
    assert not points_to_answer(item, "Em hãy so sánh với 19901.")
    item.solution = "Kết quả: 4"
    assert not points_to_answer(item, "Em hãy tính tích 4 số liên tiếp.")
    assert not points_to_answer(item, "Em thử xét dấu của $x^4$.")


@pytest.mark.parametrize("level", [1, 2, 3])
def test_hints_against_bank_options_parts_and_keys(monkeypatch, level):
    from knowledge.bank.main import Item
    from roles.teacher import main as teacher

    question = dict(id="q", number="1", source_title="QA", source_url="qa", content="Xét biểu thức.")
    choice = Item(**question, type="multiple_choice", options=[{"label": "D", "content": "$x=4$"}], solution="Chọn D.")
    short = Item(**question, type="short_answer", solution="Kết quả: 5,91")
    parts = Item(**question, type="true_false", parts=[
        {"label": label, "content": f"x = {i}", "solution": verdict}
        for i, (label, verdict) in enumerate(zip("abcd", ("Đúng", "Sai", "Sai", "Đúng")))
    ])
    model = Mock()
    monkeypatch.setattr(teacher, "hinter", lambda: model)
    for item, leaks in (
        (choice, ["Chon o hai.", "Nghiệm là bốn.", "Vậy nghiệm là\n$4$.", "Đó là D."]),
        (short, ["Hãy điền $5{,}91$.", "Em có thu được 5.910 không?", "Ta được 5,910."]),
        (parts, ["ĐSSĐ", "Mệnh đề c không đúng.", "a) Đ, b) S, c) S, d) Đ."]),
    ):
        for hint in leaks:
            model.invoke.return_value = {"hint": hint}
            assert next(teacher.give_hint(item, level))["content"] == teacher.HINT_QUESTIONS[level - 1], hint
        safe = "Em đã xét điều kiện chưa?" if level == 3 else "Hãy xét điều kiện của biểu thức."
        model.invoke.return_value = {"hint": safe}
        assert next(teacher.give_hint(item, level))["content"] == safe


@pytest.mark.parametrize("level, hint", [
    (2, "Hãy viết điều kiện vuông góc rồi thay tọa độ vào."),
    (3, "Em đã so sánh giá trị tại hai đầu mút chưa?"),
])
def test_later_hints_keep_plain_words_only(monkeypatch, level, hint):
    from knowledge.bank.main import Item, load_items
    from roles.teacher import main as teacher

    item = Item.model_validate(load_items()[0])
    model = Mock()
    monkeypatch.setattr(teacher, "hinter", lambda: model)
    for text, kept in [(hint, True), (hint[:-1] + " 12" + hint[-1], False), (hint[:-1], False)]:
        model.invoke.return_value = {"hint": text}
        assert (next(teacher.give_hint(item, level))["content"] == text) is kept


@pytest.mark.parametrize("hint", [
    "Hãy chọn một quy tắc phù hợp với biểu thức.",
    "Xét vị trí thứ ba trong dãy số.",
    "Hãy lấy a làm hệ số của số hạng bậc hai.",
])
def test_hint_keeps_math_instructions(monkeypatch, hint):
    from roles.teacher import main as teacher

    model = Mock()
    model.invoke.return_value = {"hint": hint}
    monkeypatch.setattr(teacher, "hinter", lambda: model)
    item = SimpleNamespace(type="multiple_choice", content="Tính tổng.", options=[], parts=[], solution=None)
    assert list(teacher.give_hint(item)) == [{"type": "content", "content": hint}]


def test_hint_checks_the_known_result_without_revealing_the_key_to_the_model(monkeypatch):
    from knowledge.bank.main import Item
    from roles.teacher import main as teacher

    item = Item(id="q", number="1", source_title="QA", source_url="qa", type="multiple_choice",
                content="Tính đạo hàm.", options=[{"label": "C", "content": "$x + x^2$."}], solution="Chọn C.")
    model = Mock()
    monkeypatch.setattr(teacher, "hinter", lambda: model)
    for text, safe in [
        ("Áp dụng $(u+v)'=u'+v'$.", True),
        ("Em sẽ có $y'=x+x^2$.", False),
        ("Em thử đối chiếu $x+x^{2}$.", False),
        ("Đạo hàm là x + x^2.", False),
        ("c.", False),
    ]:
        model.invoke.return_value = {"hint": text}
        assert (next(teacher.give_hint(item))["content"] == text) is safe
        assert "Chọn C." not in model.invoke.call_args.args[0]
    item = item.model_copy(update={"type": "short_answer", "options": [], "solution": "Kết quả: 42"})
    for text in ["Em sẽ có $42,0$.", "Ta được 42."]:
        model.invoke.return_value = {"hint": text}
        assert "42" not in next(teacher.give_hint(item))["content"]
    assert not teacher.reveals_answer(item, "Đối chiếu các cận từ $0$ đến $42,1$.")
    parts = [{"label": label, "content": label, "solution": verdict}
             for label, verdict in zip("abcd", ["Đúng", "Đúng", "Sai", "Sai"])]
    item = Item.model_validate({**item.model_dump(), "type": "true_false", "solution": None, "parts": parts})
    assert teacher.reveals_answer(item, "Đ. Đ. S. S.")


@pytest.mark.parametrize("claims", [{}, {"sub": ""}, {"sub": " "}, {"sub": None}])
def test_history_requires_an_identified_user(client, monkeypatch, claims):
    from api import router

    http, _ = client
    monkeypatch.delitem(router.app.dependency_overrides, router.clerk_guard)
    monkeypatch.setitem(router.app.dependency_overrides, router.clerk_bearer, lambda: SimpleNamespace(decoded=claims))
    assert http.get("/api/history").status_code == 401


def test_chat_feedback_tracks_only_the_rated_reply_and_owner(client, monkeypatch):
    from api import router
    from roles.teacher import main as teacher

    http, creds = client
    creds.decoded["pla"] = "u:pro"
    monkeypatch.setitem(teacher.CONFIG["providers"], "chat", "openrouter")
    monkeypatch.setattr(router, "find_item", lambda qid: SimpleNamespace(id=qid, type="short_answer", content="Tính tổng.", options=[], parts=[], solution=""))
    monkeypatch.setattr(teacher, "streamed", lambda _: iter([{"type": "content", "content": text} for text in ("Cộng ", "lại.")]))
    path = "/api/teacher/feedback"

    def ask():
        response = http.post("/api/teacher/chat", json={"message": "Làm sao?", "question_id": "q1"})
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line]
        assert [event["type"] for event in events] == ["model", "content", "content", "done"]
        return events[-1]["reply_id"]

    def rows():
        with db.get_connection() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM chat_feedback ORDER BY rowid")]

    first, retry = ask(), ask()
    assert first != retry and not rows()
    db.feedback_key.cache_clear()
    body = {"reply_id": first, "question_id": "q1", "prompt": "Làm sao?", "response": "Cộng lại.", "rating": "up"}
    assert http.post(path, json=body).status_code == 200
    down = {**body, "reply_id": retry, "rating": "down", "reasons": ["Lạc đề"]}
    assert http.post(path, json=down).status_code == 200
    assert http.post(path, json={**down, "details": "  Thiếu bước  "}).status_code == 200
    liked, edited = rows()
    assert liked["rating"] == "up" and liked["reply_id"] == first
    assert edited["user_id"] == "user-a" and edited["model"] == teacher.TEACHER_MODEL
    assert edited["reply_id"] == retry and edited["rating"] == "down" and edited["details"] == "Thiếu bước"
    assert json.loads(edited["reasons"]) == ["Lạc đề"]
    assert (edited["question_id"], edited["prompt"], edited["response"]) == ("q1", "Làm sao?", "Cộng lại.")
    for field in ("question_id", "prompt", "response"):
        assert http.post(path, json={**body, field: "Khác"}).status_code == 403
    remove = {**body, "rating": None}
    creds.decoded["sub"] = "user-b"
    assert http.post(path, json=body).status_code == 403
    assert http.post(path, json=remove).status_code == 200
    assert rows() == [liked, edited]
    creds.decoded["sub"] = "user-a"
    assert http.post(path, json=remove).status_code == 200
    assert rows() == [edited]
    router.delete_user_history("user-a")
    assert not rows()


def test_chat_waits_for_complete_math_and_a_normal_stop(client, monkeypatch):
    from api import router
    from roles.teacher import main as teacher

    http, creds = client
    creds.decoded["pla"] = "u:pro"
    monkeypatch.setitem(teacher.CONFIG["providers"], "chat", "openrouter")
    monkeypatch.setattr(router, "find_item", lambda qid: SimpleNamespace(id=qid, type="short_answer", content="Tính tổng.", options=[], parts=[], solution=""))
    model = Mock()
    monkeypatch.setattr(teacher, "chat_model", lambda _: model)

    def ask(parts, reason):
        chunks = [SimpleNamespace(content=part, response_metadata={}) for part in parts]
        if reason:
            chunks[-1].response_metadata["finish_reason"] = reason
        model.stream.return_value = [*chunks, SimpleNamespace(content="", response_metadata={})]
        reply = http.post("/api/teacher/chat", json={"question_id": "q1", "message": "Giải thích giúp em."})
        return [json.loads(line[6:]) for line in reply.text.splitlines() if line]

    start = ["Ta có ", "\\", "[\ny' = x + x^{"]
    for reason in (None, "length", "error", "content_filter"):
        events = ask(["Ta có ", ""], reason)
        assert events[-1]["type"] == "error" and not any("reply_id" in event for event in events)
    events = ask(start, "stop")
    assert [event["type"] for event in events] == ["model", "content", "error"]
    assert events[1]["content"] == start[0]

    parts = [*start, "2}\n\\", "]", " và $a", "+b$.", ""]
    events = ask(parts, "stop")
    assert events[-1]["reply_id"]
    assert [event["content"] for event in events[1:-1]] == ["Ta có ", "\\[\ny' = x + x^{2}\n\\]", " và $a+b$."]
    assert ask(["Được ", "$x$", ""], "stop")[-1]["type"] == "done"


def test_smartbot_chat_uses_final_text_and_records_provider(client, monkeypatch):
    from api import router
    from roles.teacher import main as teacher

    http, creds = client
    creds.decoded["pla"] = "u:pro"
    monkeypatch.setitem(teacher.CONFIG["providers"], "chat", "smartbot")
    for key in ("BOT_ID", "TOKEN_ID", "TOKEN_KEY", "ACCESS_TOKEN"):
        monkeypatch.setenv("VNPT_SMARTBOT_" + key, "test-" + key)
    monkeypatch.setattr(router, "find_item", lambda qid: SimpleNamespace(id=qid, type="short_answer", content="Tính tổng.", options=[], parts=[], solution=""))
    post = MagicMock()
    monkeypatch.setattr(teacher.requests, "post", post)
    response = post.return_value.__enter__.return_value
    response.status_code = 200

    def event(status, text):
        card = {"type": "text", "status": status, "text": text}
        return b"data: " + json.dumps({"message": "IDG-00000000", "object": {"sb": {"card_data": [card]}}}).encode()

    response.iter_lines.return_value = [event(1, "Cộng"), b"", event(1, "Cộng lại..."), event(2, "Cộng lại.")]
    body = {"question_id": "q1", "message": "Làm sao?", "history": [{"role": "assistant", "content": "Đọc đề."}]}
    reply = http.post("/api/teacher/chat", json=body)
    model, text, done = [json.loads(line[6:]) for line in reply.text.splitlines() if line]
    assert model == {"type": "model", "content": "vnpt/smartbot"}
    assert text == {"type": "content", "content": "Cộng lại."}
    payload = post.call_args.kwargs["json"]
    assert payload["bot_id"] == "test-BOT_ID" and payload["sender_id"] != creds.decoded["sub"]
    assert all(part in payload["text"] for part in ("Tính tổng.", "Đọc đề.", "Làm sao?"))
    feedback = {"reply_id": done["reply_id"], "question_id": "q1", "prompt": "Làm sao?", "response": "Cộng lại.", "rating": "up"}
    assert http.post("/api/teacher/feedback", json=feedback).status_code == 200
    with db.get_connection() as conn:
        assert conn.execute("SELECT model FROM chat_feedback").fetchone()[0] == "vnpt/smartbot"

    response.iter_lines.return_value = [event(1, "unfinished")]
    failed = http.post("/api/teacher/chat", json=body)
    assert '"type": "error"' in failed.text and "unfinished" not in failed.text and "reply_id" not in failed.text
    assert post.call_args.kwargs["json"]["session_id"] != payload["session_id"]
    monkeypatch.delenv("VNPT_SMARTBOT_BOT_ID")
    assert '"type": "error"' in http.post("/api/teacher/chat", json=body).text
    assert post.call_count == 2


def test_chat_feedback_rejects_invalid_or_anonymous_input(client):
    http, creds = client
    path = "/api/teacher/feedback"
    body = {"reply_id": "a" * 96, "question_id": "q", "prompt": "Em hỏi", "response": "Trợ lý", "rating": "down"}
    for change in ({"details": " "}, {"reasons": ["Khác", "Khác"]}, {"reasons": ["lạ"]}, {"details": "x" * 2001},
                   {"rating": "up", "details": "x"}, {"rating": "up", "user_id": "u"}, {"rating": "up", "model": "m"}):
        assert http.post(path, json={**body, **change}).status_code == 422
    creds.decoded = {}
    assert http.post(path, json={**body, "details": "Thiếu bước"}).status_code == 401


def test_chat_limits_match_feedback_before_issuing_reply_ids(client, monkeypatch):
    from api import router

    http, creds = client
    creds.decoded["pla"] = "u:pro"
    monkeypatch.setattr(router, "find_item", lambda qid: SimpleNamespace(id=qid))
    for delta in (-1, 0, 1):
        prompt = "🎓" * (16000 + delta)
        text = "🎓e\u0301" + "x" * (63997 + delta)
        chat = Mock(return_value=[{"type": "content", "content": piece} for piece in (text[:-1], text[-1])])
        monkeypatch.setattr(router, "chat", chat)
        body = {"message": prompt, "question_id": "q"}
        if delta == 1:
            assert http.post("/api/teacher/chat", json=body).status_code == 422
            chat.assert_not_called()
            body["message"] = "Em cần giúp."
        response = http.post("/api/teacher/chat", json=body)
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line]
        if delta == 1:
            assert events[-1]["code"] == "response_too_long"
            assert not any("reply_id" in event for event in events)
        else:
            feedback = {"prompt": prompt, "response": text, "question_id": "q", "rating": "up", "reply_id": events[-1]["reply_id"]}
            assert http.post("/api/teacher/feedback", json=feedback).status_code == 200


@pytest.mark.parametrize("role,limit", [("user", 16000), ("assistant", 64000)])
def test_chat_history_uses_each_roles_limit(client, monkeypatch, role, limit):
    from api import router

    http, creds = client
    creds.decoded["pla"] = "u:pro"
    chat = Mock(return_value=[])
    monkeypatch.setattr(router, "chat", chat)
    for delta, status in [(-1, 200), (0, 200), (1, 422)]:
        history = [{"role": role, "content": "🎓" * (limit + delta)}]
        response = http.post("/api/teacher/chat", json={"message": "Tiếp tục", "history": history})
        assert response.status_code == status
    assert chat.call_count == 2


def test_missing_smartreader_configuration_suggests_datalab(client, monkeypatch):
    http, _ = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    monkeypatch.delenv("VNPT_SMARTREADER_TOKEN_ID", raising=False)
    response = http.post("/api/ingest/approve?provider=smartreader", files={"file": ("qa.pdf", b"%PDF-test")})
    assert response.status_code == 503
    assert "Chưa cấu hình VNPT SmartReader" in response.json()["detail"]
    assert "Datalab" in response.json()["detail"]


@pytest.fixture
def parser(monkeypatch):
    from roles.parser import main

    monkeypatch.setitem(main.CONFIG["providers"], "ocr", "datalab")
    monkeypatch.setenv("DATALAB_API_KEY", "test")
    return main


def test_teacher_upload_previews_both_ocr_providers_without_publishing(client, tmp_path, monkeypatch, parser):
    from knowledge.bank import main as bank

    http, _ = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "items.jsonl")
    monkeypatch.setattr(parser, "__file__", str(tmp_path / "backend/roles/parser/main.py"))
    data = b"%PDF-test"
    lines = ["PHẦN III", "Câu 1. Tính tổng."]

    def convert(self, file_path, options):
        assert Path(file_path).read_bytes() == data
        assert options is parser.question_options
        page = {"block_type": "Page", "children": [{"html": line} for line in lines]}
        return SimpleNamespace(json={"children": [page]}, images={})

    reader = Mock(return_value={"paragraphs": [{"cells": [{"type": "Paragraph", "text": "\n".join(lines)}]}]})
    monkeypatch.setattr(parser.DatalabClient, "convert", convert)
    monkeypatch.setattr(parser, "scan_smartreader", reader)
    for default, params in (("datalab", {}), ("datalab", {"provider": "smartreader"}), ("smartreader", {}), ("smartreader", {"provider": "datalab"})):
        monkeypatch.setitem(parser.CONFIG["providers"], "ocr", default)
        reader.reset_mock()
        response = http.post("/api/ingest/approve", params=params, files={"file": ("test.pdf", data, "application/pdf")})
        assert response.status_code == 200
        question, = response.json()["questions"]
        assert (question["type"], question["content"], question["answer"]) == ("short_answer", "Tính tổng.", "")
        if params.get("provider", default) == "smartreader":
            reader.assert_called_once_with(data)
        else:
            reader.assert_not_called()
    assert not bank.ITEM_BANK_PATH.exists()
    assert not (tmp_path / "artifacts").exists()


@pytest.mark.parametrize("provider", ["datalab", "smartreader"])
def test_ocr_preview_reports_partial_pages_and_misread_numbers(client, monkeypatch, provider, parser):
    http, _ = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    files = {"file": ("test.pdf", b"%PDF-1.7\n/Type/Page\n/Type/Page\n")}
    for second in ("Câu 2.", "C4u 2.", "C4u 2", "Cau 2.", "Câu Z.", "Câu 3.", "Câu 1.", "", None):
        pages = [["PHẦN III", "Câu 1. Tính tổng."]]
        if second is None:
            pages.append([])
        elif second:
            pages.append([second + " Tính hiệu."])
        ocr = {"children": [{"block_type": "Page", "children": [{"html": t} for t in lines]} for lines in pages]}
        smart = {"paragraphs": [{"cells": [{"type": "Paragraph", "text": "\n".join(lines)}]} for lines in pages]}
        monkeypatch.setattr(parser.DatalabClient, "convert", Mock(return_value=SimpleNamespace(json=ocr, images={})))
        monkeypatch.setattr(parser, "scan_smartreader", Mock(return_value=smart))
        response = http.post("/api/ingest/approve", params={"provider": provider}, files=files)
        assert response.status_code == 200
        data = response.json()
        assert data["pages_read"] == len(pages)
        assert data["total_questions"] == (2 if second in ("Câu 1.", "Câu 2.", "Câu 3.") else 1)
        assert bool(data["warnings"]) == (second != "Câu 2.")


@pytest.mark.parametrize("provider", ["datalab", "smartreader"])
@pytest.mark.parametrize("lines, warning", [
    (["PHẦN III", "Câu 2. Tính tổng."], "câu 1"),
    (["PHẦN III. Thí sinh trả lời từ câu 1 đến câu 2.", "Câu 1. Tính tổng."], "2 câu"),
    (["Đề thi gồm 2 câu hỏi.", "PHẦN III", "Câu 1. Tính tổng."], "2 câu"),
    (["Câu 1. Tính tổng. Câu 2. Tính hiệu."], "gộp"),
    (["Câu 1. Tính 11 cộng 13 Câu 2. Tính hiệu."], "gộp"),
    (["Câu 1. Tính tổng.", "Lời giải: 24", "C4u 2. Tính hiệu."], "gộp"),
    (["Câu 1. Tính tổng.", "Ca\u0302u 2. Tính hiệu."], "gộp"),
    (["Câu 1. Tính tổng.", "Câu 2. Dùng kết quả của câu 1 để tính hiệu."], None),
    (["Câu 1. Tính tổng.", "Câu 2. Sử dụng kết quả của Câu 1 để tính hiệu."], None),
    (["Câu 1. Tính tổng.", "Câu 2. Làm tương tự Câu 1. Tính hiệu."], None),
    (["PHẦN I", "Câu 1. Chọn đáp án.", "PHẦN III", "Câu 1. Tính tổng."], None),
])
def test_upload_checks_the_first_and_last_numbers_in_each_section(monkeypatch, provider, lines, warning, parser):
    page = {"cells": [{"type": "Paragraph", "text": "\n".join(lines)}]}
    monkeypatch.setattr(parser, "scan_smartreader", Mock(return_value={"paragraphs": [page]}))
    ocr = {"children": [{"block_type": "Page", "children": [{"html": line} for line in lines]}]}
    monkeypatch.setattr(parser.DatalabClient, "convert", Mock(return_value=SimpleNamespace(json=ocr, images={})))
    preview = parser.parse_question(b"%PDF-1.7\n/Type/Page\n", provider=provider)
    if warning:
        assert warning in preview.warnings[0]
    else:
        assert len(preview.questions) == 2 and not preview.warnings


def test_upload_checks_empty_page_content_and_unknown_pdf_page_counts(monkeypatch, parser):
    pages = [{"block_type": "Page", "children": [{"html": "Câu 1. Tính tổng."}]}]
    ocr = SimpleNamespace(json={"children": pages}, images={})
    monkeypatch.setattr(parser.DatalabClient, "convert", Mock(return_value=ocr))
    assert not parser.parse_question(b"\x89PNG\r\n\x1a\n").warnings
    assert "Không xác định" in parser.parse_question(b"%PDF-1.7\n/Type/ObjStm\n").warnings[0]
    pages.append({"block_type": "Page", "children": [{"block_type": "PageFooter", "html": "2"}, {"html": "<p> </p>"}]})
    preview = parser.parse_question(b"%PDF-1.7\n/Type/Page\n/Type/Page\n")
    assert preview.pages_read == 2 and "trang 2" in preview.warnings[0]


def test_upload_counts_compressed_pages_without_flagging_other_object_streams(monkeypatch):
    from roles.parser import main as parser

    def stream(objects):
        data = zlib.compress(objects)
        header = f"<</Type/ObjStm/Filter/FlateDecode/Length {len(data)}>>\nstream\n"
        return header.encode() + data + b"\nendstream\n"

    def preview(pdf):
        return parser.parse_question(b"%PDF-1.7\n" + pdf, provider="smartreader").warnings

    page = {"cells": [{"type": "Text", "text": "Câu 1. Tính tổng."}]}
    monkeypatch.setattr(parser, "scan_smartreader", Mock(return_value={"paragraphs": [page]}))
    visible = b"<</Type/Page>>\n"
    compressed = stream(visible)
    assert not preview(visible + stream(b"<</Type/Font>>"))
    assert not preview(visible + stream(b"<</Type/PageLabel/S/D>>"))
    assert not preview(compressed)
    assert "1/2 trang" in preview(stream(visible * 2))[0]
    assert "1/2 trang" in preview(visible + compressed)[0]
    length = re.search(rb"/Length (\d+)", compressed)[1]
    referenced = compressed.replace(b"/Length " + length, b"/Length 7 0 R") + b"7 0 obj\n" + length + b"\nendobj\n"
    assert "1/2 trang" in preview(compressed + referenced)[0]
    assert "Không xác định" in preview(visible + compressed.replace(b"/FlateDecode", b"/LZWDecode"))[0]
    monkeypatch.setattr(parser, "MAX_PDF_BYTES", 1024)
    assert "Không xác định" in preview(stream(visible * 1000))[0]


def test_smartreader_preview_identifies_page_with_missing_figures(client, monkeypatch):
    from roles.parser import main as parser

    http, _ = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    cells = [{"type": "Figure"}, {"type": "Paragraph", "text": "PHẦN III\nCâu 1. Đếm số cạnh."}, {"type": "Chart"}]
    pages = [{"cells": cells}, {"cells": [
        {"type": "Figure"}, {"type": "Paragraph", "text": "Câu 2. Đọc biểu đồ."},
        {"type": "Chart"}, {"type": "Paragraph", "text": "Câu 3. Tính tổng."},
    ]}]
    monkeypatch.setattr(parser, "scan_smartreader", Mock(return_value={"paragraphs": pages}))
    files = {"file": ("test.pdf", b"%PDF-1.7\n/Type/Page\n/Type/Page\n")}
    data = http.post("/api/ingest/approve?provider=smartreader", files=files).json()
    first, second = data["warnings"]
    assert "trang 1" in first and "ảnh" in first and "trang 2" in second
    a, b, c = (q["content"] for q in data["questions"])
    assert "hình ở trang 1" in a and "biểu đồ ở trang 1" in a and "hình ở trang 2" in a
    assert "biểu đồ ở trang 2" in b and "trang 1" not in b
    assert c == "Tính tổng."

@pytest.mark.parametrize("lines, last", [
    (["PHẦN I", "Câu 1. Hình có mấy cạnh?", "A. 3 B. 4 C. 5 D. 6"], "6"),
    (["PHẦN II", "Câu 1. Xét hình bên.", "a) Có ba cạnh.", "b) Có bốn cạnh.", "c) Là hình vuông.", "d) Là hình tròn."], "Là hình tròn."),
    (["PHẦN II", "Câu 1. Xét hình bên. a) Có ba cạnh. b) Có bốn cạnh. c) Là hình vuông. d) Là hình tròn."], "Là hình tròn."),
])
def test_smartreader_figure_reminder_stays_out_of_the_last_answer(monkeypatch, lines, last):
    from roles.parser import main as parser

    cells = [{"type": "Paragraph", "text": "\n".join(lines)}, {"type": "Figure"}]
    monkeypatch.setattr(parser, "scan_smartreader", Mock(return_value={"paragraphs": [{"cells": cells}]}))
    question, = parser.parse_question(b"%PDF-1.7\n/Type/Page\n", provider="smartreader").questions
    assert [*question.options, *question.parts][-1].content == last
    assert question.content.endswith("[Xem hình ở trang 1 trong bản gốc]")


def test_datalab_preview_keeps_available_images_and_marks_missing_ones(monkeypatch, parser):
    html = 'Câu 1. Đếm số cạnh.<img src="a.png"><img src="b.png">'
    ocr = {"children": [{"block_type": "Page", "children": [{"html": html}]}]}
    result = SimpleNamespace(json=ocr, images={"a.png": "iVBORw0KGgoAAAAN"})
    monkeypatch.setattr(parser.DatalabClient, "convert", Mock(return_value=result))
    question, = parser.parse_question(b"%PDF-1.7\n/Type/Page\n").questions
    assert "data:image/png;base64,iVBORw0KGgoAAAAN" in question.content
    assert question.content.count("[Xem hình trong bản gốc]") == 1


@pytest.mark.parametrize("heading", ["ĐẠO HÀM", "PHẦN I"])
@pytest.mark.parametrize("leading", [True, False])
def test_datalab_preview_keeps_standalone_figures_with_the_question(monkeypatch, leading, heading, parser):
    blocks = [
        {"block_type": "Picture", "html": '<img src="logo.png">'},
        {"block_type": "SectionHeader", "html": heading},
        {"html": "Câu 1. Hình có mấy cạnh?"},
        {"html": "A. 3 B. 4 C. 5 D. 6"},
    ]
    figure = {"block_type": "Figure", "html": '<img src="a.png"><img src="b.png">'}
    blocks.insert(2 if leading else len(blocks), figure)
    blocks.append({"html": "Câu 2. Tính tổng."})
    ocr = {"children": [{"block_type": "Page", "children": blocks}]}
    result = SimpleNamespace(json=ocr, images={"a.png": "iVBORw0KGgoAAAAN"})
    monkeypatch.setattr(parser.DatalabClient, "convert", Mock(return_value=result))
    first, second = parser.parse_question(b"%PDF-1.7\n/Type/Page\n").questions
    assert first.content.count("data:image/png;base64,iVBORw0KGgoAAAAN") == 1
    assert first.content.count("[Xem hình trong bản gốc]") == 1
    assert [option.content for option in first.options] == ["3", "4", "5", "6"]
    assert second.content == "Tính tổng."


@pytest.mark.parametrize("fail", [False, True])
def test_datalab_closes_temp_file_before_conversion_and_cleans_up(client, monkeypatch, fail, parser):
    http, _ = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    make_file = parser.NamedTemporaryFile
    opened = []

    def capture(**kwargs):
        opened.append(make_file(**kwargs))
        return opened[-1]

    def convert(self, file_path, options):
        assert opened[0].closed and Path(file_path).read_bytes() == b"%PDF-test"
        if fail:
            raise PermissionError("file locked")
        page = {"block_type": "Page", "children": [{"html": "Câu 1. Tính tổng."}]}
        return SimpleNamespace(json={"children": [page]}, images={})

    monkeypatch.setattr(parser, "NamedTemporaryFile", capture)
    monkeypatch.setattr(parser.DatalabClient, "convert", convert)
    response = http.post("/api/ingest/approve", files={"file": ("test.pdf", b"%PDF-test")})
    assert response.status_code == (502 if fail else 200)
    if not fail:
        assert response.json()["total_questions"] == 1
    assert not Path(opened[0].name).exists()


def test_teacher_questions_require_stored_teacher_role(client):
    http, creds = client
    account.save_account("user-b", AccountUpdate(role="teacher"))
    creds.decoded = {"sub": "user-a", "role": "teacher"}
    assert http.get("/api/teacher/questions?user_id=user-b").status_code == 403
    creds.decoded = {}
    assert http.get("/api/teacher/questions").status_code == 401


def test_teacher_questions_use_shared_tags_and_ignore_solved_history(client, tmp_path, monkeypatch):
    from api import router
    from knowledge.bank import main as bank

    http, _ = client
    account.save_account("user-a", AccountUpdate(role="teacher"))
    answer("user-a", "a1", "q1", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
    with learner_db.get_connection() as conn:
        conn.executemany("INSERT INTO question_knowledge VALUES (?, ?)", [
            ("q1", "k"), ("q2", "k"), ("generated", "k"), ("generated", "empty"),
            ("missing", "empty"), ("q1", "unknown"),
        ])
    monkeypatch.setattr(router, "node_map", lambda: {
        "k": {"name": "Đạo hàm", "introduced_grade": 11},
        "empty": {"name": "Tích phân", "introduced_grade": 12},
    })
    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "items.jsonl")
    item = bank.Item(
        id="q1", source_url="https://example.org/11", source_title="Đề 11", grade=11,
        type="short_answer", number="2", content="Tính đạo hàm.", solution="Kết quả: 3",
    ).model_dump()
    items = [
        item,
        {**item, "id": "q2", "source_url": "https://example.org/12", "source_title": "Đề 12", "grade": 12, "number": "1"},
        {**item, "id": "generated", "source_url": "generated://dao-ham"},
    ]
    bank.ITEM_BANK_PATH.write_text("\n".join(map(json.dumps, items)))

    url = "/api/teacher/questions"
    assert http.get(url).json() == {"topics": [{"id": "k", "name": "Đạo hàm", "count": 2}], "questions": []}
    data = http.get(url + "?knowledge_id=k").json()
    assert data["topics"] == []
    assert [(q["id"], q["source_title"], q["answer"]) for q in data["questions"]] == [
        ("q2", "Đề 12", "3"), ("q1", "Đề 11", "3"),
    ]
    assert http.get(url + "?knowledge_id=empty").json() == {"topics": [], "questions": []}
    assert http.get(url + "?knowledge_id=unknown").status_code == 404


@pytest.mark.parametrize("enabled", [False, True])
def test_legacy_stt_setting_is_ignored(client, enabled):
    http, _ = client
    with db.get_connection() as conn:
        conn.execute(
            "INSERT INTO account_profile (user_id, data) VALUES ('user-a', ?)",
            (json.dumps({"settings": {"stt": enabled, "manual": False}}),),
        )
    profile = http.get("/api/me").json()
    assert profile["role"] == "student"
    settings = profile["settings"]
    assert "stt" not in settings and settings["manual"] is False
    assert http.patch("/api/me", json={"settings": {"sound": False}}).json()["settings"] == {**settings, "sound": False}


def test_activity_uses_vietnam_dates_and_only_owners_nonempty_answers(client):
    http, creds = client
    answer("user-a", "a1", "q1", "2026-10-01 16:59:00")
    answer("user-a", "a1", "q2", "2026-10-01 17:01:00", correct=False)
    answer("user-a", "a2", "q3", "2026-10-02 17:00:00", value=[False, False])
    answer("user-a", "a2", "blank", "2026-10-03 01:00:00", value="   ")
    answer("user-a", "a2", "empty", "2026-10-03 01:00:00", value=[])
    answer("user-a", "future", "q4", "2026-10-04 01:00:00")
    answer("user-b", "b1", "q5", "2026-10-02 17:00:00")
    with db.get_connection() as conn:
        conn.execute("INSERT INTO history (id, user_id, exam_id, mode) VALUES ('empty-run', 'user-a', 'path:12', 'placement')")

    data = http.get("/api/me?user_id=user-b").json()
    assert data["activity"] == [
        {"date": "2026-10-01", "count": 1},
        {"date": "2026-10-02", "count": 1},
        {"date": "2026-10-03", "count": 1},
    ]
    assert data["streak"] == 3
    assert data["kept_today"] is True
    assert data["week"] == [False, False, False, True, True, True, False]
    assert data["xp"] == 8 + 20
    assert data["daily"][0] == {"id": "insight", "title": "Trả lời đúng 13 câu · +52 XP", "current": 1, "target": 13}
    assert data["joined_at"] == "2026-10-01T16:59:00Z"
    answer("user-a", "a2", "q3", "2026-10-02 17:01:00", value=[False, True])
    assert http.get("/api/me").json()["activity"] == data["activity"]
    creds.decoded = {"sub": "user-b"}
    assert http.get("/api/me").json()["activity"] == [{"date": "2026-10-03", "count": 1}]


def test_selected_timezone_drives_activity_streak_and_review_date(client, monkeypatch):
    from api import router
    from history import main

    http, _ = client
    monkeypatch.setattr(router, "datetime", FixedClock)
    monkeypatch.setattr(main, "datetime", FixedClock)
    answer("user-a", "a", "winter", "2026-01-02 07:30:00")
    answer("user-a", "a", "blank", "2026-10-01 04:00:00", value=" ")
    answer("user-a", "a", "q1", "2026-10-02 06:30:00")
    answer("user-a", "a", "q2", "2026-10-02 07:30:00")
    answer("user-a", "a", "q3", "2026-10-02 20:00:00")
    assert http.get("/api/review").json()["exam_id"] == "review:2026-10-03"
    data = http.patch("/api/me", json={"settings": {"timezone": "America/Los_Angeles"}}).json()
    assert data["activity"] == [
        {"date": "2026-01-01", "count": 1},
        {"date": "2026-10-01", "count": 1},
        {"date": "2026-10-02", "count": 2},
    ]
    assert data["week"] == [False, False, False, True, True, False, False]
    assert data["kept_today"] is True
    assert [task["current"] for task in data["daily"]] == [2, 2]
    assert data["streak"] == http.get("/api/knowledge_graph").json()["streak"] == 2
    assert http.get("/api/review").json()["exam_id"] == "review:2026-10-02"


def test_combo_counts_consecutive_correct_answers_per_vietnam_day(client):
    http, _ = client
    answer("user-a", "c1", "q1", "2026-10-01 01:00:00")
    answer("user-a", "c1", "q2", "2026-10-01 01:01:00")
    answer("user-a", "c1", "q3", "2026-10-01 01:02:00")
    answer("user-a", "c2", "q4", "2026-10-03 01:00:00")
    answer("user-a", "c2", "q5", "2026-10-03 01:01:00", correct=False)
    answer("user-a", "c2", "q6", "2026-10-03 01:02:00")
    answer("user-a", "c2", "q7", "2026-10-03 01:03:00")

    data = http.get("/api/me").json()
    assert data["daily"][1] == {"id": "combo", "title": "Trả lời đúng 3 câu liên tiếp · +30 XP", "current": 2, "target": 3}
    assert data["xp"] == 6 * 4 + 20 + 30
    answer("user-a", "c2", "q8", "2026-10-03 01:04:00")
    data = http.get("/api/me").json()
    assert data["daily"][1]["current"] == 3
    assert data["xp"] == 7 * 4 + 20 + 30 * 2


def test_streak_survives_yesterday_and_resets_after_gap(client):
    http, _ = client
    answer("user-a", "a1", "q1", "2026-10-01 20:00:00")
    answer("user-a", "a2", "q2", "2026-09-30 20:00:00")
    data = http.get("/api/me").json()
    assert data["streak"] == 2
    assert data["kept_today"] is False
    with db.get_connection() as conn:
        conn.execute("DELETE FROM history WHERE id = 'a1'")
    assert http.get("/api/me").json()["streak"] == 0


def test_profile_patch_persists_and_merges_settings_without_changing_activity(client):
    http, creds = client
    answer("user-a", "a1", "q1", "2026-10-03 01:00:00")
    response = http.patch("/api/me", json={"name": "  Gia Bảo  ", "grade": 12, "goal": 8, "avatar": 2, "saved_exam_ids": ["exam"], "settings": {"sound": False, "minutes": 30}})
    assert response.status_code == 200
    response = http.patch("/api/me", json={"settings": {"remind": False, "timezone": "Asia/Tokyo"}})
    data = response.json()
    assert data["name"] == "Gia Bảo"
    assert data["settings"] == {"remind": False, "sound": False, "minutes": 30, "manual": True, "timezone": "Asia/Tokyo"}
    assert data["daily"][0]["target"] == 20
    assert data["activity"] == [{"date": "2026-10-03", "count": 1}]
    assert http.get("/api/me").json() == data
    assert http.patch("/api/me", json={"settings": {"minutes": 10}}).json()["settings"]["timezone"] == "Asia/Tokyo"
    creds.decoded = {"sub": "user-b"}
    other = http.get("/api/me").json()
    assert other["name"] == ""
    assert other["settings"]["sound"] is True
    assert other["settings"]["timezone"] == "Asia/Ho_Chi_Minh"
    assert http.patch("/api/me", json={"settings": {"timezone": "UTC"}}).json()["settings"]["timezone"] == "UTC"


@pytest.mark.parametrize("patch", [
    {"role": "admin"}, {"role": None},
    {"user_id": "user-b"}, {"plan": "pro"}, {"xp": 10000}, {"activity": []},
    {"grade": 9}, {"avatar": 6}, {"name": None}, {"settings": None},
    {"settings": {"minutes": 15}}, {"settings": {"sound": "false"}},
    {"settings": {"timezone": "Asia/Not_A_Zone"}}, {"settings": {"timezone": "+07:00"}},
])
def test_patch_rejects_invalid_values_and_server_owned_fields(client, patch):
    http, _ = client
    assert http.patch("/api/me", json=patch).status_code == 422


def test_plan_is_derived_from_verified_claims_and_auth_is_required(client):
    http, creds = client
    creds.decoded = {"sub": "user-a", "pla": "u:pro"}
    assert http.get("/api/me").json()["plan"] == "pro"
    creds.decoded = {}
    assert http.get("/api/me").status_code == 401
    assert http.patch("/api/me", json={"name": "No owner"}).status_code == 401
    from api import router

    router.app.dependency_overrides.clear()
    assert http.get("/api/me").status_code in (401, 403)
