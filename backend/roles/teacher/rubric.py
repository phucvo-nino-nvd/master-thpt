from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

import re

from common.schema import Evaluation, QuestionType
from knowledge.bank.main import Item


CHOICE_RE = re.compile(
    r"(?:^|[.!?:,])\s*(?i:(?:vậy\s+)?(?:chọn|đáp án(?: đúng)?(?: là)?|tương ứng phương án))"
    r"[\s:]+[*$]*([A-D])[*$]*(?=[.!]|\s*$)", re.MULTILINE
)
CONCLUSION_RE = re.compile(
    r"(?:(?:^|[.!?]\s+)(?:Vậy|Khi đó|Kết quả)\b(?:[^$\n]*\blà)?[ ,:]+|\A(?=\$[^\n]*\Z))"
    r"\$*([^$\n:]+?)\$*(?: *\([a-z]+/[a-z]+\))?\.? *$", re.MULTILINE | re.IGNORECASE
)
RESULT_RE = re.compile(r"Kết quả:\s*([^\n_]+)")
VERDICT_RE = re.compile(r"\s*\**\s*(ĐÚNG|SAI)\b", re.IGNORECASE)

TRUE_FALSE_POINTS = (0.0, 0.1, 0.25, 0.5, 1.0)
KEYED_TYPES = {"multiple_choice", "true_false"}
MAX_POINTS: dict[str, float] = {
    "multiple_choice": 0.25,
    "true_false": 1.0,
    "short_answer": 0.5,
}


def question_score(
    question_type: QuestionType,
    correct: bool,
    part_correct: Sequence[bool] = (),
) -> float:
    if question_type == "true_false":
        return TRUE_FALSE_POINTS[min(sum(part_correct), 4)]

    if question_type not in MAX_POINTS:
        raise ValueError(f"No rubric for question type: {question_type}")

    return MAX_POINTS[question_type] if correct else 0.0


def maximum_score(item: Item) -> float:
    return question_score(item.type, True, [True] * len(item.parts))


def score_on_ten(earned: float, maximum: float) -> float:
    return round(10 * earned / maximum, 2) if maximum else 0.0


def apply_rubric(item: Item, student_answer: str | list[bool | None], evaluation: Evaluation) -> Evaluation:
    key = answer_of(item)

    if item.type == "true_false" and isinstance(key, list) and key:
        given = student_answer if isinstance(student_answer, list) else []

        evaluation = evaluation.model_copy(
            update={
                "part_correct": [
                    index < len(given) and given[index] == expected
                    for index, expected in enumerate(key)
                ]
            }
        )

    elif item.type == "multiple_choice" and isinstance(key, str) and key:
        evaluation = evaluation.model_copy(
            update={"correct": matches_key(key, student_answer)}
        )

    score = question_score(item.type, evaluation.correct, evaluation.part_correct)

    return evaluation.model_copy(
        update={
            "score": score,
            "correct": (
                bool(evaluation.part_correct) and all(evaluation.part_correct)
                if item.type == "true_false"
                else score == MAX_POINTS[item.type]
            ),
        }
    )


def answer_of(item: Item) -> str | list[bool]:
    solution = item.solution or ""

    if item.type == "multiple_choice":
        solution = solution.strip()
        results = list(CONCLUSION_RE.finditer(solution))
        if solution.casefold().count("lời giải") > 1 or len(results) > 1:
            return ""

        labels = set(CHOICE_RE.findall(solution))
        if results and results[0].end() == len(solution):
            def formula(text: str) -> str:
                return "".join(text.split()).lstrip("$").rstrip(".$").replace(r"\dfrac", r"\frac")

            value = formula(results[0].group(1))
            answers = {value}
            if not re.search(r"[<>!;]|,(?!\d)|\\(?:ne|le|ge|lor|land)\b", value):
                answers.add(value.rsplit("=", 1)[-1])
            answers.discard("")
            labels.update(option.label for option in item.options if formula(option.content) in answers)

        return labels.pop() if len(labels) == 1 else ""

    if item.type == "true_false":
        verdicts = []
        for part in item.parts:
            match = VERDICT_RE.match(part.solution or "")
            if not match:
                return []
            verdicts.append(match.group(1).upper() == "ĐÚNG")
        return verdicts

    if item.source_url.startswith("assignment:"):
        return solution.removeprefix("Kết quả:").strip()
    results = RESULT_RE.findall(solution)

    return results[-1].strip().rstrip(".") if results else ""


def settled(item: Item) -> bool:
    return item.type in KEYED_TYPES and bool(answer_of(item))


def normalize_answer(text: str, *, grouped: bool = False) -> str | Decimal:
    # JavaScript treats a pasted BOM as whitespace, including between digit groups.
    value = text.replace("\ufeff", " ").strip().replace("−", "-").replace("{,}", ",")
    if value.startswith("$") and value.endswith("$"):
        value = value[1:-1].strip()
    # A single dot can mean either decimal or thousands, but 0.043 never means 43.
    if grouped or "," in value or value.count(".") > 1:
        if re.fullmatch(r"[+-]?[1-9][0-9]{0,2}(?:\.[0-9]{3})+(?:,[0-9]+)?", value):
            value = value.replace(".", "")
    number = r"[+-]?\s*(?:(?:[0-9]+|[0-9]{1,3}(?:\s+[0-9]{3})+)(?:\s*[.,]\s*[0-9]*)?|[.,]\s*[0-9]+)"
    compact = "".join(value.split())
    if re.fullmatch(number, value):
        return Decimal(compact.replace(",", "."))
    return compact.casefold().rstrip(".")


def matches_key(key: str, student_answer: str | list[bool | None]) -> bool:
    if isinstance(student_answer, list):
        return False
    expected = normalize_answer(key)
    return normalize_answer(student_answer) == expected or (
        "." in student_answer and normalize_answer(student_answer, grouped=True) == expected
    )


def match_answer(item: Item, student_answer: str | list[bool | None]) -> Evaluation | None:
    key = answer_of(item)

    if not key:
        return None

    if isinstance(key, list):
        if not isinstance(student_answer, list) or student_answer != key:
            return None

        return apply_rubric(
            item,
            student_answer,
            Evaluation(
                score=0.0,
                correct=True,
                part_correct=[True] * len(key),
                feedback="Đúng cả các ý.",
            ),
        )

    if not matches_key(key, student_answer):
        if (item.type == "short_answer" and isinstance(student_answer, str)
                and isinstance(normalize_answer(key), Decimal)
                and isinstance(normalize_answer(student_answer), Decimal)):
            return Evaluation(score=0, correct=False, feedback=f"Chưa đúng, đáp án là {key}.")
        return None

    return apply_rubric(
        item,
        student_answer,
        Evaluation(
            score=0.0,
            correct=True,
            feedback=f"Đúng, đáp án là {key}.",
        ),
    )

def key_evaluation(item: Item, student_answer: str | list[bool | None]) -> Evaluation | None:
    key = answer_of(item)

    if not key:
        return None

    return match_answer(item, student_answer) or apply_rubric(
        item,
        student_answer,
        Evaluation(
            score=0.0,
            correct=False,
            feedback="Chưa đúng hết các ý." if isinstance(key, list) else f"Chưa đúng, đáp án là {key}.",
        ),
    )
