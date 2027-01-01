from types import SimpleNamespace

import pytest

from benchmarks.learner.run import Evidence, contradicted, diagnose, evidence, offline_only, split_cases
from benchmarks.learner.scoring import ARMS, score


def test_blind_input_and_disjoint_questions():
    row = dict(
        question="Cho A", wrong="7", steps="4 + 2 = 7", utterance="Em tính nhẩm.",
        id="secret", qid="a", cause="calculation", split="dev", correct="6", solution="secret",
    )
    assert evidence(row, False) == Evidence("Cho A", "7", "4 + 2 = 7", "")
    assert evidence(row, True) == Evidence("Cho A", "7", "4 + 2 = 7", "Em tính nhẩm.")
    with pytest.raises(ValueError, match="crosses splits"):
        split_cases([row, dict(row, id="other", question="Cho A!", qid="b", split="test")], "test")
    with pytest.raises(ValueError, match="Duplicate case"):
        split_cases([row, row], "val")


def test_scalar_mismatch_needs_a_whole_expression_and_respects_rounding():
    assert contradicted("Em lấy 9 chia cho 3 ra 6.", ["9/3 = 3"])
    assert contradicted("4 · 3 = 9", ["4*3 = 12"])
    assert not contradicted("3² · 5/3 = 15", ["5/3 = 5/3 = 1.66667"])
    assert not contradicted("4 + 5 = 6 + 3", ["4+5 = 9"])
    assert not contradicted("1/3 = 0,33", ["1/3 = 1/3 = 0.333333"])
    assert not contradicted("1/3 = 4/12", ["1/3 = 1/3 = 0.333333"])
    assert not contradicted("Em làm 9 chia 3.", ["9/3 = 3"])


def test_learner_and_verifier_graph_with_offline_adapter(monkeypatch):
    for name in ("OPENROUTER_API_KEY", "TAVILY_API_KEY", "DATALAB_API_KEY"):
        monkeypatch.setenv(name, "offline")
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    from langsmith import tracing_context
    import main as app
    from roles.learner import main as learner

    proxy = SimpleNamespace(vote=lambda _: ("misread_question", 0.8), precision={False: 0.9})
    sample = Evidence("Bài toán", "6", "9 / 3 = 6", "")
    with tracing_context(enabled=False):
        off = diagnose(app, learner, proxy, sample, False)
        on = diagnose(app, learner, proxy, sample, True)
    assert off["label"] == "misread_question" and not off["requested"] and not off["checked"]
    assert on["label"] == "calculation_error" and on["requested"] and on["checked"] and on["mismatch"]
    assert on["confidence"] == 0.9


def test_pairs_and_unknowns_preserve_harms_and_deferred_answers():
    rows = [
        dict(id="a", qid="q", cause="unknown"),
        dict(id="b", qid="q", cause="reading"),
        dict(id="c", qid="q", cause="concept"),
    ]
    predictions = {
        "a": {arm: dict(label="other" if arm.startswith("voice") else "ask", confidence=0) for arm in ARMS},
        "b": {arm: dict(label="misread_question" if arm.startswith("voice") else "wrong_concept", confidence=0.8)
              for arm in ARMS},
        "c": {arm: dict(label="wrong_concept", confidence=0.6) for arm in ARMS},
    }
    report = score(rows, predictions, 0.65)
    pair = report["pairs"]["voice_with_verifier"]
    assert pair["helped"] == ["b"] and pair["harmed"] == ["a"]
    assert pair["bootstrap_95_pp"] == [0, 0]  # A single question cluster, not three independent votes.
    assert report["metrics"]["steps"]["confident_errors_080"] == ["b"]
    assert report["metrics"]["steps"]["deferred_on_known"] == 1
    assert report["metrics"]["voice"]["unknown_identified"] == 0
    del predictions["b"]["steps"]
    with pytest.raises(ValueError, match="all four"):
        score(rows, predictions, 0.65)


def test_cli_guard_rejects_network_and_db_events():
    for name in ("socket.connect", "socket.getaddrinfo", "socket.sendto", "sqlite3.connect"):
        with pytest.raises(RuntimeError, match="Offline benchmark blocked"):
            offline_only(name, ())
