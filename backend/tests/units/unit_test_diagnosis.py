from types import SimpleNamespace
from unittest.mock import Mock
from fastapi.testclient import TestClient
from langsmith import tracing_context
from typesafe_sdk import TypeSafeError

import pytest

from api import router
from common.schema import Evaluation
from history import db as history_db, main as history
from knowledge.bank.main import Item
from roles.learner import db, main as learner
from roles.learner.service import get_mastery
from roles.teacher.rubric import key_evaluation


URL = "/api/learner/diagnose"
TANGENT = "VIET_PHUONG_TRINH_TIEP_TUYEN"
EXPLANATION = {"question_id": "q1", "transcript": "Em tính đạo hàm của x³ là 3x."}


def result(concept, confidence=0.95):
    return SimpleNamespace(
        choices={
            "error_type": SimpleNamespace(choice="wrong_formula", confidence=0.9),
            "knowledge_id": SimpleNamespace(choice=concept, confidence=confidence),
        },
        nouls={"identifiable": SimpleNamespace(noul=1.0)},
        scores={"clarity": SimpleNamespace(score=2.0)},
    )


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.setattr(router, "graded", {})
    monkeypatch.setattr(router, "stock_practice", Mock())
    monkeypatch.setattr(history_db, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "learner.db")
    db.init_db()
    history_id = history.start_history("exam", user_id="me").history_id
    for qid in ("q1", "q2", "q3", "correct"):
        evaluation = Evaluation(correct=qid == "correct", score=float(qid == "correct"), feedback="Đã chấm.")
        history.save_answer(history_id, qid, "3x", evaluation, max_score=1)
    with db.get_connection() as conn:
        conn.executemany("INSERT INTO question_knowledge VALUES (?, ?)", [
            ("q1", TANGENT), ("q2", "TICH_PHAN"), ("q3", "LOGARIT"),
        ])
        conn.executemany(
            "INSERT INTO knowledge_state (user_id, knowledge_id, mastery) VALUES ('me', ?, ?)",
            [("LOGARIT", 0.2), ("DAO_HAM", 0.6), ("TICH_PHAN", 0.35), (TANGENT, 0.5)],
        )

    item = dict(source_url="test", source_title="Toán", number="1", content="Viết tiếp tuyến.", solution="3x²")
    monkeypatch.setattr(router, "items_of", lambda ids: [dict(item, id=qid) for qid in ids])
    creds = SimpleNamespace(decoded={"sub": "me"})
    monkeypatch.setitem(router.app.dependency_overrides, router.clerk_guard, lambda: creds)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    model = SimpleNamespace(system_one=lambda **kw: pytest.fail("Unexpected model call"))
    monkeypatch.setattr(learner, "TypeSafeClient", lambda **kw: model)
    with TestClient(router.app) as client, tracing_context(enabled=False):
        yield client, {"history_id": history_id, "transcripts": [EXPLANATION]}, model, creds


def test_explanation_targets_prerequisite_without_regrading(case):
    client, payload, model, _ = case

    def diagnose(state, questions):
        assert EXPLANATION["transcript"] in state and "3x²" in state
        assert state.count("Đã chấm.") == 1
        assert set(questions["knowledge_id"].criteria) == {TANGENT, "DAO_HAM", "unknown"}
        return result("DAO_HAM", 0.8)

    model.system_one = diagnose
    for _ in range(2):
        response = client.post(URL, json=payload)
        assert response.status_code == 200
        assert response.json() == {
            "diagnoses": {"q1": {"error_type": "wrong_formula", "knowledge_id": "DAO_HAM", "confidence": 0.8}},
            "knowledge_id": "DAO_HAM",
            "concept": "Đạo hàm",
        }
    with db.get_connection() as conn:
        assert conn.execute("SELECT SUM(attempts) FROM knowledge_state").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM error_state").fetchone()[0] == 0


def test_weakest_only_among_supported_concepts(case):
    client, payload, model, _ = case
    payload["transcripts"].append({"question_id": "q2", "transcript": "Em nhầm tích phân."})
    model.system_one = lambda state, questions: result("DAO_HAM" if "3x." in state else "TICH_PHAN")
    assert client.post(URL, json=payload).json()["knowledge_id"] == "TICH_PHAN"


@pytest.mark.parametrize("concept, confidence", [("DAO_HAM", 0.64), ("unknown", 0.9), ("TICH_PHAN", 1.0)])
def test_unconfirmed_or_unrelated_concept_falls_back_to_mastery(case, concept, confidence):
    client, payload, model, _ = case
    model.system_one = lambda **kw: result(concept, confidence)
    data = client.post(URL, json=payload).json()
    assert data["diagnoses"]["q1"]["knowledge_id"] is None
    assert data["knowledge_id"] == "LOGARIT"


def test_no_explanations_uses_mastery_without_model(case):
    client, payload, _, _ = case
    payload["transcripts"] = []
    assert client.post(URL, json=payload).json()["knowledge_id"] == "LOGARIT"


@pytest.mark.parametrize("stt, answer, pending", [(True, "B", True), (False, "B", False), (True, "A", False)])
def test_stt_only_defers_restock_for_incorrect_exams(case, monkeypatch, stt, answer, pending):
    client, _, model, _ = case
    with db.get_connection() as conn:
        conn.execute("INSERT INTO knowledge_state (user_id, knowledge_id, type, mastery) VALUES ('me', 'TICH_PHAN', 'multiple_choice', 0)")
    monkeypatch.setattr(router, "find_item", lambda qid: Item(
        id=qid, source_url="test", source_title="Toán", number=qid,
        type="multiple_choice", content="Tính giá trị.", solution="Chọn A.",
    ))
    monkeypatch.setattr(router.main, "evaluate", key_evaluation)
    monkeypatch.setattr(router.main, "Thread", Mock())
    model.system_one = lambda **kw: result("LOGARIT")

    assert client.patch("/api/me", json={"settings": {"stt": stt}}).status_code == 200
    body = {"exam_id": "exam", "answers": [
        {"question_id": "q2", "student_answer": "A"},
        {"question_id": "q3", "student_answer": answer},
    ]}
    assert client.post("/api/exams/submit", json=body).status_code == 200
    status = client.get("/api/exams/grading-status").json()
    assert status["exam_id"] is None
    graded = status["result"]
    assert graded["pending_explanation"] is pending
    assert graded["total_score"] == (10 if answer == "A" else 5)
    assert history.get_history(graded["history_id"], user_id="me").total_score == graded["total_score"]
    assert get_mastery("LOGARIT", user_id="me") == pytest.approx(0.36 if answer == "A" else 0.15)
    assert router.main.Thread.return_value.start.call_count == (0 if pending else 1)
    if not pending:
        assert router.main.Thread.call_args.kwargs["args"] == ("Lôgarit", "me")

    payload = {"history_id": graded["history_id"], "transcripts": []}
    assert client.post(URL, json=payload).json()["concept"] == "Lôgarit"
    assert not client.get("/api/exams/grading-status").json()["result"]["pending_explanation"]
    if pending:
        router.stock_practice.assert_called_once_with("Lôgarit", "me")
    else:
        router.stock_practice.assert_not_called()


def test_only_matching_pending_exam_stocks_the_diagnosed_concept_once(case, monkeypatch):
    client, payload, model, _ = case
    model.system_one = lambda **kw: result("DAO_HAM")
    attempt = router.SubmitResponse(
        exam_id="exam", history_id="other", total_score=5, correct_count=1,
        per_question={}, pending_explanation=True,
    )
    router.graded["me"] = router.GradingStatus(result=attempt)
    assert client.post(URL, json=payload).status_code == 200
    assert attempt.pending_explanation
    router.stock_practice.assert_not_called()

    attempt.history_id = payload["history_id"]
    monkeypatch.setattr(router.main, "progress", {"concept": "Tích phân"})
    assert client.post(URL, json=payload).status_code == 409
    assert attempt.pending_explanation
    router.stock_practice.assert_not_called()

    monkeypatch.setattr(router.main, "progress", None)
    for _ in range(2):
        assert client.post(URL, json=payload).json()["concept"] == "Đạo hàm"
    assert not attempt.pending_explanation
    router.stock_practice.assert_called_once_with("Đạo hàm", "me")


def test_validates_whole_request_before_calling_learner(case):
    client, payload, _, creds = case
    for qid, text, status in [("correct", "abc", 422), ("missing", "abc", 404), ("q1", "abc", 422), ("q2", "  ", 422)]:
        payload["transcripts"] = [EXPLANATION, {"question_id": qid, "transcript": text}]
        assert client.post(URL, json=payload).status_code == status
    payload["transcripts"] = [EXPLANATION]
    creds.decoded = {"sub": "someone-else"}
    assert client.post(URL, json=payload).status_code == 404
    creds.decoded = {}
    assert client.post(URL, json=payload).status_code == 401


def test_model_failure_does_not_expose_provider_details(case):
    client, payload, model, _ = case

    def fail(**kw):
        raise TypeSafeError("provider credentials")

    model.system_one = fail
    response = client.post(URL, json=payload)
    assert response.status_code == 502
    assert "provider credentials" not in response.text
