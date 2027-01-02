from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from api import router
from history import db, main as history
from history.schema import HistoryDetail, HistoryQuestion
from knowledge.bank import main as bank
from common.schema import Evaluation


ITEM = {
    "id": "q1",
    "source_url": "http://x/a.pdf",
    "source_title": "a",
    "section": "Phần I",
    "number": "1",
    "grade": 12,
    "type": "short_answer",
    "content": "1 + 1 = ?",
    "options": [],
    "parts": [],
    "images": [],
    "solution": "2",
}


@pytest.fixture
def solved_practice_set(monkeypatch):
    monkeypatch.setattr(router, "load_items", lambda: [ITEM])
    monkeypatch.setattr(router, "bank_rows", lambda: [ITEM])
    monkeypatch.setattr(
        router,
        "node_map",
        lambda: {"TRUNG_VI": {"name": "Trung vị", "introduced_grade": 12}},
    )
    monkeypatch.setattr(router, "pending_of", lambda ids, solved: {})
    monkeypatch.setattr(router, "solved_question_ids", lambda: {"q1"})
    monkeypatch.setattr(router, "items_of", lambda ids: [ITEM] if "q1" in ids else [])
    monkeypatch.setattr(
        router,
        "get_history",
        lambda history_id, *, user_id: HistoryDetail(
            history_id=history_id,
            exam_id="TRUNG_VI",
            mode="practice",
            total_score=1.0,
            correct_count=1,
            total_questions=1,
            created_at="2026-08-22T07:20:00",
            questions=[
                HistoryQuestion(
                    question_id="q1",
                    student_answer="2",
                    evaluation=Evaluation(score=1.0, correct=True, part_correct=[], feedback=""),
                )
            ],
        ),
    )


def test_review_of_solved_practice_set_keeps_its_questions(solved_practice_set):
    exam = router.get_document("TRUNG_VI", "h1", SimpleNamespace(decoded={"sub": "student"}))

    assert [question["id"] for question in exam["questions"]] == ["q1"]


def test_fresh_practice_set_without_pending_is_not_found(solved_practice_set):
    with pytest.raises(router.HTTPException) as raised:
        router.get_document("TRUNG_VI")

    assert raised.value.status_code == 404


@pytest.mark.parametrize("exam_id", [None, "TRUNG_VI", "review:2026-11-10"])
def test_withheld_question_is_only_visible_in_its_owners_attempt(tmp_path, monkeypatch, exam_id):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "history.db")
    db.init_db()
    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "bank.jsonl")
    url = "generated://trung-vi"
    source = router.document_id_of(url)
    exam_id = exam_id or source
    hidden = dict(ITEM, source_url=url, source_title="Câu tự sinh: Trung vị", content="Trung vị")
    active = dict(hidden, id="q2", number="2", content="Tìm trung vị của 1, 2, 3.")
    bank.ITEM_BANK_PATH.write_text("\n".join(map(json.dumps, [hidden, active])))
    creds = SimpleNamespace(decoded={"sub": "student"})
    hid = history.start_history(exam_id, user_id="student").history_id
    history.save_answer(hid, "q1", "2", Evaluation(score=.5, correct=True, feedback="Đúng."))

    assert history.list_history(user_id="student")[0].total_score == 10
    assert router.get_history_detail(hid, creds).total_score == 10
    assert [q["id"] for q in router.get_document(source, creds=creds)["questions"]] == ["q2"]
    reviewed = router.get_document(exam_id, hid, creds)
    assert [q["id"] for q in reviewed["questions"]] == ["q1"]
    with pytest.raises(router.HTTPException) as denied:
        router.get_document(exam_id, hid, SimpleNamespace(decoded={"sub": "other"}))
    assert denied.value.status_code == 404
    with pytest.raises(router.HTTPException) as mismatch:
        router.get_document("other", hid, creds)
    assert mismatch.value.status_code == 404
