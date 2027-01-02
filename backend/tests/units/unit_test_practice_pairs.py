"""Each practice question must expose the same mistake: repeating it has to give a different answer."""

from pathlib import Path

import csv
import json
import sqlite3

import pytest
import sympy as sp

from knowledge.bank.dedup import make_fingerprint
from knowledge.bank.main import Item, question_issue
from knowledge.graph.query import requires
from roles.learner.feedback import GUIDANCE, _usable
from roles.teacher.rubric import answer_of

ROOT = Path(__file__).resolve().parents[3]
SOURCE = "generated://cau-tu-soan-chua-loi"
DEMO = "tu-soan://de-demo-chua-loi-01"
FOLDERS = {SOURCE: "Câu tự soạn: Chữa lỗi theo bước", DEMO: "Đề demo tự soạn: Chữa lỗi theo bước"}
BANK = {
    item.id: item
    for item in map(Item.model_validate_json, (ROOT / "artifacts/item_bank.jsonl").read_text("utf-8").splitlines())
}
with open(ROOT / "handoff/bao/pairs.csv", encoding="utf-8", newline="") as file:
    PAIRS = list(csv.DictReader(file))

x = sp.symbols("x", real=True)


def key(item: Item) -> str:
    answer = answer_of(item)
    return " ".join("Đ" if verdict else "S" for verdict in answer) if isinstance(answer, list) else answer


def distance(point, plane):
    """The two quantities of the formula, kept apart so that a swap can be tested."""
    *normal, constant = plane
    return abs(sum(a * b for a, b in zip(normal, point)) + constant), sp.sqrt(sum(a * a for a in normal))


def lowest(f, points):
    return min(f.subs(x, point) for point in points)


def turning_points(f, left, right):
    return [root for root in sp.solveset(sp.diff(f, x), x, sp.Interval.open(left, right))]


def verdicts(*values):
    return " ".join("Đ" if value else "S" for value in values)


def worked() -> dict[str, tuple]:
    """Correct answer, then the answer of a student who repeats the mistake, both computed from the stem."""
    top, bottom = distance((2, -1, 3), (2, -2, 1, 3))
    small, five = distance((1, -2, 3), (3, 0, 4, -14))
    inside = x**3 - 12 * x + 1
    signed = x**3 - 27 * x
    cubic = 2 * x**3 - 9 * x + 1
    slope = (x - 1) ** 2 * (x + 2) * (x - 4)
    roots = sorted(sp.solve(slope, x))
    changes = [r for r in roots if slope.subs(x, r - sp.Rational(1, 2)) * slope.subs(x, r + sp.Rational(1, 2)) < 0]

    def extremum(points):
        return verdicts(slope.subs(x, 1) == 0, 1 in points, len(points) == 3, 4 in points)

    def domain(allowed):
        return verdicts(*(allowed(2 * point - 6) for point in (4, 3, 4.1, 2)))

    # f'(x) = 3(x - 2)(x + 2) on (1; 2) and (2; 5): the signs read from the table.
    table = x**3 - 12 * x

    def sign_table(left, right):
        lowest_at = 1 if left > 0 and right > 0 else 2
        return verdicts(sp.diff(table, x).subs(x, 2) == 0, left > 0, right > 0, lowest_at == 1)

    def antiderivative(power):
        return -sp.cos(3 * x) / 3 + power

    return {
        "plane_formula": (top / bottom, bottom / top),
        "plane_divide": (small / five, five / small),
        "plane_axes": (distance((4, -7, 2), (1, 0, 0, 0))[0], distance((4, -7, 2), (0, 0, 1, 0))[0]),
        "min_inside": (lowest(inside, [0, 3, *turning_points(inside, 0, 3)]), lowest(inside, [0, 3])),
        "min_sign": (lowest(signed, [0, 5, *turning_points(signed, 0, 5)]), 27 * 3 - 3**3),
        "derivative": (sp.diff(cubic, x), 6 * x**2 - 9 * x),
        "extremum": (extremum(changes), extremum(roots)),
        "domain": (domain(lambda base: base > 0), domain(lambda base: base >= 0)),
        "antiderivative": (antiderivative(5**x / sp.log(5)), antiderivative(5**x * sp.log(5))),
        "sign_table": (sign_table(*(sp.diff(table, x).subs(x, point) for point in (1.5, 3))), sign_table(1, 1)),
        "conditional": (sp.Rational(4, 20), sp.Rational(4, 8)),
    }


# The value behind each option of the multiple-choice questions.
OPTIONS = {
    "plane_formula": [sp.Rational(1, 4), 12, 4, sp.Rational(4, 3)],
    "derivative": [6 * x**2 - 9 * x, 6 * x**2 - 9, 6 * x**2 - 8, 6 * x**2],
    "antiderivative": [
        -sp.cos(3 * x) / 3 + 5**x * sp.log(5), -sp.cos(3 * x) / 3 + 5**x / sp.log(5),
        sp.cos(3 * x) / 3 + 5**x / sp.log(5), -3 * sp.cos(3 * x) + 5**x / sp.log(5),
    ],
}
ORDER = [
    "plane_formula", "plane_divide", "plane_axes", "min_inside", "min_sign",
    "derivative", "extremum", "domain", "antiderivative", "conditional",
    # The demo paper leads to the same practice questions.
    "plane_formula", "plane_divide", "min_inside", "derivative", "sign_table", "extremum", "conditional",
]


def written(name: str, value) -> str:
    if name in OPTIONS:
        return next(label for label, option in zip("ABCD", OPTIONS[name]) if sp.simplify(option - value) == 0)
    return value if isinstance(value, str) else f"{float(value):g}".replace(".", ",")


@pytest.mark.parametrize("name, pair", list(zip(ORDER, PAIRS, strict=True)), ids=ORDER)
def test_repeating_the_mistake_gives_another_answer(name, pair):
    item = BANK[pair["practice_id"]]
    right, again = (written(name, value) for value in worked()[name])
    assert right == pair["correct_answer"] == key(item)
    assert again == pair["repeated_error_answer"] != right
    if item.type == "multiple_choice":
        assert again in {option.label for option in item.options}


def test_the_antiderivative_options_hold_exactly_one_correct_answer():
    target = sp.sin(3 * x) + 5**x
    assert [sp.simplify(sp.diff(option, x) - target) == 0 for option in OPTIONS["antiderivative"]] == [False, True, False, False]


def test_pairs_name_real_questions_concepts_and_errors():
    nodes, edges = requires()
    with sqlite3.connect(f"file:{ROOT / 'artifacts/learner/learner.db'}?mode=ro", uri=True) as db:
        tags = {}
        for question, concept in db.execute("SELECT question_id, knowledge_id FROM question_knowledge"):
            tags.setdefault(question, set()).add(concept)
    for pair in PAIRS:
        source, concept = pair["source_id"], pair["knowledge_id"]
        assert concept in nodes and pair["error_type"] in GUIDANCE
        # The same boundary as the app: a concept of the source or one it builds on.
        assert concept in tags[source] or any((tag, concept) in edges for tag in tags[source])
        assert concept in tags[pair["practice_id"]]
        assert answer_of(BANK[source]) and _usable(BANK[pair["practice_id"]])
        assert not question_issue(BANK[pair["practice_id"]])
    assert len({pair["practice_id"] for pair in PAIRS}) == 11


def test_the_app_list_has_the_same_links_and_no_answers():
    with open(ROOT / "artifacts/practice_pairs.csv", encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    names = ["source_id", "practice_id", "knowledge_id", "error_type", "review_status"]
    assert list(rows[0]) == names
    assert rows == [{name: pair[name] for name in names} for pair in PAIRS]


@pytest.mark.parametrize("source", FOLDERS)
def test_self_written_questions_match_their_source_file_and_duplicate_nothing(source):
    items = [item for item in BANK.values() if item.source_url == source]
    document = json.loads((ROOT / "artifacts/data" / FOLDERS[source] / "refined.json").read_text("utf-8"))
    fields = {"section", "number", "type", "content", "options", "parts", "solution"}
    items.sort(key=lambda item: (item.section, int(item.number)))
    assert [item.model_dump(include=fields) for item in items] == [
        {name: question[name] for name in fields} for question in document["questions"]
    ]
    prints = [make_fingerprint(item) for item in BANK.values()]
    assert all(prints.count(item.fingerprint) == 1 and item.fingerprint == make_fingerprint(item) for item in items)
    used = {pair["practice_id" if source == SOURCE else "source_id"] for pair in PAIRS}
    assert {item.id for item in items} == {question for question in used if BANK[question].source_url == source}


def test_demo_paper_keys_and_the_answers_its_mistakes_lead_to():
    minimum, extremum, plane, survey = sorted(
        (item for item in BANK.values() if item.source_url == DEMO), key=lambda item: (item.section, item.number),
    )
    f = x**3 - 48 * x
    assert [lowest(f, [1, 7, *turning_points(f, 1, 7)]), lowest(f, [1, 7])] == [-128, -47]
    # Keeping 48x as its own derivative moves the turning points out of the interval.
    assert not [root for root in sp.solve(3 * x**2 - 48 * x, x) if 1 < root < 7]
    assert key(minimum) == "A" and minimum.options[1].content == "$-47$."

    slope = x**2 * (x + 1) * (x - 3)
    half = sp.Rational(1, 2)
    roots = sp.solve(slope, x)
    changes = [root for root in roots if slope.subs(x, root - half) * slope.subs(x, root + half) < 0]
    assert (len(changes), len(roots), key(extremum)) == (2, 3, "B")

    top, bottom = distance((1, 0, 2), (2, -1, 2, -5))
    assert (top, bottom) == (1, 3) and key(plane) == "Đ Đ S Đ"
    assert sp.Rational(30, 50) != sp.Rational(30, 100) and key(survey) == "Đ Đ S Đ"


def test_ignoring_the_condition_does_not_give_the_conditional_probability():
    """4 of 20 must differ from chess players in the class and from the two other ratios."""
    assert len({sp.Rational(4, 20), sp.Rational(8, 36), sp.Rational(4, 36), sp.Rational(4, 8), sp.Rational(20, 36)}) == 5
