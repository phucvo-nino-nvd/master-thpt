from __future__ import annotations

from unittest.mock import Mock

from roles.teacher.rubric import answer_of, apply_rubric, key_evaluation, match_answer, settled
from common.schema import Evaluation
from knowledge.bank.main import Item


def choice_item(solution: str) -> Item:
    return Item.model_validate(
        {
            "id": "q2",
            "source_url": "http://x/a.pdf",
            "source_title": "a",
            "section": "Phần I",
            "number": "1",
            "grade": 12,
            "type": "multiple_choice",
            "content": "c",
            "options": [{"label": label, "content": label} for label in "ABCD"],
            "parts": [],
            "images": [],
            "solution": solution,
        }
    )


KEYED_CHOICE = choice_item("Lời giải. Chọn **A**.")
UNKEYED_CHOICE = choice_item("Lời giải bị mất đáp án.")


ITEM = Item.model_validate(
    {
        "id": "q1",
        "source_url": "http://x/a.pdf",
        "source_title": "a",
        "section": "Phần II",
        "number": "1",
        "grade": 12,
        "type": "true_false",
        "content": "c",
        "options": [],
        "parts": [
            {"label": "a", "content": "a", "solution": "ĐÚNG."},
            {"label": "b", "content": "b", "solution": "**SAI**."},
        ],
        "images": [],
        "solution": "",
    }
)


def test_part_correct_comes_from_the_reference_solution_not_the_llm():
    graded = apply_rubric(ITEM, [True, False], Evaluation(score=0.0, correct=False, feedback="", part_correct=[False, False]))

    assert graded.part_correct == [True, True]
    assert graded.correct


def test_missing_answers_stay_wrong_and_keep_one_flag_per_part():
    graded = apply_rubric(ITEM, [], Evaluation(score=0.0, correct=False, feedback="", part_correct=[True, True]))

    assert graded.part_correct == [False, False]
    assert not graded.correct


def test_choice_key_overrules_the_llm_in_both_directions():
    wrong = apply_rubric(KEYED_CHOICE, "B", Evaluation(score=0.0, correct=True, feedback=""))

    assert not wrong.correct
    assert wrong.score == 0.0

    right = apply_rubric(KEYED_CHOICE, "A", Evaluation(score=0.0, correct=False, feedback=""))

    assert right.correct
    assert right.score == 0.25


def test_choice_without_a_key_still_leaves_the_verdict_to_the_llm():
    graded = apply_rubric(UNKEYED_CHOICE, "B", Evaluation(score=0.0, correct=True, feedback=""))

    assert graded.correct


def test_only_a_keyed_choice_skips_the_verifier():
    assert settled(KEYED_CHOICE)
    assert not settled(UNKEYED_CHOICE)


def test_choice_key_requires_an_unambiguous_verdict():
    for text in ("Đáp án B.", "Đáp án đúng là **B**.", "Kết quả là 2, tương ứng phương án B."):
        assert answer_of(choice_item(text)) == "B"
    for text in ("Chọn cách tính.", "Đáp án C là sai.", "Em chọn B.", "Chọn A. Đáp án B."):
        assert answer_of(choice_item(text)) == ""


def test_final_formula_must_match_one_entire_option():
    item = choice_item(r"Vậy $y' = \frac{1}{2\sqrt{x}}$.")
    for option, value in zip(item.options, (r"2\sqrt{x}", r"\frac{1}{2\sqrt{x}}", r"\frac{1}{\sqrt{x}}", r"\sqrt{x}")):
        option.content = f"${value}$."
    assert answer_of(item) == "B"
    assert key_evaluation(item, "B").correct
    item.solution = r"$\dfrac{1}{2\sqrt{x}}$"
    assert answer_of(item) == "B"
    item.options[0].content = item.options[1].content
    assert answer_of(item) == ""


def test_intermediate_or_mixed_solutions_do_not_set_a_key():
    item = choice_item("Khi đó, vận tốc của chuyển động là $v(1) = 13$ (m/s).")
    item.options[0].content = "13."
    assert answer_of(item) == "A"
    for text in (
        "Ta có $v(1) = 13$.",
        "Suy ra $v(1) = 13$.",
        "Vậy $v(1) = 11$.\nVậy $v(1) = 13$.",
        "Vậy $x = 11, y = 13$.",
        "Vậy $x >= 13$.",
        "Chọn B.\nVậy $v(1) = 13$.",
        "Lời giải\nChọn A.\nLời giải\nVậy $v(1) = 13$.",
    ):
        item.solution = text
        assert answer_of(item) == ""


def test_key_evaluation_grades_both_ways_without_the_llm():
    assert key_evaluation(KEYED_CHOICE, "A").correct
    wrong = key_evaluation(KEYED_CHOICE, "B")
    assert not wrong.correct and wrong.score == 0.0
    partial = key_evaluation(ITEM, [True, True])
    assert partial.part_correct == [True, False] and not partial.correct
    assert key_evaluation(UNKEYED_CHOICE, "A") is None


def test_short_answers_compare_exact_decimal_values():
    for key, reply in (
        ("1990", "1990,0"), ("43", "43.0"), ("5,91", "5,910"), ("-0.20", "$-,2$"), ("0", "-0.0"),
        ("1990", "1.990"), ("1,99", "1.990"), ("1990", "1\ufeff990,0"), ("-1000000,5", "-1.000.000,50"),
        ("5,91", " $5{,}91$ "), ("-43", "− 43"),
    ):
        item = ITEM.model_copy(update={"type": "short_answer", "parts": [], "solution": f"Kết quả: {key}"})
        assert key_evaluation(item, reply).correct
        assert not match_answer(item, "43,1").correct
        for wrong in ("43,1", "43.0000000000000001", "43 cm", "", "4\ufeff3", "0.043", "4$3", "1.990,1"):
            assert not key_evaluation(item, wrong).correct


def test_numeric_miss_still_reaches_diagnosis_with_feedback(monkeypatch):
    import main

    item = ITEM.model_copy(update={"type": "short_answer", "parts": [], "solution": "Kết quả: 43"})
    monkeypatch.setattr(main, "evaluate", Mock(side_effect=AssertionError))
    monkeypatch.setattr(main, "verify", Mock(side_effect=AssertionError))
    monkeypatch.setattr(main, "diagnose_answer", Mock(return_value=None))
    monkeypatch.setattr(main, "run_learner", Mock(return_value={"knowledge_states": []}))
    monkeypatch.setattr(main, "restock_concept", lambda *args, **kwargs: (None, None))
    submission = {"item": item, "student_answer": "43,1"}
    result = main.grade([submission], user_id="student")["final_evaluations"][0]
    assert not result.correct and result.score == 0 and "43" in result.feedback
    main.diagnose_answer.assert_called_once_with(item, "43,1", result, result)
    assert not main.run_learner.call_args.kwargs["attempts"][0]["correct"]
