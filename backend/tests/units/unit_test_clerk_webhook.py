import base64
import hashlib
import hmac
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import BackgroundTasks, HTTPException
from fastapi.testclient import TestClient

import main
from api import account, router
from api.schema import AccountUpdate, CheckRequest, ClassRequest, PracticeRequest, Submission, SubmitRequest
from common.schema import Evaluation, Question
from history import db as history_db, main as history
from knowledge.bank.main import Item
from knowledge.bank import main as bank
from roles.crawler.schema import CrawledDoc, CrawlerRequest, CrawlerResponse
from roles.learner import db as learner_db, service
from roles.teacher.schema import ChatFeedback

SECRET = "whsec_" + base64.b64encode(b"test-secret").decode()


def signed(body: bytes, secret: str = SECRET) -> dict:
    message_id, timestamp = "msg_1", str(int(time.time()))
    key = base64.b64decode(secret.removeprefix("whsec_"))
    signature = base64.b64encode(hmac.new(key, f"{message_id}.{timestamp}.".encode() + body, hashlib.sha256).digest()).decode()
    return {"svix-id": message_id, "svix-timestamp": timestamp, "svix-signature": f"v1,{signature}"}


def rows(path, table: str) -> list[str]:
    with path() as conn:
        return sorted(row[0] for row in conn.execute(f"SELECT user_id FROM {table}"))


def test_deleted_clerk_user_loses_all_their_data(tmp_path, monkeypatch):
    monkeypatch.setattr(history_db, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(learner_db, "DB_PATH", tmp_path / "learner.db")
    monkeypatch.setattr(router, "CLERK_WEBHOOK_SECRET", SECRET)
    monkeypatch.setattr(main, "crawl_requests", lambda *args, **kwargs: [])
    monkeypatch.setattr(main, "source_urls", set)
    monkeypatch.setattr(router, "graded", {"gone": router.GradingStatus(), "kept": router.GradingStatus()})
    learner_db.init_db()

    for user_id in ("gone", "kept"):
        created = history.start_history("exam", "exam", 10, user_id=user_id, history_id=user_id)
        history.save_answer(created.history_id, "q1", "A", Evaluation(score=0.25, correct=True, feedback="Đúng."), max_score=0.25)
        main.stock_practice("topic", user_id, history_id=created.history_id, knowledge_id="k")
        history.save_chat_feedback(user_id, ChatFeedback(
            reply_id="a" * 96, question_id="q1", prompt="1 + 1?", response="2", rating="up",
        ), "test")
        with history_db.get_connection() as conn:
            conn.execute("INSERT INTO account_profile (user_id) VALUES (?)", (user_id,))
            conn.execute("INSERT INTO crawl_queue (user_id, url, grade) VALUES (?, 'https://a', 12)", (user_id,))
        with learner_db.get_connection() as conn:
            conn.execute("INSERT INTO knowledge_state (user_id, knowledge_id) VALUES (?, 'k')", (user_id,))
            conn.execute("INSERT INTO mastery_history VALUES (?, '', 'k', '2026-01', 0.5)", (user_id,))
            conn.execute("INSERT INTO error_state (user_id, knowledge_id, type, error_type) VALUES (?, 'k', 'overall', 'algebra_error')", (user_id,))

    client = TestClient(router.app)
    body = json.dumps({"type": "user.deleted", "data": {"id": "gone"}}).encode()

    assert client.post("/api/clerk/webhook", content=body, headers=signed(body, "whsec_" + base64.b64encode(b"other").decode())).status_code == 401
    assert rows(history_db.get_connection, "history") == ["gone", "kept"]

    assert client.post("/api/clerk/webhook", content=body, headers=signed(body)).status_code == 200
    assert set(router.graded) == {"kept"}
    for table in ("history", "account_profile", "crawl_queue", "chat_feedback"):
        assert rows(history_db.get_connection, table) == ["kept"]
    for table in ("knowledge_state", "mastery_history", "error_state"):
        assert rows(learner_db.get_connection, table) == ["kept"]
    with history_db.get_connection() as conn:
        for table in ("history_question", "history_stock"):
            assert [row[0] for row in conn.execute(f"SELECT history_id FROM {table}")] == ["kept"]


def test_deleting_class_owner_only_removes_private_tags_and_weekly_records_for_owned_classes(tmp_path, monkeypatch):
    monkeypatch.setattr(history_db, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(learner_db, "DB_PATH", tmp_path / "learner.db")
    monkeypatch.setattr(router, "CLERK_WEBHOOK_SECRET", SECRET)
    rooms = {}
    for teacher in ("first", "second"):
        account.save_account(teacher, AccountUpdate(role="teacher"))
        room = account.create_class(teacher, ClassRequest(name="12A", grade=12, teacher_name=teacher))
        rooms[teacher] = room["id"]
        paper = f"assignment:{teacher}"
        private = f"{paper}:1"
        account.save_assignment(teacher, room["id"], paper, "Test", 10,
                                [{"id": private}, {"id": "shared"}], {private: ["DAO_HAM"]})
        for student in ("left", "active"):
            account.invited_class(student, room["invite_code"], student)
            service.process_attempt(private, correct=True, user_id=student, class_id=room["id"])

    with learner_db.get_connection() as conn:
        conn.execute("INSERT INTO question_knowledge VALUES ('shared', 'DAO_HAM')")
    history.start_history("assignment:first", "exam", user_id="active")
    history.delete_user_history("left")
    service.delete_user_knowledge("left")
    assert rows(learner_db.get_connection, "mastery_history") == ["active"] * 3
    assert service.knowledge_of(["assignment:first:1"]) == {"assignment:first:1": ["DAO_HAM"]}

    client = TestClient(router.app)
    body = json.dumps({"type": "user.deleted", "data": {"id": "first"}}).encode()
    for _ in range(2):
        assert client.post("/api/clerk/webhook", content=body, headers=signed(body)).status_code == 200
    with history_db.get_connection() as conn:
        assert [r[0] for r in conn.execute("SELECT teacher_id FROM classes")] == ["second"]
        assert [r[0] for r in conn.execute("SELECT student_id FROM class_members")] == ["active"]
        assert [r[0] for r in conn.execute("SELECT id FROM class_assignments")] == ["assignment:second"]
    assert rows(history_db.get_connection, "history") == ["active"]
    with learner_db.get_connection() as conn:
        assert {r[0] for r in conn.execute("SELECT question_id FROM question_knowledge")} == {"shared", "assignment:second:1"}
        assert {r[0] for r in conn.execute("SELECT class_id FROM mastery_history")} == {"", rooms["second"]}


@pytest.fixture
def delete(tmp_path, monkeypatch):
    monkeypatch.setattr(history_db, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(learner_db, "DB_PATH", tmp_path / "learner.db")
    monkeypatch.setattr(router, "CLERK_WEBHOOK_SECRET", SECRET)
    monkeypatch.setattr(router, "graded", {})
    monkeypatch.setattr(router, "submitting", {})
    monkeypatch.setattr(main, "grading", {})
    monkeypatch.setattr(main, "restock_concept", lambda *a, **kw: (None, None))
    item = Item(id="q", type="multiple_choice", number="1", content="1+1?", source_title="QA",
                source_url="test", solution="Chọn A.")
    monkeypatch.setattr(router, "items_of", lambda ids: [item.model_dump()])
    monkeypatch.setattr(router, "find_item", lambda qid: item)
    learner_db.init_db()
    with learner_db.get_connection() as conn:
        conn.execute("INSERT INTO question_knowledge VALUES ('q', 'k')")
    history_db.init_db()
    with history_db.get_connection() as conn:
        conn.execute("INSERT INTO account_profile (user_id) VALUES ('gone')")
    body = json.dumps({"type": "user.deleted", "data": {"id": "gone"}}).encode()
    with TestClient(router.app) as client:
        def send():
            assert client.post("/api/clerk/webhook", content=body, headers=signed(body)).status_code == 200
        yield send


def submit(user_id, exam_id, *, guest=False):
    tasks = BackgroundTasks()
    request = SubmitRequest(exam_id=exam_id, attempt_id=uuid4(), guest=guest,
                            answers=[Submission(question_id="q", student_answer="A")])
    router.post_exam_submit(request, tasks, SimpleNamespace(decoded={"sub": user_id}))
    task, = tasks.tasks
    return task


def test_delete_while_looking_up_attempt_never_queues_the_answer(delete, monkeypatch):
    started, resume = Event(), Event()
    lookup = router.grading_history

    def delayed(*args):
        started.set()
        assert resume.wait(5)
        return lookup(*args)

    monkeypatch.setattr(router, "grading_history", delayed)
    tasks = BackgroundTasks()
    request = SubmitRequest(exam_id="old", attempt_id=uuid4(), answers=[Submission(question_id="q", student_answer="QA")])
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(router.post_exam_submit, request, tasks, SimpleNamespace(decoded={"sub": "gone"}))
        assert started.wait(5)
        delete()
        delete()
        resume.set()
        with pytest.raises(HTTPException) as cancelled:
            pending.result(timeout=5)
        assert cancelled.value.status_code == 410
    assert not tasks.tasks and not router.submitting and not main.grading


def test_grade_worker_checks_deletion_from_another_connection(delete, monkeypatch):
    task = submit("gone", "old")
    monkeypatch.setattr(router, "grade", Mock())
    history.delete_user_history("gone")  # No notification to this worker's cache.
    task.func(*task.args, **task.kwargs)
    router.grade.assert_not_called()
    assert not router.submitting and not main.grading and not router.graded


@pytest.mark.parametrize("phase", ["queued", "planning", "writing", "indexing"])
def test_deleted_practice_request_cannot_publish_its_topic(tmp_path, delete, monkeypatch, phase):
    started, resume = Event(), Event()
    marker = "Chủ đề của QA"
    creds = SimpleNamespace(decoded={"sub": "gone"})
    request = PracticeRequest(request=marker)
    background = BackgroundTasks()
    monkeypatch.setattr(router, "stocked_count", lambda *a, **kw: 0)
    monkeypatch.setattr(router, "practice_sets", lambda *a: [])
    monkeypatch.setattr(main, "ARTIFACTS", tmp_path)
    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "item_bank.jsonl")
    monkeypatch.setattr(main, "stocked_count", Mock(return_value=0))
    monkeypatch.setattr(main, "write_questions", Mock(return_value=[Question(number="1", type="short_answer", content="2+3?", solution="5")]))
    monkeypatch.setattr(main, "tagger", Mock())
    router.post_practice_update(request, background, creds)
    task, = background.tasks

    if phase == "queued":
        delete()
        task.func(*task.args, **task.kwargs)
    else:
        name = {"planning": "stocked_count", "writing": "write_questions", "indexing": "item_bank"}[phase]
        original = getattr(main, name)

        def delayed(*args, **kwargs):
            started.set()
            assert resume.wait(5)
            return original(*args, **kwargs)

        monkeypatch.setattr(main, name, delayed)
        with ThreadPoolExecutor() as pool:
            work = pool.submit(task.func, *task.args, **task.kwargs)
            assert started.wait(5)
            delete()
            resume.set()
            work.result(timeout=5)

    if phase in ("queued", "planning"):
        main.write_questions.assert_not_called()
    main.tagger.assert_not_called()
    assert main.progress is None and not bank.ITEM_BANK_PATH.exists()
    files = list(tmp_path.rglob("refined.json"))
    assert len(files) == int(phase == "indexing")
    assert all(marker not in str(path) + path.read_text() for path in files)
    with pytest.raises(HTTPException) as stale:
        router.post_practice_update(request, BackgroundTasks(), creds)
    assert stale.value.status_code == 410


@pytest.mark.parametrize("phase", ["queued", "grading", "error", "key", "practice"])
def test_deleted_attempt_cannot_write_or_clear_a_new_submission(delete, monkeypatch, phase):
    started, resume = Event(), Event()
    verdict = Evaluation(score=0.25, correct=True, feedback="Đúng.")
    grade_by_key = router.grade_by_key

    def grade(submissions, *args, user_id, **kwargs):
        if user_id == "gone" and not started.is_set():
            started.set()
            assert resume.wait(5)
            if phase == "error":
                raise RuntimeError("offline")
        return grade_by_key(submissions, [verdict], user_id=user_id, defer_learning=True)

    monkeypatch.setattr(router, "grade", grade)
    monkeypatch.setattr(router, "grade_by_key", grade)
    with ThreadPoolExecutor() as pool:
        if phase == "key":
            old = pool.submit(submit, "gone", "old", guest=True)
        elif phase == "practice":
            attempt = history.start_history("old", user_id="gone")
            check = CheckRequest(history_id=attempt.history_id, question_id="q", student_answer="A")
            old = pool.submit(router.post_practice_check, check, SimpleNamespace(decoded={"sub": "gone"}))
        else:
            task = submit("gone", "old")
            if phase != "queued":
                old = pool.submit(task.func, *task.args, **task.kwargs)

        if phase != "queued":
            assert started.wait(5)
        delete()
        assert "gone" not in main.grading and "gone" not in router.submitting
        other = submit("kept", "other")
        other.func(*other.args, **other.kwargs)
        account.save_account("new-id", AccountUpdate(role="student"))
        new = submit("new-id", "new")
        delete()  # A retry of the same event after re-registration.
        resume.set()
        if phase == "queued":
            task.func(*task.args, **task.kwargs)
            assert not started.is_set()
        elif phase in ("key", "practice"):
            with pytest.raises(HTTPException) as cancelled:
                old.result(timeout=5)
            assert cancelled.value.status_code == (410 if phase == "key" else 404)
        else:
            old.result(timeout=5)

    assert set(router.graded) == {"kept"}
    assert main.grading == {"new-id": "new"} and router.submitting["new-id"].exam_id == "new"
    assert rows(history_db.get_connection, "account_profile") == ["new-id"]
    assert rows(history_db.get_connection, "history") == ["kept"]
    for table in ("knowledge_state", "mastery_history"):
        assert set(rows(learner_db.get_connection, table)) == {"kept"}
    new.func(*new.args, **new.kwargs)
    assert router.graded["new-id"].result.exam_id == "new"
    assert rows(history_db.get_connection, "history") == ["kept", "new-id"]
    assert rows(history_db.get_connection, "deleted_user") == ["gone"]
    with pytest.raises(HTTPException) as stale:
        submit("gone", "old")
    assert stale.value.status_code == 410


def test_deletion_waits_for_a_write_that_started_first(delete, monkeypatch):
    saving, deleting, resume = Event(), Event(), Event()
    save_learning, delete_account = main.save_learning, router.delete_account

    def pause_write(*args):
        save_learning(*args)
        saving.set()
        assert resume.wait(5)

    def start_deleting(*args):
        deleting.set()
        delete_account(*args)

    monkeypatch.setattr(main, "save_learning", pause_write)
    monkeypatch.setattr(router, "delete_account", start_deleting)
    with ThreadPoolExecutor() as pool:
        grading = pool.submit(submit, "gone", "old", guest=True)
        assert saving.wait(5)
        deletion = pool.submit(delete)
        assert deleting.wait(5)
        resume.set()
        try:
            grading.result(timeout=5)
        except HTTPException as cancelled:
            assert cancelled.status_code == 410
        deletion.result(timeout=5)
    assert not router.graded and not main.grading and not router.submitting
    assert not rows(history_db.get_connection, "history")
    assert not rows(learner_db.get_connection, "knowledge_state")


def test_failed_delete_can_retry_the_same_event(delete):
    submit("gone", "old", guest=True)
    with history_db.get_connection() as conn:
        conn.execute("""CREATE TRIGGER fail_delete BEFORE DELETE ON history
                        BEGIN SELECT RAISE(ABORT, 'offline'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        delete()
    assert rows(history_db.get_connection, "history") == ["gone"]
    assert rows(learner_db.get_connection, "knowledge_state")
    assert "gone" in router.graded
    with history_db.get_connection() as conn:
        conn.execute("DROP TRIGGER fail_delete")
    delete()
    assert not rows(history_db.get_connection, "history")
    assert not rows(learner_db.get_connection, "knowledge_state")
    assert not router.graded


def test_deletion_after_commit_cannot_publish_the_result(delete, monkeypatch):
    committed, resume = Event(), Event()
    record = router.recorded

    def delayed(*args):
        result = record(*args)
        committed.set()
        assert resume.wait(5)
        return result

    monkeypatch.setattr(router, "recorded", delayed)
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(submit, "gone", "old", guest=True)
        assert committed.wait(5)
        assert rows(history_db.get_connection, "history") == ["gone"]
        delete()
        resume.set()
        with pytest.raises(HTTPException) as cancelled:
            pending.result(timeout=5)
        assert cancelled.value.status_code == 410
    assert not router.graded and not rows(history_db.get_connection, "history")


def test_earlier_connection_cannot_restore_chat_feedback(delete):
    with history_db.get_connection() as conn:
        delete()
        with pytest.raises(sqlite3.IntegrityError, match="account deleted"):
            conn.execute("""
                INSERT INTO chat_feedback (user_id, reply_id, question_id, prompt, response, model, rating, reasons, details)
                VALUES ('gone', 'r', 'q', '1 + 1', '2', 'test', 'up', '[]', '')
            """)
    assert not rows(history_db.get_connection, "chat_feedback")


def test_late_placement_decision_cannot_recreate_history(delete, monkeypatch):
    started, resume = Event(), Event()

    def placement(*args):
        started.set()
        assert resume.wait(5)
        return {"placement": {"done": True, "start": "old"}}

    monkeypatch.setattr(router, "quest", placement)
    with ThreadPoolExecutor() as pool:
        task = pool.submit(router.get_quest, SimpleNamespace(decoded={"sub": "gone"}))
        assert started.wait(5)
        delete()
        resume.set()
        with pytest.raises(sqlite3.IntegrityError, match="account deleted"):
            task.result(timeout=5)
    assert not rows(history_db.get_connection, "history")


@pytest.mark.parametrize("pause", ["crawl", "queue_docs"])
def test_deletion_during_crawl_drops_the_queue_and_stock_marker(delete, monkeypatch, pause):
    started, resume = Event(), Event()
    request = CrawlerRequest(grade=12, concept="Đạo hàm")

    def delayed(*args):
        started.set()
        assert resume.wait(5)
        return original(*args)

    result = CrawlerResponse(request=request, query="q", docs=[CrawledDoc(url="a.pdf")], missing=0)
    monkeypatch.setattr(main, "crawl", lambda _: result)
    original = getattr(main, pause)
    monkeypatch.setattr(main, pause, delayed)
    monkeypatch.setattr(main, "source_urls", set)
    monkeypatch.setattr(main, "crawl_requests", lambda *a, **kw: [request])
    history.start_history("exam", "exam", user_id="gone", history_id="attempt")
    with ThreadPoolExecutor() as pool:
        old = pool.submit(main.stock_practice, request.concept, "gone", history_id="attempt", knowledge_id="k")
        assert started.wait(5)
        assert router.practice_status("gone").concept == request.concept
        delete()
        assert router.practice_status("gone").concept is None
        resume.set()
        old.result(timeout=5)
    main.ingest(request, "kept")
    assert rows(history_db.get_connection, "crawl_queue") == ["kept"]
    with history_db.get_connection() as conn:
        assert not conn.execute("SELECT * FROM history_stock").fetchall()


@pytest.mark.parametrize("method,action", [("GET", "account_of"), ("PATCH", "save_account"), ("POST", "invited_class")])
def test_held_profile_or_join_cannot_restore_deleted_account(delete, monkeypatch, method, action):
    account.save_account("teacher", AccountUpdate(role="teacher"))
    room = account.create_class("teacher", ClassRequest(name="12A", grade=12, teacher_name="QA"))
    started, resume = Event(), Event()
    original = getattr(router, action)

    def delayed(*args):
        started.set()
        assert resume.wait(5)
        return original(*args)

    monkeypatch.setattr(router, action, delayed)
    monkeypatch.setitem(router.app.dependency_overrides, router.clerk_guard, lambda: SimpleNamespace(decoded={"sub": "gone"}))
    path = "/api/classes/join" if method == "POST" else "/api/me"
    data = {"POST": {"code": room["invite_code"], "student_name": "QA"}, "PATCH": {"name": "QA"}}
    with TestClient(router.app) as client, ThreadPoolExecutor() as pool:
        pending = pool.submit(client.request, method, path, json=data.get(method))
        assert started.wait(5)
        delete()
        delete()
        resume.set()
        assert pending.result(timeout=5).status_code == 410
    assert rows(history_db.get_connection, "account_profile") == ["teacher"]
    with history_db.get_connection() as conn:
        assert not conn.execute("SELECT * FROM class_members").fetchall()


@pytest.mark.parametrize("removed", ["teacher", "student", "membership"])
def test_assignment_must_still_belong_to_the_student_at_commit(delete, monkeypatch, removed):
    teacher = "gone" if removed == "teacher" else "teacher"
    student = "gone" if removed == "student" else "student"
    account.save_account(teacher, AccountUpdate(role="teacher"))
    room = account.create_class(teacher, ClassRequest(name="12A", grade=12, teacher_name="QA"))
    account.invited_class(student, room["invite_code"], "QA")
    account.save_assignment(teacher, room["id"], "assignment:quiz", "Quiz", 10, router.items_of({"q"}), {})
    started, resume = Event(), Event()
    record = router.recorded

    def delayed(*args):
        started.set()
        assert resume.wait(5)
        return record(*args)

    monkeypatch.setattr(router, "recorded", delayed)
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(submit, student, "assignment:quiz")
        assert started.wait(5)
        if removed == "membership":
            account.remove_class_member(student, room["id"], "me")
        else:
            delete()
            delete()
        resume.set()
        with pytest.raises(HTTPException) as cancelled:
            pending.result(timeout=5)
        assert cancelled.value.status_code == 404
    assert not rows(history_db.get_connection, "history")
    assert not rows(learner_db.get_connection, "knowledge_state")
    assert not rows(learner_db.get_connection, "mastery_history")
    assert service.knowledge_of(["q"]) == {"q": ["k"]}
    assert not router.graded
