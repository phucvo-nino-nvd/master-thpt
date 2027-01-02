from __future__ import annotations

from contextvars import ContextVar
from threading import Barrier

import pytest

from roles.crawler.schema import CrawledDoc, CrawlerRequest, CrawlerResponse
from roles.learner import main as learner
from history import db, main as history

import main


@pytest.fixture
def history_db(database_paths):
    db.init_db()


def crawled(*urls: str) -> CrawlerResponse:
    return CrawlerResponse(
        request=CrawlerRequest(grade=12, concept="Đạo hàm"),
        query="q",
        docs=[CrawledDoc(url=url, title=url.upper(), score=0.5) for url in urls],
        missing=0,
    )


def test_run_reports_each_node_in_order():
    seen: list[str] = []

    def first(state):
        return {"first": True}

    def second(state):
        return {"second": True}

    state = main.run((first, second), {}, seen.append)

    assert seen == ["first", "second"]
    assert state == {"first": True, "second": True}


def test_stock_practice_publishes_progress_then_clears(monkeypatch):
    snapshots: list[dict] = []

    monkeypatch.setattr(main, "solved_question_ids", lambda: set())
    monkeypatch.setattr(main, "source_urls", lambda: [])
    monkeypatch.setattr(
        main,
        "crawl_requests",
        lambda solved, urls, concept: [CrawlerRequest(grade=12, concept="A"), CrawlerRequest(grade=12, concept="B")],
    )

    def fake_ingest(request, on_node=None):
        for stage in ("crawler_agent", "parser_agent", "item_bank"):
            on_node(stage)
            snapshots.append(dict(main.progress))

        return {}

    monkeypatch.setattr(main, "ingest", fake_ingest)

    main.stock_practice("Đạo hàm")

    assert main.progress is None
    assert [(shot["stage"], shot["step"]) for shot in snapshots] == [
        ("crawler_agent", 1),
        ("parser_agent", 1),
        ("item_bank", 1),
        ("crawler_agent", 2),
        ("parser_agent", 2),
        ("item_bank", 2),
    ]
    assert {shot["concept"] for shot in snapshots} == {"Đạo hàm"}
    assert {shot["total"] for shot in snapshots} == {2}


def test_mapped_runs_tasks_concurrently_in_separate_contexts():
    marker = ContextVar("marker", default="unset")
    marker.set("parent")

    barrier = Barrier(4, timeout=5)

    def slow(item: int) -> tuple[int, str]:
        barrier.wait()

        return item, marker.get()

    assert main.mapped(slow, range(4)) == [(index, "parent") for index in range(4)]


def test_manual_mode_queues_urls_until_approved(history_db, monkeypatch):
    parsed: list[list[str]] = []

    monkeypatch.setattr(main, "crawl", lambda request: crawled("a.pdf", "b.pdf"))
    monkeypatch.setattr(
        main,
        "parse_question",
        lambda crawled: parsed.append([doc.url for doc in crawled.docs]) or [],
    )

    main.ingest(CrawlerRequest(grade=12, concept="Đạo hàm"), "user-a")

    assert parsed == []
    assert [doc.url for doc in history.queued_docs("user-a")[0].docs] == ["a.pdf", "b.pdf"]

    history.drop_doc("a.pdf", "user-a")
    main.approve("b.pdf", "user-a")

    assert parsed == [["b.pdf"]]
    assert history.queued_docs("user-a") == []
    assert main.progress is None


def test_queue_keeps_one_row_per_url(history_db):
    history.queue_docs(crawled("a.pdf"), "user-a")
    history.queue_docs(crawled("a.pdf", "b.pdf"), "user-a")

    assert [doc.url for doc in history.queued_docs("user-a")[0].docs] == ["a.pdf", "b.pdf"]


def test_queue_and_mode_belong_to_each_user(history_db, monkeypatch):
    from api.account import save_account, settings_of
    from api.schema import AccountUpdate

    parsed: list[list[str]] = []

    monkeypatch.setattr(main, "crawl", lambda request: crawled("a.pdf"))
    monkeypatch.setattr(
        main,
        "parse_question",
        lambda crawled: parsed.append([doc.url for doc in crawled.docs]) or [],
    )
    save_account("user-b", AccountUpdate.model_validate({"settings": {"manual": False}}))

    main.ingest(CrawlerRequest(grade=12, concept="Đạo hàm"), "user-a")
    main.ingest(CrawlerRequest(grade=12, concept="Đạo hàm"), "user-b")

    assert settings_of("user-a").manual and not settings_of("user-b").manual
    assert [doc.url for doc in history.queued_docs("user-a")[0].docs] == ["a.pdf"]
    assert history.queued_docs("user-b") == []
    assert parsed == [["a.pdf"]]

    history.drop_doc("a.pdf", "user-b")
    main.approve("a.pdf", "user-b")

    assert parsed == [["a.pdf"]]
    assert [doc.url for doc in history.queued_docs("user-a")[0].docs] == ["a.pdf"]


def practice_request(monkeypatch, stocked: int):
    from types import SimpleNamespace

    from fastapi import BackgroundTasks

    from api import router
    from api.schema import PracticeRequest

    monkeypatch.setattr(router, "solved_question_ids", lambda user_id: set())
    monkeypatch.setattr(router, "stocked_count", lambda query, solved, user_id: stocked)
    monkeypatch.setattr(router, "practice_sets", lambda user_id, query: [])
    monkeypatch.setattr(router, "node_map", lambda: {"a": {"name": "Tích phân", "introduced_grade": 12}})
    monkeypatch.setattr(main, "crawl", lambda request: pytest.fail("crawler must not run"))
    background = BackgroundTasks()
    update = router.post_practice_update(PracticeRequest(request=" tích phân "), background, SimpleNamespace(decoded={"sub": "user-a"}))

    return update, background


def test_practice_request_reuses_bank_when_stocked(history_db, monkeypatch):
    update, background = practice_request(monkeypatch, main.MIN_QUESTIONS)

    assert update.authoring is False
    assert background.tasks == []


def test_practice_request_goes_straight_to_author_when_lacking(history_db, monkeypatch):
    update, background = practice_request(monkeypatch, main.MIN_QUESTIONS - 1)

    assert update.authoring is True
    assert [(task.func, task.args) for task in background.tasks] == [(main.author_practice, ("tích phân", 12, "user-a"))]


def test_practice_request_requires_pro(database_paths, monkeypatch):
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from api import router

    monkeypatch.setattr(router, "author_practice", lambda *args: pytest.fail("free users must not reach author"))
    creds = SimpleNamespace(decoded={"sub": "user-a"})
    router.app.dependency_overrides[router.clerk_guard] = lambda: creds

    try:
        with TestClient(router.app) as http:
            response = http.post("/api/practice/update", json={"request": "tích phân"})
    finally:
        router.app.dependency_overrides.clear()

    assert response.status_code == 402


def test_author_practice_runs_author_then_bank(history_db, monkeypatch):
    seen: list[tuple[str, str]] = []

    def author_agent(state):
        seen.append(("author_agent", main.progress["stage"]))

    def item_bank(state):
        seen.append(("item_bank", state["request"].concept))

    monkeypatch.setattr(main, "author_agent", author_agent)
    monkeypatch.setattr(main, "item_bank", item_bank)

    main.author_practice("Tích phân", 12, "user-a")

    assert seen == [("author_agent", "author_agent"), ("item_bank", "Tích phân")]
    assert main.progress is None


@pytest.mark.parametrize("topic,code,label", [
    ("tich phan", "tich-phan", "Tích phân"),
    ("Tích phân của QA", "toan-lop-12", "Toán lớp 12"),
])
def test_author_uses_only_public_topic_metadata(history_db, tmp_path, monkeypatch, topic, code, label):
    from common.schema import Document, Question
    from knowledge.bank import main as bank

    monkeypatch.setattr(main, "ARTIFACTS", tmp_path)
    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "item_bank.jsonl")
    monkeypatch.setattr(main, "stocked_count", lambda *a, **kw: 0)
    question = Question(number="1", type="short_answer", content="Giá trị của 2 + 3 bằng bao nhiêu?", solution="5")
    monkeypatch.setattr(main, "write_questions", lambda *a: [question])
    result = main.author_agent({"user_id": "student", "request": CrawlerRequest(grade=12, concept=topic)})
    path, = result["refined_paths"]
    document = Document.model_validate_json(path.read_bytes())
    item, = bank.build_item_bank(document)
    assert item.source_title == f"Câu tự sinh: {label}"
    assert item.source_url == f"generated://{code}"
    assert path == tmp_path / "data" / document.title / "refined.json"
    assert "của QA" not in str(path) + bank.ITEM_BANK_PATH.read_text()


def test_busy_pipeline_rejects_new_request_instead_of_dropping_it(history_db, monkeypatch):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from api import router

    creds = SimpleNamespace(decoded={"sub": "owner", "pla": "u:pro"})
    monkeypatch.setitem(router.app.dependency_overrides, router.clerk_guard, lambda: creds)
    monkeypatch.setattr(router, "solved_question_ids", lambda user_id: set())
    monkeypatch.setattr(router, "stocked_count", lambda *args, **kwargs: 0)

    with TestClient(router.app) as client:
        with main.practice_progress("Đạo hàm", "author_agent", 1, user_id="owner"):
            for user_id in ("owner", "other"):
                creds.decoded["sub"] = user_id
                status = client.get("/api/practice/status").json()
                if user_id == "owner":
                    assert status == {"concept": "Đạo hàm", "stage": "author_agent", "step": 1, "total": 1}
                else:
                    assert status == {"concept": None, "stage": "busy", "step": 0, "total": 0}
                for response in (
                    client.post("/api/practice/update", json={"request": "Tích phân"}),
                    client.post("/api/ingest/approve", params={"url": "paper.pdf"}),
                ):
                    assert response.status_code == 409
                    assert ("Đạo hàm" in response.json()["detail"]) == (user_id == "owner")
        assert client.get("/api/practice/status").json() == router.PracticeStatus().model_dump()


def test_restock_targets_the_weakest_node_just_graded(monkeypatch):
    nodes = {"a": {"name": "Đạo hàm"}, "b": {"name": "Tích phân"}}
    monkeypatch.setattr(learner, "requires", lambda: (nodes, []))
    monkeypatch.setattr(learner, "get_mastery", lambda key, user_id: {"a": 0.2, "b": 0.7}[key])

    assert learner.restock_concept({"a", "b", "unmapped"}, user_id="me") == ("a", "Đạo hàm")
    assert learner.restock_concept(set(), user_id="me") == (None, None)


def test_check_question_publishes_grading_then_clears(history_db, monkeypatch):
    from types import SimpleNamespace

    from api import router
    from api.schema import CheckRequest

    seen: list[dict[str, str]] = []

    monkeypatch.setattr(router, "submission_of", lambda question_id, answer: {"item": None})
    monkeypatch.setattr(router, "maximum_score", lambda item: 1)
    monkeypatch.setattr(router, "get_history", lambda history_id, **kwargs: SimpleNamespace(exam_id="node-1", mode="practice", questions=[]))
    monkeypatch.setattr(router, "save_answer", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        router,
        "grade",
        lambda submissions, **kwargs: seen.append(dict(main.grading)) or {"evaluations": ["graded"]},
    )

    request = CheckRequest(history_id="h1", question_id="q1", student_answer="3")

    assert router.post_practice_check(request, SimpleNamespace(decoded={"sub": "student"})) == "graded"
    assert seen == [{"student": "node-1"}]
    assert main.grading == {}


def test_practice_verification_failure_allows_retry_without_saving_a_guess(history_db, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from fastapi import HTTPException
    from api import router
    from api.schema import CheckRequest
    from common.schema import Evaluation
    from knowledge.bank.main import Item

    item = Item(id="q", number="1", source_title="QA", source_url="qa", type="multiple_choice", content="Tính tổng.")
    request = CheckRequest(history_id="h", question_id="q", student_answer="A")
    user = SimpleNamespace(decoded={"sub": "student"})
    result = Evaluation(correct=True, score=0.25, feedback="Đúng.")
    monkeypatch.setattr(router, "find_item", lambda _: item)
    monkeypatch.setattr(router, "get_history", lambda *a, **kw: SimpleNamespace(exam_id="quiz", mode="review", questions=[]))
    monkeypatch.setattr(main, "evaluate", Mock(return_value=result))
    monkeypatch.setattr(main, "verify", Mock(side_effect=[RuntimeError("offline"), result]))
    monkeypatch.setattr(main, "save_solution", Mock())
    monkeypatch.setattr(main, "learner_agent", Mock(return_value={}))
    monkeypatch.setattr(router, "save_answer", Mock())
    with pytest.raises(HTTPException) as failure:
        router.post_practice_check(request, user)
    assert failure.value.status_code == 503 and "thử" in failure.value.detail
    assert "student" not in main.grading
    router.save_answer.assert_not_called()
    main.learner_agent.assert_not_called()
    assert router.post_practice_check(request, user) == result
    router.save_answer.assert_called_once_with("h", "q", "A", result, max_score=0.25, connection=None)


@pytest.mark.parametrize("mode", ["practice", "review"])
def test_practice_creation_reuses_one_history_per_attempt(history_db, mode):
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace
    from uuid import uuid4
    from fastapi import HTTPException
    from api import router
    from history.schema import HistoryRequest

    user = SimpleNamespace(decoded={"sub": "student"})
    request = HistoryRequest(exam_id="quiz", mode=mode)
    attempt = uuid4()
    barrier = Barrier(2, timeout=5)

    def create():
        barrier.wait()
        return router.post_history(request, user, attempt).history_id

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = [pool.submit(create) for _ in range(2)]
    history_id = first.result()
    assert second.result() == router.post_history(request, user, attempt).history_id == history_id
    for change in ({"exam_id": "other"}, {"mode": "review" if mode == "practice" else "practice"}):
        with pytest.raises(HTTPException) as conflict:
            router.post_history(request.model_copy(update=change), user, attempt)
        assert conflict.value.status_code == 409
    assert len(history.list_history(user_id="student")) == 1
    assert router.post_history(request, SimpleNamespace(decoded={"sub": "other"}), attempt).history_id != history_id
    assert router.post_history(request, user, uuid4()).history_id != history_id


def test_history_retry_preserves_original_request_body(database_paths, monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4
    from fastapi.testclient import TestClient
    from api import router

    user = SimpleNamespace(decoded={"sub": "student"})
    monkeypatch.setitem(router.app.dependency_overrides, router.clerk_guard, lambda: user)
    body = {"exam_id": "test", "mode": "practice"}
    headers = {"Idempotency-Key": str(uuid4())}
    with TestClient(router.app) as client:
        first = client.post("/api/history", json=body, headers=headers)
        assert first.status_code == 200
        assert client.post("/api/history", json=body, headers=headers).json() == first.json()
        assert client.post("/api/history", json=body).json()["history_id"] != first.json()["history_id"]
        assert client.post("/api/history", json=body, headers={"Idempotency-Key": "bad"}).status_code == 422


def test_practice_retry_returns_only_the_owners_saved_result(history_db, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from fastapi import HTTPException
    from api import router
    from api.schema import CheckRequest
    from common.schema import Evaluation

    result = Evaluation(correct=True, score=0.25, feedback="Đúng.")
    request = CheckRequest(
        history_id=history.start_history("quiz", user_id="student", answers=[("q", "A", result, 0.25)]).history_id,
        question_id="q", student_answer="A",
    )
    user = SimpleNamespace(decoded={"sub": "student"})
    monkeypatch.setattr(router, "grade", Mock())
    assert router.post_practice_check(request, user) == result
    with pytest.raises(HTTPException) as denied:
        router.post_practice_check(request, SimpleNamespace(decoded={"sub": "other"}))
    assert denied.value.status_code == 404
    with pytest.raises(HTTPException) as changed:
        router.post_practice_check(request.model_copy(update={"student_answer": "B"}), user)
    assert changed.value.status_code == 409
    router.grade.assert_not_called()
