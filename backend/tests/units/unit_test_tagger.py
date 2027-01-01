import sqlite3
from types import SimpleNamespace

import pytest

from knowledge.bank.main import GENERATED_PREFIX, Item, load_items
from roles.learner.db import DB_PATH
from roles.tagger import main as tagger


def test_bank_knowledge_coverage():
    outside_graph = {
        'a7cb2d05-bae5-5888-92ee-1d9ce7f58ea8': 'Số phức',
        '37f93af6-110f-5988-bf9c-124181e809b8': 'Số phức',
        '79acb0ae-b85b-513f-bd72-22af0c2c7769': 'Lãi đơn',
    }
    questions = {q['id']: q for q in load_items()}
    incomplete = {
        key for key, q in questions.items()
        if q['source_url'].startswith(GENERATED_PREFIX) and q['content'] == q['source_title'].removeprefix('Câu tự sinh: ')
    }
    with sqlite3.connect(DB_PATH.as_uri() + '?mode=ro', uri=True) as conn:
        links = conn.execute('SELECT question_id, knowledge_id FROM question_knowledge').fetchall()
    nodes = tagger.node_names()
    assert not [(q, k) for q, k in links if k not in nodes]
    linked = {q for q, _ in links}
    assert incomplete.isdisjoint(linked)
    assert not questions.keys() - linked - outside_graph.keys() - incomplete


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
