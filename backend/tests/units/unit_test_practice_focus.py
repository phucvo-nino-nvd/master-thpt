"""Selection evidence stays server-side and is subordinate to the teacher and graph."""

import json

import pytest

from knowledge.bank.main import Item
from roles.learner import feedback
from roles.learner.schema import ErrorDiagnosis

PLANE = "KHOANG_CACH_TU_DIEM_DEN_MAT_PHANG"
STORY = "Em lấy độ dài của vectơ pháp tuyến chia cho giá trị tuyệt đối khi thay điểm."
FORMULA = r"Lời giải: $d(A,(P))=\frac{|6-1|}{\sqrt{3^2+4^2}}=1$. Kết quả: 1"


def short(name, content, solution="Kết quả: 2"):
    return Item(id=name, type="short_answer", number="1", source_url="test", source_title="Bài tự soạn",
                content=content, solution=solution)


@pytest.fixture
def select(monkeypatch):
    def run(topic, transcript, candidates, *, prerequisite=False, approved=(), seen=(), error="wrong_formula"):
        base = "lesson" if prerequisite else topic
        tags = {"source": [base], **{item.id: list(skills) or [topic] for item, *skills in candidates}}
        nodes = {k: {"name": k} for k in {base, topic, "extra"}}
        monkeypatch.setattr(feedback, "requires", lambda: (nodes, [(base, topic)] if prerequisite else []))
        monkeypatch.setattr(feedback, "knowledge_of", lambda ids: {key: tags[key] for key in ids})
        monkeypatch.setattr(feedback, "pending_of", lambda targets, tried: {topic: [row[0].id for row in candidates]})
        monkeypatch.setattr(feedback, "items_of", lambda ids: [row[0].model_dump() for row in candidates])
        monkeypatch.setattr(feedback, "attempted_question_ids", lambda user_id: set(seen))
        monkeypatch.setattr(feedback, "_reviewed_pairs", lambda: {("source", topic, error, key) for key in approved})
        return feedback.feedback_for(
            diagnoses={"source": ErrorDiagnosis(error_type=error, knowledge_id=topic, confidence=.99)},
            items={"source": short("source", "Bài gốc có các dữ kiện khác.")},
            transcripts={"source": transcript}, user_id="learner",
        )["source"]
    return run


def test_worked_operation_outranks_an_incidental_mention(select):
    choices = [(short("a", "Tìm tung độ điểm trên mặt phẳng cách đều.", r"Ta có $|x|=|x-4|$. Kết quả: 2"),),
               (short("z", "Tính khoảng cách từ điểm A đến mặt phẳng P.", FORMULA),)]
    selected = select(PLANE, STORY, choices)
    assert selected["practice_question_id"] == "z"
    assert "tử và mẫu" in selected["practice_reason"]
    assert "Giáo viên" not in selected["practice_reason"]
    assert "Kết quả:" not in json.dumps(selected, ensure_ascii=False)
    assert STORY not in json.dumps(selected, ensure_ascii=False)
    assert select(PLANE, STORY, choices, approved=["a"])["practice_question_id"] == "a"
    assert select(PLANE, STORY, choices, approved=["z"], seen=["z"])["practice_question_id"] == "a"
    assert select(PLANE, "Em cộng các hệ số rồi chia cho hai.", choices, error="format_error")["practice_question_id"] == "a"


def test_same_topic_and_label_different_steps_do_not_need_new_model_calls(select):
    candidates = [(short("a", r"Tính đạo hàm của $f(x)=\sin x$ tại 0.", "Kết quả: 1"),),
                  (short("b", r"Tính đạo hàm của $f(x)=x^2$ tại 1."),)]
    a = select("DAO_HAM", "Em dùng đạo hàm của sin x bằng âm cos x rồi thay số.", candidates)
    b = select("DAO_HAM", "Em hạ số mũ xuống rồi nhân với x bình phương.", candidates)
    assert a["practice_question_id"] == "a" and "lượng giác" in a["practice_reason"]
    assert b["practice_question_id"] == "b" and "lũy thừa" in b["practice_reason"]


def test_foundation_avoids_advanced_topic_and_prefers_one_skill(select):
    choices = [(short("a", "Kết hợp hai kỹ năng."), "base", "extra"),
               (short("b", "Bài kiểm tra riêng kiến thức nền."), "base"),
               (short("c", "Bài quay lại chủ đề khó ngay."), "base", "lesson"),
               (short("d", "Gợi ý đã mất liên kết chủ đề."), "extra")]
    result = select("base", STORY, choices, prerequisite=True, approved=["d", "c"])
    assert result["practice_question_id"] == "b"
    assert result["prerequisite_for"] == "lesson"
    assert "kiến thức nền" in result["practice_reason"]
    assert select("base", STORY, choices[2:], prerequisite=True)["practice_question_id"] is None


@pytest.mark.parametrize("topic, transcript, prompt, phrase", [
    ("TIEM_CAN", "Em dùng tiệm cận ngang để suy ra kết quả.", "Tìm tiệm cận ngang.", "ngang"),
    ("DAO_HAM", "Em giữ số mũ của 2x³.", r"Tính đạo hàm của $4x^{2}$.", "lũy thừa"),
    ("DIEM_CUC_TRI", "Em lấy mọi nghiệm mà không xét dấu.", "Biết đạo hàm, tìm số điểm cực trị.", "xét dấu"),
    ("GIA_TRI_NHO_NHAT", "Em chỉ xét hai đầu mút của đoạn.", "Tìm giá trị nhỏ nhất trên đoạn đã cho.", "hai đầu"),
    ("HAM_SO_DONG_BIEN", "Em đọc bảng biến thiên từ phải qua trái.",
     r"Đọc bảng biến thiên $\begin{array}{c|cc}x&0&1\\ f(x)&1&2\end{array}$, tìm giá trị lớn nhất.", "bảng biến thiên"),
])
def test_reason_describes_the_chosen_prompt(select, topic, transcript, prompt, phrase):
    choices = [(short("a", "Tính một giá trị."),), (short("b", prompt),)]
    result = select(topic, transcript, choices, error="wrong_condition")
    assert result["practice_question_id"] == "b" and phrase in result["practice_reason"]
