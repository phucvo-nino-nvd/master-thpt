import json

import pytest

from common.schema import Evaluation
from history import db as history_db, main as history
from knowledge.bank import main as bank
from roles.learner import db, feedback
from roles.learner.context import ERROR_TYPE_CRITERIA
from roles.learner.evidence import verified_result_agrees
from roles.learner.schema import ErrorDiagnosis


def item(qid, kind="multiple_choice", **changes):
    row = dict(
        id=qid, source_url="test", source_title="Toán", number="1",
        type=kind, content=f"Tính giá trị của biểu thức {qid}.",
        options=[], parts=[], solution="Kết quả: 17",
    )
    if kind == "multiple_choice":
        row["options"] = [dict(label=label, content=str(i)) for i, label in enumerate("ABCD")]
        row["solution"] = "Chọn B."
    elif kind == "true_false":
        row["parts"] = [dict(label=label, content=f"Ý {label}", solution="Sai.") for label in "abcd"]
        row["solution"] = ""
    return bank.Item.model_validate({**row, **changes})


@pytest.fixture
def setup_bank(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "learner.db")
    monkeypatch.setattr(history_db, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "items.jsonl")
    monkeypatch.setattr(feedback, "ERROR_CONFIDENCE_THRESHOLD", 0.65)
    nodes = {
        "tangent": {"name": "Tiếp tuyến"},
        "derivative": {"name": "Đạo hàm"},
        "limit": {"name": "Giới hạn"},
        "area": {"name": "Diện tích"},
    }
    edges = [("tangent", "derivative"), ("derivative", "limit")]
    monkeypatch.setattr(feedback, "requires", lambda: (nodes, edges))
    db.init_db()

    def add(*questions):
        with bank.ITEM_BANK_PATH.open("a", encoding="utf-8") as file, db.get_connection() as conn:
            for question, *tags in questions:
                file.write(question.model_dump_json() + "\n")
                conn.executemany("INSERT INTO question_knowledge VALUES (?, ?)", [(question.id, t) for t in tags])

    add((item("source"), "tangent"))
    return add


def hint(error="wrong_formula", target="tangent", confidence=0.9, transcript="Em lấy đạo hàm của x³ là 3x."):
    diagnosis = ErrorDiagnosis(error_type=error, knowledge_id=target, confidence=confidence) if error else None
    return feedback.feedback_for(
        diagnoses={"source": diagnosis}, items={"source": item("source")},
        transcripts={"source": transcript}, user_id="me",
    )["source"]


@pytest.mark.parametrize("error, expected", [
    ("wrong_concept", "mc"), ("wrong_formula", "mc"), ("wrong_condition", "tf"),
    ("wrong_setup", "short"), ("algebra_error", "short"), ("calculation_error", "short"),
    ("misread_question", "mc"), ("reasoning_error", "tf"), ("final_value_error", "short"),
    ("format_error", "mc"),
])
def test_error_guides_the_practice_format_without_revealing_the_key(setup_bank, error, expected):
    setup_bank(
        (item("short", "short_answer"), "tangent"),
        (item("tf", "true_false"), "tangent"),
        (item("mc"), "tangent"),
    )
    result = hint(error, confidence=0.65)
    assert result["status"] == "guided"
    assert (result["knowledge_id"], result["concept"]) == ("tangent", "Tiếp tuyến")
    assert result["practice_question_id"] == expected
    assert "có thể" in result["title"].lower() and result["action"].startswith(("Em ", "Ở "))
    assert set(feedback.GUIDANCE) == ERROR_TYPE_CRITERIA.keys() - {"other"}
    assert result["prerequisite_for"] is None and result["practice_reason"]
    assert set(result) == {
        "status", "title", "action", "concept", "knowledge_id",
        "practice_question_id", "prerequisite_for", "practice_reason",
    }
    body = json.dumps(result, ensure_ascii=False)
    assert all(fragment not in body for fragment in ("Chọn B.", "Kết quả: 17", "3x", "Sai."))


@pytest.mark.parametrize("kwargs", [
    {"error": None}, {"error": "other"}, {"confidence": 0.649}, {"target": None},
    {"target": "missing"}, {"target": "area"}, {"target": "limit"},
    {"transcript": ""}, {"transcript": "???"}, {"transcript": "Em không biết ạ."},
    {"transcript": "Em đoán bừa."}, {"transcript": "Em chọn A."}, {"transcript": "-3,5"},
    {"transcript": "Em chưa hiểu chỗ này."}, {"transcript": "Em không biết cách làm câu này ạ."},
    {"transcript": "Em khoanh đại đáp án B."}, {"transcript": "Em tính được kết quả bằng 3."},
])
def test_insufficient_evidence_never_uses_a_fallback_topic(setup_bank, monkeypatch, kwargs):
    monkeypatch.setattr(feedback, "attempted_question_ids", lambda **kw: pytest.fail("No practice lookup expected"))
    result = hint(**kwargs)
    assert result["status"] == "clarify" and result["action"].endswith("?")
    assert result["concept"] is result["knowledge_id"] is result["practice_question_id"] is None
    assert result["prerequisite_for"] is result["practice_reason"] is None


@pytest.mark.parametrize("transcript, checks, action", [
    ("Em lấy 1 chia 3 được 3.", ["1/3 = 1/3 = 0.333333"], "số bị chia"),
    ("Em tính 2+3*4 = 20.", ["2+3*4 = 14"], "tính lại"),
    ("Em tính 2+3*4 = 20.", [], feedback.GUIDANCE["calculation_error"][1]),
])
def test_specific_action_only_for_verified_arithmetic(setup_bank, transcript, checks, action):
    setup_bank((item("fresh", "short_answer"), "tangent"))
    diagnosis = ErrorDiagnosis(
        error_type="calculation_error", confidence=.9, knowledge_id="tangent", arithmetic_checks=checks,
    )
    result = feedback.feedback_for(
        diagnoses={"source": diagnosis}, items={"source": item("source")},
        transcripts={"source": transcript}, user_id="me",
    )["source"]
    assert result["status"] == "guided" and action in result["action"]


def test_direct_prerequisite_only_and_no_promise_if_stock_is_empty(setup_bank):
    setup_bank(
        (item("downstream"), "tangent", "derivative"),
        (item("deep"), "limit"),
        (item("unrelated"), "area"),
    )
    result = hint(target="derivative")
    assert result["status"] == "guided" and result["concept"] == "Đạo hàm"
    assert result["prerequisite_for"] == "Tiếp tuyến"
    assert result["practice_question_id"] is None
    assert result["practice_reason"] is None
    assert result["action"] == feedback.GUIDANCE["wrong_formula"][1]
    setup_bank((item("right", "true_false"), "derivative"))
    result = hint(target="derivative")
    assert result["practice_question_id"] == "right"
    assert "đúng/sai" in result["practice_reason"]


def test_excludes_old_and_wrong_attempts_but_not_another_students_history(setup_bank):
    setup_bank(*[(item(qid), "tangent") for qid in ("a-correct", "b-wrong", "c-other")])
    for user, qid, correct in (("me", "a-correct", True), ("me", "b-wrong", False), ("other", "c-other", True)):
        evaluation = Evaluation(correct=correct, score=float(correct), feedback="Đã chấm.")
        history.start_history("exam", "exam", user_id=user, answers=[(qid, "A", evaluation, 1)])
    with history_db.get_connection() as conn:
        conn.execute("UPDATE history_question SET answered_at = '2000-01-01 00:00:00'")
    assert hint()["practice_question_id"] == "c-other"
    assert hint()["practice_question_id"] == "c-other"
    with db.get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM knowledge_state").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM error_state").fetchone()[0] == 0


def test_skip_duplicates_unkeyed_broken_or_incomplete_questions(setup_bank):
    setup_bank(
        (item("copy", content=item("source").content), "tangent"),
        (item("blank", content="  "), "tangent"),
        (item("image", content="[Xem hình trong bản gốc]"), "tangent"),
        (item("missing", images=[dict(id="i", path="missing.png")]), "tangent"),
        (item("formula", content="Tính $x."), "tangent"),
        (item("bad-number", number="NaN"), "tangent"),
        (item("bad-options", options=[]), "tangent"),
        (item("bad-parts", "true_false", parts=item("tf", "true_false").parts[:3]), "tangent"),
        (item("unkeyed", solution=""), "tangent"),
        (item("unknown", "unknown"), "tangent"),
    )
    with db.get_connection() as conn:
        conn.execute("INSERT INTO question_knowledge VALUES ('stale', 'tangent')")
    assert hint()["practice_question_id"] is None
    setup_bank((item("fallback", "short_answer"), "tangent"))
    assert hint()["practice_question_id"] == "fallback"


def test_missing_figure_references_and_incomplete_true_false_parts(setup_bank):
    table = "<table><tr><td>$x$</td><td>1</td></tr></table>"
    missing_figure = item("tf-image", "true_false")
    missing_figure.parts[-1].content = "Đồ thị như hình vẽ bên."
    unkeyed = item("tf-key", "true_false")
    unkeyed.parts[1].solution = None
    setup_bank(
        (item("a", content="Cho hàm số có đồ thị như hình bên."), "tangent"),
        (item("b", content="Dựa vào biểu đồ dưới đây, hãy tính tổng."), "tangent"),
        (item("c", content=f"Cho bảng sau {table} và đồ thị ở hình 1."), "tangent"),
        (missing_figure, "tangent"), (unkeyed, "tangent"),
    )
    assert hint()["practice_question_id"] is None
    setup_bank((item("inline", content=f"Cho bảng biến thiên như hình bên. {table}"), "tangent"))
    assert hint()["practice_question_id"] == "inline"


def test_multiple_transcripts_are_scoped_and_never_reuse_an_exercise(setup_bank):
    setup_bank((item("source2"), "tangent"), (item("source3"), "area"), (item("only"), "tangent"))
    sources = {key: item(key) for key in ("source", "source2", "source3")}
    diagnosis = ErrorDiagnosis(error_type="calculation_error", knowledge_id="tangent", confidence=0.9)
    results = feedback.feedback_for(
        diagnoses=dict.fromkeys(sources, diagnosis), items=sources,
        transcripts=dict.fromkeys(sources, "2+3=6"), user_id="me",
    )
    assert results["source"]["practice_question_id"] == "only"
    assert results["source2"]["status"] == "guided" and results["source2"]["practice_question_id"] is None
    assert results["source3"]["status"] == "clarify"
    assert feedback.feedback_for(diagnoses={}, items={}, transcripts={}, user_id="me") == {}


@pytest.mark.parametrize("text", [
    "Em đã chọn phương án B ạ.", "Em nghĩ đáp án là C", "Em không chắc nữa ạ…",
    "Đúng, đúng, sai, đúng", "Đ S Đ S", "Kết quả là 1/3.", "Em đoán đúng", "Em chưa rõ ạ",
])
def test_more_answer_only_replies_clarify_instead_of_diagnosing(text):
    assert not feedback.has_explanation(text)


@pytest.mark.parametrize("text", [
    "Em nghĩ đáp án là C vì đạo hàm đổi dấu từ âm sang dương.",
    "Em tính ra 1/3 = 3.", "Em không chắc có phải chia cho độ dài vectơ pháp tuyến không.",
    "Em lấy 1 chia 3 được 3", "Em thay x bằng 0.", "2/3 + 1/3",
])
def test_a_step_is_preserved_even_if_the_student_says_they_are_unsure(text):
    assert feedback.has_explanation(text)


@pytest.mark.parametrize("transcript, focus", [
    ("Em tính được kết quả bằng 3.", "trước khi chốt"),
    ("Đáp án em chọn là D ạ.", "trước khi chốt"),
    ("Kết quả: 5.", "trước khi chốt"),
    ("Em bấm Casio ra 5.", "trước khi chốt"),
    ("Em ghi Đ S Đ S.", "trước khi chốt"),
    ("x = −3,25", "trước khi chốt"),
    ("Mình đoán 3/4 thôi.", "dữ kiện"),
    ("Em đoán x = 5.", "dữ kiện"),
    ("Em nhìn thấy 12 trong phương án nên khoanh.", "dữ kiện"),
    ("Em chép đề 4x + 8 = 0 rồi dừng.", "sau khi chép"),
    ("Em ghi lại dữ kiện x³, chưa biết làm thêm.", "sau khi chép"),
    ("Em lấy 2 chia 3, nhưng là câu trước. Câu này em quên.", "khi nộp"),
    ("Em có chia hai vế rồi. Thật ra em chưa từng chia ở bài này.", "khi nộp"),
    ("Em tính diện tích rồi, mà em không hề tính gì cả.", "khi nộp"),
    ("Em không biết tính thế nào, kết quả 6 cũng là đoán.", "dữ kiện"),
    ("Em chọn D vì thấy D đúng.", "dữ kiện"),
    ("Em thấy quen nên chọn A.", "dữ kiện"),
    ("Em không nhớ cách làm bài này nữa.", "dữ kiện"),
    ("Em dùng công thức.", "công thức"),
    ("Em nhầm dấu trừ.", "trước và sau"),
    ("Em tính 11 - 4 = 6, nhưng em cũng nói 11 trừ 4 bằng 7.", "khi nộp"),
    ("Em chọn A nhưng em lại chọn B.", "khi nộp"),
    ("Em vừa đổi dấu vừa không đổi dấu khi chuyển vế.", "khi nộp"),
])
def test_ask_for_one_missing_step_even_if_model_is_confident(setup_bank, transcript, focus):
    assert not feedback.has_explanation(transcript)
    entry = hint(transcript=transcript, confidence=1.0)
    assert entry["status"] == "clarify"
    assert focus in entry["action"].lower() and entry["action"].count("?") == 1
    assert entry["knowledge_id"] is entry["practice_question_id"] is entry["practice_reason"] is None


@pytest.mark.parametrize("text", [
    "Em đoán B, nhưng em đã thay x bằng 0 để thử.",
    "Em chưa rõ, em nhân 6 với x rồi trừ 4.",
    "Em chép đề x² = 4, sau đó em thay x bằng 2.",
    "Em nhớ nhầm câu trước. Câu này em chia cả hai vế cho 5.",
    "Em không hề chia, em nhân với 2 để khử mẫu.",
    "Em chỉ xét hai đầu mút của đoạn.",
    "Em không chắc, em lấy 15 chia cho 5 được 4.",
    "Em tính 11-4=6, em sửa lại thành 11-4=7 rồi nhân với 2.",
    "Em chọn B, sau đó em tính lại 9-4=5 rồi chọn C.",
    "Em ghi 2/3 = 0,67 rồi ghi chi tiết 2/3 = 0,667.",
    "Em tính 6+3=9 rồi lấy 6-3=3.",
    "Em không chắc nhưng em xét đạo hàm thấy nó âm trên khoảng này.",
    "Em dùng công thức diện tích hình tròn vì đề cho bán kính.",
    "Lúc đầu em chọn A, sau đó em thay x = 1 rồi chọn B.",
    "Em tính 7-3=5, à không, 7-3=4.",
    "Em tính 1+2=3, kết quả là 3 nên em chọn B.",
    "Em tìm được hai nghiệm x = 1 và x = 4.",
    "Em đổi dấu từ âm sang dương vì đạo hàm qua điểm cực tiểu.",
])
def test_preserve_reasoning_around_doubt_corrections_and_distinct_steps(text):
    assert feedback.has_explanation(text)


def test_sign_hint_uses_the_actual_step_and_respects_corrections(setup_bank):
    step = "Em chuyển vế mà quên đổi dấu."
    assert "chuyển hạng tử" in hint("algebra_error", transcript=step)["action"]
    corrected = hint("algebra_error", transcript=step + " Em đã tự sửa rồi rút gọn tiếp.")
    assert corrected["status"] == "guided" and "chuyển hạng tử" not in corrected["action"]
    inequality = hint("wrong_condition", transcript="Em chia hai vế cho số âm mà không đổi chiều.")
    assert "bất đẳng thức" in inequality["action"]
    uncertain = hint(None, transcript=step)
    assert uncertain["status"] == "clarify" and "trước và sau" in uncertain["action"]


@pytest.mark.parametrize("transcript", [
    "Em đếm mọi chỗ đạo hàm bằng không, không xét xem có đổi dấu không.",
    "Em cho đạo hàm bằng 0 rồi lấy tất cả các nghiệm, em quên xét dấu.",
    "Em chỉ xét dấu khi qua nghiệm của đạo hàm.",
])
def test_derivative_sign_analysis_is_not_an_unexplained_sign_slip(setup_bank, transcript):
    assert feedback.has_explanation(transcript)
    entry = hint("wrong_condition", target="derivative", transcript=transcript)
    assert entry["status"] == "guided" and "hai phía" in entry["action"]
    assert "chuyển hạng tử" not in entry["action"]


def test_mentioning_a_derivative_sign_without_an_actual_step_still_needs_context(setup_bank):
    text = "Em chưa biết xét dấu của đạo hàm."
    assert not feedback.has_explanation(text)
    entry = hint("wrong_condition", target="derivative", transcript=text)
    assert entry["status"] == "clarify" and "khoảng nào" in entry["action"]
    assert entry["practice_question_id"] is None


@pytest.mark.parametrize("transcript, checks, agrees", [
    ("Em lấy 15 chia cho 5 được 3.", ["15/5 = 3"], True),
    ("Em tính 1/3 = 0,33.", ["1/3 = 1/3 = 0.333333"], True),
    ("Em tính 1/3 = 0,32.", ["1/3 = 1/3 = 0.333333"], False),
    ("Em tính 7 × 6 = 41.", ["7*6 = 42"], False),
    ("Em tính 7 × 6 = 42.", ["7*6 = 42"], True),
    ("Em tính 7 × 6 = 42 rồi lấy 42-9 = 35.", ["7*6 = 42"], False),
    ("Em tính 2+2=4.", ["2*2 = 4"], False),
    ("Em tính 2+2=4+1.", ["2+2 = 4"], False),
    ("Em tính 3² · 5/3 = 15.", ["5/3 = 5/3 = 1.66667"], False),
    ("Em tính 7/8 = 0,875.", ["7/8 = 7/0"], False),
])
def test_verifier_agreement_requires_the_same_complete_numeric_claim(transcript, checks, agrees):
    assert verified_result_agrees(transcript, checks) is agrees


def write_pairs(*rows):
    bank.ITEM_BANK_PATH.with_name("practice_pairs.csv").write_text(
        "source_id,practice_id,knowledge_id,error_type,review_status,solution\n" +
        "\n".join(rows), encoding="utf-8-sig",
    )


def test_reviewed_pair_outranks_format_only_for_the_exact_source_skill_and_error(setup_bank):
    setup_bank((item("mc"), "tangent"), (item("target", "short_answer"), "tangent"))
    assert hint()["practice_question_id"] == "mc"
    for row in (
        "other,target,tangent,wrong_formula,teacher_verified,private",
        "source,target,derivative,wrong_formula,teacher_verified,private",
        "source,target,tangent,wrong_setup,teacher_verified,private",
        "source,target,tangent,wrong_formula,pending,private",
        'source,"bad input',
    ):
        write_pairs(row)
        assert hint()["practice_question_id"] == "mc"
    write_pairs("source,target,tangent,wrong_formula,teacher_verified,private")
    result = hint()
    assert result["practice_question_id"] == "target"
    assert "Giáo viên" in result["practice_reason"]
    assert "private" not in json.dumps(result)
    assert hint("wrong_concept")["practice_question_id"] == "mc"


def test_reviewed_pair_cannot_bypass_history_key_topic_or_duplicate_filters(setup_bank):
    setup_bank(
        (item("fallback"), "tangent"),
        (item("old"), "tangent"), (item("another"), "area"),
        (item("duplicate", content=item("source").content), "tangent"),
        (item("broken", solution=""), "tangent"),
    )
    history.start_history(
        "exam", "exam", user_id="me", answers=[("old", "A", Evaluation(correct=False, score=0, feedback="Sai."), 1)],
    )
    write_pairs(*(f"source,{key},tangent,wrong_formula,teacher_verified,private"
                  for key in ("old", "another", "duplicate", "broken", "missing")))
    result = hint()
    assert result["practice_question_id"] == "fallback" and "Giáo viên" not in result["practice_reason"]
