import json
from types import SimpleNamespace

import pytest

from common.schema import Document, Evaluation, Question
from knowledge.bank import main as bank
from knowledge.bank.main import Item
from roles.learner import db
from roles.tagger import main as tagger


def test_bank_knowledge_coverage(tagged_bank):
    untagged = {
        'a7cb2d05-bae5-5888-92ee-1d9ce7f58ea8': 'Số phức',
        '37f93af6-110f-5988-bf9c-124181e809b8': 'Số phức',
        '79acb0ae-b85b-513f-bd72-22af0c2c7769': 'Lãi đơn',
    }
    questions = {q["id"] for q in bank.load_items()}
    with db.get_connection() as conn:
        links = set(map(tuple, conn.execute("SELECT question_id, knowledge_id FROM question_knowledge")))
    assert all(k in tagger.node_names() for _, k in links)
    assert untagged.keys() <= questions
    assert {q for q, _ in links} == questions - untagged.keys()
    for qid in ('734d7b1d-2ab7-55ac-9ba7-3021d4e58c9c', 'b54f976e-b413-5929-a4fd-9542ea32b817'):
        assert {k for q, k in links if q == qid} == {'DIEM_CUC_TRI', 'DIEM_CUC_DAI', 'DIEM_CUC_TIEU'}


def test_ingest_only_tags_new_items(tmp_path, monkeypatch):
    import main

    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "bank.jsonl")

    def tag(items, *, allow_empty=False):
        assert len(items) == 1
        return [["DAO_HAM"]]

    monkeypatch.setattr(main, "tag_with_llm", tag)
    monkeypatch.setattr(main, "save_tags", lambda tags: len(tags))
    path = tmp_path / "refined.json"
    doc = Document(source_url="test", title="Đề", questions=[
        Question(type="short_answer", content="Tính $1+2$.", number="1")
    ])
    path.write_text(doc.model_dump_json())
    state = {"refined_paths": [path]}
    result = main.item_bank(state)
    assert result["tags"] == {result["items"][0].id: ["DAO_HAM"]}
    monkeypatch.setattr(main, "tag_with_llm", lambda *a, **kw: pytest.fail("Duplicate import"))
    assert main.item_bank(state) == {"items": [], "tags": {}}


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
