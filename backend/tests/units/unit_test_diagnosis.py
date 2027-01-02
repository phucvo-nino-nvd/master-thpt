from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from dotenv import dotenv_values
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
from roles.verifier import main as verifier


URL = "/api/learner/diagnose"
TANGENT = "VIET_PHUONG_TRINH_TIEP_TUYEN"
EXPLANATION = {"question_id": "q1", "transcript": "Em tính đạo hàm của x³ là 3x."}


def result(concept, confidence=0.95, *, needs_verification=False):
    return SimpleNamespace(
        choices={
            "error_type": SimpleNamespace(choice="wrong_formula", confidence=0.9),
            "knowledge_id": SimpleNamespace(choice=concept, confidence=confidence),
        },
        nouls={
            "identifiable": SimpleNamespace(noul=1.0),
            "needs_verification": SimpleNamespace(noul=float(needs_verification)),
        },
        scores={"clarity": SimpleNamespace(score=2.0)},
    )


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.setattr(router, "graded", {})
    monkeypatch.setattr(router.main, "crawl_requests", Mock(return_value=[]))
    monkeypatch.setattr(router.main, "source_urls", lambda: [])
    monkeypatch.setattr(history_db, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "learner.db")
    db.init_db()
    history_id = history.start_history("exam", "exam", user_id="me").history_id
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


def test_example_config_requires_opt_in_for_student_traces():
    config = dotenv_values(Path(__file__).resolve().parents[3] / ".env.example")
    assert config["LANGSMITH_TRACING"] == "false"
    assert not any(config.get(key) == "true" for key in ("LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2"))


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
    for database in (history_db, db):
        with database.get_connection() as conn:
            assert all(EXPLANATION["transcript"] not in line for line in conn.iterdump())


@pytest.mark.parametrize("requested", [False, True])
def test_learner_decides_whether_to_call_verifier(case, monkeypatch, requested):
    client, payload, model, _ = case
    transcript = "Em lấy 8900 chia cho 9200 ra 0,937."
    payload["transcripts"] = [{"question_id": "q1", "transcript": transcript}]
    nodes = []
    run = router.main.run
    monkeypatch.setattr(router.main, "run", lambda agents, state: run(agents, state, nodes.append))

    model.system_one = Mock(side_effect=[result(TANGENT, needs_verification=requested), result("DAO_HAM")])
    data = client.post(URL, json=payload).json()
    assert data["knowledge_id"] == ("DAO_HAM" if requested else TANGENT)
    assert set(data["diagnoses"]["q1"]) == {"error_type", "knowledge_id", "confidence"}
    assert get_mastery("DAO_HAM", user_id="me") == 0.6
    assert nodes == (["learner_agent", "verifier_agent", "learner_agent"] if requested else ["learner_agent"])
    first = model.system_one.call_args_list[0].kwargs
    assert "needs_verification" in first["questions"]
    assert transcript in first["state"] and "89/92" not in first["state"]
    if requested:
        final = model.system_one.call_args.kwargs
        assert "needs_verification" not in final["questions"]
        assert "8900/9200 = 89/92" in final["state"]


def test_no_usable_check_keeps_initial_diagnosis(case):
    client, payload, model, _ = case
    model.system_one = Mock(return_value=result("DAO_HAM", needs_verification=True))
    assert client.post(URL, json=payload).json()["concept"] == "Đạo hàm"
    model.system_one.assert_called_once()


@pytest.mark.parametrize("requested", [False, True])
def test_review_feedback_uses_only_checks_actually_run(case, requested):
    client, payload, model, _ = case
    payload["include_feedback"] = True
    payload["transcripts"] = [{"question_id": "q1", "transcript": "Em tính 2 cộng 3 nhân 4 bằng 20."}]
    model.system_one = Mock(side_effect=[result(TANGENT, needs_verification=requested), result("DAO_HAM")])
    data = client.post(URL, json=payload).json()
    entry = data["feedback"]["q1"]
    assert entry["status"] == "guided"
    assert entry["knowledge_id"] == ("DAO_HAM" if requested else TANGENT)
    assert entry["arithmetic_checks"] == (["2+3*4 = 14"] if requested else [])
    assert model.system_one.call_count == (2 if requested else 1)
    assert "transcript" not in entry and "solution" not in entry
    assert get_mastery("DAO_HAM", user_id="me") == 0.6


@pytest.mark.parametrize("concept, confidence, text", [
    ("unknown", 1.0, "Em không chắc đã nhớ đúng công thức."),
    ("DAO_HAM", 0.3, "Em nhầm công thức tiếp tuyến."),
    ("DAO_HAM", 0.95, "Em đoán."),
])
def test_unresolved_explanation_never_recommends_fallback_or_restocks(case, monkeypatch, concept, confidence, text):
    client, payload, model, _ = case
    payload.update(include_feedback=True, transcripts=[{"question_id": "q1", "transcript": text}])
    model.system_one = lambda **kw: result(concept, confidence)
    restock = Mock()
    monkeypatch.setattr(router, "stock_practice", restock)
    reply = client.post(URL, json=payload).json()
    assert reply["knowledge_id"] is reply["concept"] is None
    entry = reply["feedback"]["q1"]
    assert entry["status"] == "clarify"
    assert entry["concept"] is entry["knowledge_id"] is entry["practice_question_id"] is None
    restock.assert_not_called()


def test_review_skips_provider_for_guesses_but_keeps_other_worked_steps(case):
    client, payload, model, _ = case
    payload.update(include_feedback=True, transcripts=[{"question_id": "q2", "transcript": "Em đoán."}])
    model.system_one = Mock(return_value=result("DAO_HAM"))
    reply = client.post(URL, json=payload).json()
    assert reply["diagnoses"] == {"q2": None}
    assert reply["feedback"]["q2"]["status"] == "clarify"
    assert reply["feedback"]["q2"]["arithmetic_checks"] == []
    model.system_one.assert_not_called()

    payload["transcripts"].append(EXPLANATION)
    mixed = client.post(URL, json=payload).json()
    assert mixed["feedback"]["q1"]["status"] == "guided"
    assert mixed["feedback"]["q1"]["prerequisite_for"]
    assert mixed["feedback"]["q2"]["status"] == "clarify"
    assert mixed["diagnoses"]["q2"] is None
    model.system_one.assert_called_once()


@pytest.mark.parametrize("text", [
    "Em tính được kết quả bằng 3.",
    "Em chọn A vì em đoán bừa.",
    "Em tính 7+4=13 nhưng em cũng tính 7+4=11.",
    "Em quên đổi dấu.",
])
def test_review_requests_one_detail_without_using_a_model_or_stocking(case, text):
    client, payload, model, _ = case
    model.system_one = Mock(side_effect=AssertionError("No model call expected"))
    payload.update(include_feedback=True, transcripts=[{"question_id": "q1", "transcript": text}])
    reply = client.post(URL, json=payload).json()
    assert reply["diagnoses"] == {"q1": None}
    assert reply["knowledge_id"] is reply["concept"] is None
    entry = reply["feedback"]["q1"]
    assert entry["status"] == "clarify" and entry["action"].count("?") == 1
    assert entry["arithmetic_checks"] == [] and entry["practice_question_id"] is None
    model.system_one.assert_not_called()
    router.main.crawl_requests.assert_not_called()


@pytest.mark.parametrize("transcript, expected", [
    ("Em tính 7 cộng 4 bằng 12.", "guided"),
    ("Em tính 7 cộng 4 bằng 11.", "clarify"),
    ("Em tính 7+4=12, rồi em sửa lại 7+4=11.", "clarify"),
    ("Em tính 7+4=12, rồi em sửa lại thành 11.", "clarify"),
])
def test_verified_calculation_requires_an_actual_discrepancy(case, transcript, expected):
    client, payload, model, _ = case
    payload.update(include_feedback=True, transcripts=[{"question_id": "q1", "transcript": transcript}])
    final = result("DAO_HAM")
    final.choices["error_type"].choice = "calculation_error"
    model.system_one = Mock(side_effect=[result(TANGENT, needs_verification=True), final])
    reply = client.post(URL, json=payload).json()
    entry = reply["feedback"]["q1"]
    assert model.system_one.call_count == 2
    assert entry["arithmetic_checks"] == ["7+4 = 11"] and entry["status"] == expected
    assert "11" not in entry["action"] and "12" not in entry["action"]
    if expected == "clarify":
        assert reply["diagnoses"]["q1"]["error_type"] == "other"
        assert reply["knowledge_id"] is entry["knowledge_id"] is entry["practice_question_id"] is None
        assert ("trước hay sau" if "sửa" in transcript else "tiếp theo") in entry["action"]
        router.main.crawl_requests.assert_not_called()
    else:
        assert reply["diagnoses"]["q1"]["error_type"] == "calculation_error"
        assert entry["knowledge_id"] == "DAO_HAM" and "tính lại" in entry["action"]


def test_only_numeric_arithmetic_goes_to_verifier(monkeypatch):
    calculate = Mock(wraps=verifier.calculate)
    monkeypatch.setattr(verifier, "calculate", calculate)
    assert verifier.calculation_checks("Em quên công thức. x + 2 + 3x, 2**100, 2^3.") == []
    calculate.invoke.assert_not_called()
    assert verifier.calculation_checks("Em tính 2 cộng 3 nhân 4 bằng 20.") == ["2+3*4 = 14"]
    assert verifier.calculation_checks("1/0") == []
    assert verifier.calculation_checks("3² · 5/3 = 15; 3^2 ⋅ 5/3 = 15; √ 25 + 2; 2+3 ²") == []
    assert verifier.calculation_checks("2 · 5/2 = 5, 15/√25 = 15/5 = 5") == ["2*5/2 = 5", "15/5 = 3"]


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
    router.main.crawl_requests.assert_not_called()


def test_no_explanations_uses_mastery_without_model(case):
    client, payload, _, _ = case
    payload["transcripts"] = []
    assert client.post(URL, json=payload).json()["knowledge_id"] == "LOGARIT"
    router.main.crawl_requests.assert_not_called()


def test_long_voice_transcript_reaches_learner_in_full(case):
    client, payload, model, _ = case
    transcript = "Em tính nhầm. " * 300 + "Em quên đổi dấu."
    payload["transcripts"] = [{"question_id": "q1", "transcript": transcript}]
    model.system_one = Mock(return_value=result("DAO_HAM"))
    assert client.post(URL, json=payload).status_code == 200
    assert transcript in model.system_one.call_args.kwargs["state"]
    payload["transcripts"][0]["transcript"] = "x" * 12001
    assert client.post(URL, json=payload).status_code == 422
    model.system_one.assert_called_once()


@pytest.mark.parametrize("answer", ["A", "B"])
def test_grade_stocks_only_wrong_topics_without_waiting_for_voice(case, monkeypatch, answer):
    client, _, model, _ = case
    with db.get_connection() as conn:
        conn.execute("UPDATE knowledge_state SET mastery = 0 WHERE knowledge_id = 'TICH_PHAN'")
        conn.execute("UPDATE knowledge_state SET mastery = 0.6 WHERE knowledge_id = 'LOGARIT'")
    monkeypatch.setattr(router, "items_of", lambda ids: [Item(
        id=qid, source_url="test", source_title="Toán", number=qid,
        type="multiple_choice", content="Tính giá trị.", solution="Chọn A.",
    ).model_dump() for qid in ids])
    monkeypatch.setattr(router.main, "evaluate", key_evaluation)
    model.system_one = lambda **kw: result("LOGARIT")
    body = {"exam_id": "exam", "answers": [
        {"question_id": "q2", "student_answer": "A"},
        {"question_id": "q3", "student_answer": answer},
    ]}
    assert client.post("/api/exams/submit", json=body).status_code == 200
    status = client.get("/api/exams/grading-status").json()
    assert status["exam_id"] is None
    graded = status["result"]
    assert "pending_explanation" not in graded
    assert graded["total_score"] == (10 if answer == "A" else 5)
    assert history.get_history(graded["history_id"], user_id="me").total_score == graded["total_score"]
    assert get_mastery("TICH_PHAN", user_id="me") == pytest.approx(0.2)
    assert get_mastery("LOGARIT", user_id="me") == pytest.approx(0.68 if answer == "A" else 0.45)

    plan = router.main.crawl_requests
    if answer == "A":
        plan.assert_not_called()
        return

    plan.assert_called_once_with({"correct", "q2"}, [], "Lôgarit", user_id="me")
    payload = {"history_id": graded["history_id"], "transcripts": []}
    assert client.post(URL, json=payload).json()["knowledge_id"] == "LOGARIT"
    payload["transcripts"] = [{"question_id": "q3", "transcript": "Em quên điều kiện logarit."}]
    assert client.post(URL, json=payload).json()["knowledge_id"] == "LOGARIT"
    assert plan.call_count == 1


def test_voice_adds_a_new_topic_only_once_even_after_another_submission(case):
    client, payload, model, _ = case
    model.system_one = lambda **kw: result("DAO_HAM")
    plan = router.main.crawl_requests
    router.stock_practice("Lôgarit", "me", history_id=payload["history_id"], knowledge_id="LOGARIT")
    router.graded["me"] = router.GradingStatus(exam_id="another")
    for _ in range(2):
        assert client.post(URL, json=payload).json()["concept"] == "Đạo hàm"
    assert [call.args[2] for call in plan.call_args_list] == ["Lôgarit", "Đạo hàm"]

    other = history.start_history("exam", "exam", user_id="me").history_id
    router.stock_practice("Đạo hàm", "me", history_id=other, knowledge_id="DAO_HAM")
    assert plan.call_count == 3


def test_concurrent_topics_wait_without_duplicating_or_losing_work(case):
    _, payload, _, _ = case
    started, release = Event(), Event()
    plan = router.main.crawl_requests

    def blocked(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return []

    plan.side_effect = blocked
    with ThreadPoolExecutor(max_workers=3) as pool:
        def stock(concept, key):
            return pool.submit(router.stock_practice, concept, "me", history_id=payload["history_id"], knowledge_id=key)

        first = stock("Lôgarit", "LOGARIT")
        assert started.wait(5)
        duplicate = stock("Lôgarit", "LOGARIT")
        second = stock("Đạo hàm", "DAO_HAM")
        release.set()
        for job in (first, duplicate, second):
            job.result(timeout=5)

    assert [call.args[2] for call in plan.call_args_list] == ["Lôgarit", "Đạo hàm"]
    assert router.main.progress is None


def test_failed_stock_can_retry_and_history_owner_is_checked(case):
    _, payload, _, _ = case
    plan = router.main.crawl_requests
    key = {"history_id": payload["history_id"], "knowledge_id": "DAO_HAM"}
    router.stock_practice("Đạo hàm", "another-user", **key)
    plan.assert_not_called()
    plan.side_effect = [RuntimeError("crawl failed"), []]
    with pytest.raises(RuntimeError, match="crawl failed"):
        router.stock_practice("Đạo hàm", "me", **key)
    assert router.main.progress is None
    router.stock_practice("Đạo hàm", "me", **key)
    assert plan.call_count == 2
    history.delete_user_history("me")
    with history_db.get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM history_stock").fetchone()[0] == 0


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
