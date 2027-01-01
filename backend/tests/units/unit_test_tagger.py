import json
import sqlite3
from types import SimpleNamespace

import pytest

from common.schema import Document, Evaluation, Question
from knowledge.bank import main as bank
from knowledge.bank.main import Item
from roles.learner import db
from scripts import bank_coverage
from roles.tagger import main as tagger


def test_bank_knowledge_coverage():
    report = bank_coverage.coverage()
    assert report["missing"] == report["invalid_links"] == []
    assert report["linked"] == report["eligible"]
    assert report["outside"] == bank_coverage.OUTSIDE
    assert len(report["incomplete"]) == 3
    assert not bank.items_of(set(report["incomplete"]))
    with sqlite3.connect(db.DB_PATH.as_uri() + "?mode=ro", uri=True) as conn:
        assert not conn.execute("SELECT 1 FROM knowledge_state LIMIT 1").fetchone()
        assert not conn.execute("SELECT 1 FROM error_state LIMIT 1").fetchone()
        links = set(conn.execute("SELECT question_id, knowledge_id FROM question_knowledge"))
    assert ("79878691-e89f-5f1c-a070-b79d87a1ffc0", "BIEU_THUC_TOA_DO_TICH_VO_HUONG") in links
    assert ("062830bb-d8e8-5c5e-9cc5-c57b6e55040e", "GIA_TRI_LON_NHAT") in links


def test_build_reports_even_partial_tagging(tmp_path, monkeypatch, capsys):
    import main

    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "bank.jsonl")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "learner.db")
    doc = Document(source_url="test", title="Đề", questions=[
        Question(type="short_answer", content=f"Tính $1+{i}$.", number=str(i)) for i in range(3)
    ])
    path = tmp_path / "refined.json"
    path.write_text(doc.model_dump_json())
    ids = [q.id for q in bank.document_to_items(doc)]
    monkeypatch.setattr(bank_coverage, "OUTSIDE", {ids[0]: "Ngoài phạm vi"})
    monkeypatch.setattr(main, "BATCH_SIZE", 1)

    def tag(items, *, allow_empty=False):
        assert not allow_empty
        assert items[0].id != ids[0]
        if items[0].id == ids[2]:
            raise ValueError("missing")
        return [["DAO_HAM"]]

    monkeypatch.setattr(main, "tag_with_llm", tag)
    with pytest.raises(ValueError, match="missing"):
        main.item_bank({"refined_paths": [path]})
    report = json.loads(capsys.readouterr().out)["bank_coverage"]
    assert report["outside"] == {ids[0]: "Ngoài phạm vi"}
    assert report["missing"] == [ids[2]]
    assert report["linked"] == 1

    def retry(items, *, allow_empty=False):
        assert not allow_empty
        assert [item.id for item in items] == [ids[2]]
        return [["DAO_HAM"]]

    monkeypatch.setattr(main, "tag_with_llm", retry)
    result = main.item_bank({"refined_paths": [path]})
    assert result == {"items": [], "tags": {ids[2]: ["DAO_HAM"]}}
    assert json.loads(capsys.readouterr().out)["bank_coverage"]["missing"] == []
    assert main.item_bank({"refined_paths": [path]}) == {"items": [], "tags": {}}


def test_empty_learner_database_does_not_mask_tagger_failure(tmp_path, monkeypatch, capsys):
    import main

    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "bank.jsonl")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "learner.db")
    db.DB_PATH.touch()
    doc = Document(source_url="test", title="Đề", questions=[
        Question(type="short_answer", content="Tính $1+2$.", number="1")
    ])
    path = tmp_path / "refined.json"
    path.write_text(doc.model_dump_json())

    def offline(items, *, allow_empty=False):
        assert not allow_empty
        raise RuntimeError("tagger offline")

    monkeypatch.setattr(main, "tag_with_llm", offline)
    with pytest.raises(RuntimeError, match="tagger offline"):
        main.item_bank({"refined_paths": [path]})
    assert json.loads(capsys.readouterr().out)["bank_coverage"]["missing"] == [bank.load_items()[0]["id"]]


def test_title_only_questions_are_never_served_or_renumbered(tmp_path, monkeypatch):
    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "bank.jsonl")
    title = "Câu tự sinh: Điểm cực trị"
    url = "generated://diem-cuc-tri"
    stale = Item(id="old", source_url=url, source_title=title, number="3", section="III",
                 type="short_answer", content="Điểm cực trị")
    bank.ITEM_BANK_PATH.write_text(stale.model_dump_json() + "\n")
    questions = bank.numbered([
        Question(number="", type="short_answer", content=title),
        Question(number="", type="short_answer", content="Tính $f'(0)$ với $f(x)=x$."),
    ], url)
    with pytest.warns(UserWarning, match="chỉ có tên chủ đề"):
        valid, = bank.build_item_bank(Document(source_url=url, title=title, questions=questions))
    assert valid.number == "5"
    assert [item["id"] for item in bank.load_items()] == [valid.id]
    bank.save_solution(valid, "2", Evaluation(correct=False, score=0, feedback="Kết quả: 1."))
    assert [item["id"] for item in bank.bank_rows()] == ["old", valid.id]


def test_bank_sources_and_guest_exams_agree():
    from knowledge.bank.dedup import make_fingerprint
    from roles.teacher.rubric import answer_of

    root = bank.ITEM_BANK_PATH.parent
    sources = {}
    for path in (root / "data").glob("*/refined.json"):
        doc = Document.model_validate_json(path.read_text())
        for question in doc.questions:
            sources[bank.make_item_id(doc.source_url, question.section, question.number)] = question
    items = {}
    for row in bank.bank_rows():
        q = Item.model_validate(row)
        assert q.id not in items
        assert q.fingerprint == make_fingerprint(q)
        assert sources[q.id] == Question.model_validate(row)
        items[q.id] = q

    for path in (root.parent / "frontend/public/guest").glob("*.json"):
        for guest in json.loads(path.read_text())["questions"]:
            q = items[guest["id"]]
            assert guest["answer"] == answer_of(q)
            assert guest["parts"] == [p.model_dump() for p in q.parts]
            assert guest["options"] == [o.model_dump() for o in q.options]
            text = q.content
            for ref, image in zip(q.images, guest["images"], strict=True):
                text = text.replace(ref.path, image["url"])
                if image["url"].startswith("/guest/"):
                    assert (path.parent.parent / image["url"].lstrip("/")).read_bytes() == (
                        root / "data" / q.source_title / ref.path
                    ).read_bytes()
            assert guest["content"] == text


def decision(*questions: list[str]):
    return SimpleNamespace(questions=[SimpleNamespace(knowledge_ids=ids) for ids in questions])


def item(item_id: str) -> Item:
    return Item.model_validate({"id": item_id, "source_url": "", "source_title": "", "number": "1", "type": "short_answer", "content": "Tính tích phân."})


@pytest.fixture
def replies(monkeypatch):
    queue: list = []
    monkeypatch.setattr(tagger, "node_names", lambda: {"TICH_PHAN": "Tích phân", "PARABOL": "Parabol", "XAC_SUAT": "Xác suất"})
    monkeypatch.setattr(tagger, "build_prompt", lambda items, **kwargs: "prompt")
    monkeypatch.setattr(tagger, "tagger", lambda: SimpleNamespace(invoke=lambda prompt: queue.pop(0)))
    return queue


def test_unknown_ids_are_dropped_instead_of_failing_the_batch(replies):
    replies.append(decision(["THE_TICH_KHOI_TRON_XOAY", "TICH_PHAN", "PARABOL"], ["XAC_SUAT"]))

    assert tagger.tag_with_llm([item("a"), item("b")]) == [["TICH_PHAN", "PARABOL"], ["XAC_SUAT"]]


def test_retries_when_a_question_has_no_known_id(replies):
    replies.extend([decision(["BIA_DAT"], ["XAC_SUAT"]), decision(["TICH_PHAN"], ["XAC_SUAT"])])

    assert tagger.tag_with_llm([item("a"), item("b")]) == [["TICH_PHAN"], ["XAC_SUAT"]]


def test_fails_when_a_question_never_gets_a_known_id(replies):
    replies.extend([decision(["BIA_DAT"]), decision(["BIA_DAT"])])

    with pytest.raises(ValueError):
        tagger.tag_with_llm([item("a")])


def test_worksheet_preview_preserves_matches_and_leaves_unknown_questions_empty(replies):
    replies.append(decision(["TICH_PHAN"], ["UNKNOWN"], []))
    assert tagger.tag_with_llm([item("a"), item("b"), item("c")], allow_empty=True) == [["TICH_PHAN"], [], []]
