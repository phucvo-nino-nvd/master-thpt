from pathlib import Path

import json
import sys
import pytest

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from common.schema import Document, Question, QuestionPart
from knowledge.bank.main import Item, build_item_bank, document_to_items, unbalanced_math
from main import tagger
from roles.learner.db import init_db
from roles.tagger.main import BATCH_SIZE, MAX_TAGS, node_names
from roles.teacher.rubric import answer_of, key_evaluation, maximum_score, score_on_ten


ROOT = BACKEND.parent
BANK_PATH = ROOT / "artifacts" / "item_bank.jsonl"


def load_bank(path: Path) -> list[Item]:
    return [
        Item.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_public_images_only_serve_exam_pictures(database_paths, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from api import router

    mount = next(route.app for route in router.app.routes if route.name == "images")
    monkeypatch.setattr(mount, "directory", tmp_path)
    monkeypatch.setattr(mount, "all_directories", [tmp_path])
    paper = tmp_path / "Đề Toán số 1"
    images = paper / "images"
    images.mkdir(parents=True)
    picture = next(router.IMAGES_DIR.glob("*/images/*.jpg")).read_bytes()
    (images / "Đồ thị.jpg").write_bytes(picture)
    (paper / "other.jpg").write_bytes(picture)
    for file in (paper / "refined.json", paper / "raw.json", images / "key.json", images / "fake.jpg"):
        file.write_text('{"answer":"A"}')
    (images / "link.jpg").symlink_to(paper / "other.jpg")

    with TestClient(router.app) as client:
        url = f"/api/images/{paper.name}/"
        for method in ("GET", "HEAD"):
            response = client.request(method, url + "images/Đồ thị.jpg")
            assert response.status_code == 200 and response.headers["content-type"] == "image/jpeg"
            assert response.content == (picture if method == "GET" else b"")
            for name in ("refined.json", "raw.json", "other.jpg", "images/key.json", "images/fake.jpg", "images/link.jpg"):
                assert client.request(method, url + name).status_code == 404


def test_bank_questions_have_complete_parts_and_balanced_delimiters():
    for item in load_bank(BANK_PATH):
        if item.type == "true_false":
            assert [part.label for part in item.parts] == list("abcd"), item.id
            assert all(part.content.strip() for part in item.parts), item.id

    def check(value):
        if isinstance(value, dict):
            for v in value.values():
                check(v)
        elif isinstance(value, list):
            for v in value:
                check(v)
        elif isinstance(value, str):
            assert not unbalanced_math(value), value

    for line in BANK_PATH.read_text().splitlines():
        check(json.loads(line))
    for path in (ROOT / "frontend/public/guest").glob("*.json"):
        check(json.loads(path.read_text()))


@pytest.mark.parametrize("text", [r"$$x", r"\(x", r"\[x", r"\[x\)", r"x\]", r"$x + $$y$$"])
def test_import_rejects_unclosed_or_mismatched_math(text):
    assert unbalanced_math(text)


def test_import_reports_unpaired_math_including_solutions():
    assert not unbalanced_math(r"Giá \$5 và $x$.")
    assert not unbalanced_math(r"\(a\) và \[b\], $$x^2$$, $x$$y$.")
    assert not unbalanced_math(r"$$\begin{array}{cc} $x$ & $y$ \\[2pt] 1 & 2 \end{array}$$")
    assert unbalanced_math(r"x\\$")
    q = Question(number="1", type="short_answer", content="Tính $x$.", solution=r"$\frac{1}{2}")
    doc = Document(source_url="test", title="Test", questions=[q])
    with pytest.warns(UserWarning, match="không thành cặp"):
        assert not document_to_items(doc)
    notices = []
    assert document_to_items(doc, notices=notices) and notices


def test_tien_giang_2024_q20_has_the_same_logarithm_in_stem_solution_and_source(tmp_path, monkeypatch):
    from math import isclose, log
    from knowledge.bank import main as bank
    from knowledge.bank.dedup import make_fingerprint

    item = next(q for q in load_bank(BANK_PATH) if q.id == "f232ef11-70ee-5158-9f58-7c6035234f15")
    source = ROOT / "artifacts" / "data" / item.source_title / "refined.json"
    doc = Document.model_validate_json(source.read_bytes())
    original = next(q for q in doc.questions if q.number == item.number)
    assert original.content == item.content == item.solution.splitlines()[0]
    assert r"\log_{a^2}(a^4 + a^3)" in item.content
    assert original.solution == item.solution
    assert r"\log_{a^2}(a^3(a+1))" in item.solution
    assert item.fingerprint == make_fingerprint(item)
    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "item_bank.jsonl")
    single = doc.model_copy(update={"questions": [original]})
    build_item_bank(single)
    build_item_bank(single)
    restored, = load_bank(bank.ITEM_BANK_PATH)
    assert (restored.id, restored.content, restored.solution) == (item.id, item.content, item.solution)
    assert restored.fingerprint == item.fingerprint
    assert answer_of(item) == "D"
    assert [key_evaluation(item, label).correct for label in "ABCD"] == [False, False, False, True]
    for a in (2, 0.5):
        value = log(a**4 + a**3, a**2)
        term = log(a + 1, a) / 2
        options = [2.5, 1.5 - term, 3.5, 1.5 + term]
        assert [isclose(value, choice) for choice in options] == [False, False, False, True]


def test_complex_number_formulas_match_the_printed_questions():
    bank = {q.id: q for q in load_bank(BANK_PATH)}
    first = bank["a7cb2d05-bae5-5888-92ee-1d9ce7f58ea8"]
    second = bank["37f93af6-110f-5988-bf9c-124181e809b8"]
    assert r"$T=|z_1^2+z_2^2|$" in first.content and "$T = 48$" in first.options[-1].content
    assert r"$P=|z_1-z_2|+|z_2-3+i|+|z_2+3+4i|$" in second.content
    assert r"$6 \sqrt 5$" in second.options[-1].content
    assert all("</td>" not in option.content for item in bank.values() for option in item.options)
    solution = bank["578c0e59-3d0a-526d-ba9d-a32bdc3e4137"].solution
    assert r"$P\geq |z+3w|-4=12\sqrt{2}-4$" in solution


def test_malformed_parts_stay_in_the_teacher_preview_only(tmp_path, monkeypatch):
    from knowledge.bank import main as bank

    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "bank.jsonl")
    document = Document(source_url="test", title="Test", questions=[
        Question(number=str(number), type="true_false", content="Xét các ý.",
                 parts=[QuestionPart(label=label, content=label) for label in labels])
        for number, labels in enumerate(["abbcd", "abcd"], 1)
    ])
    document.questions[0].parts[1].content = "$P("
    notices = []
    assert len(document_to_items(document, notices=notices)) == 2
    assert len(notices) == 1 and "a, b, b, c, d" in notices[0]
    with pytest.warns(UserWarning, match="Dòng 1: Câu 1 có nhãn a, b, b, c, d"):
        assert [item.number for item in build_item_bank(document)] == ["2"]
    assert [item["number"] for item in bank.load_items()] == ["2"]


def test_self_written_questions_have_readable_keys_and_single_option_labels():
    bank = {q.id[:8]: q for q in load_bank(BANK_PATH)}
    expected = {
        "8d7aca18": "A", "d74b1c54": "B", "a0b16663": "B", "7610f1cf": "2",
        "94ce32e9": "2", "4950f276": "2", "7e6b56c3": "A", "df393b45": "2",
        "08e296bd": "B", "19ed09d1": [True, True, False, True],
    }
    for prefix, key in expected.items():
        item = bank[prefix]
        assert answer_of(item) == key, prefix
        assert all(not o.content.startswith(f"{o.label}.") for o in item.options), prefix


def test_variation_tables_align_critical_points_and_intervals():
    bank = {q.id[:8]: q for q in load_bank(BANK_PATH)}
    for prefix in ("08e296bd", "7610f1cf", "d74b1c54", "19ed09d1", "94ce32e9", "a0b16663", "df393b45"):
        content = bank[prefix].content.replace(r"\!", "")
        columns, body = content.split(r"\begin{array}{")[1].split("}", 1)
        table = body.split(r"\end{array}")[0]
        x, derivative, values = [[cell.strip() for cell in row.split("&")] for row in table.split(r"\\")]
        assert len(x) == len(derivative) == len(values) == columns.count("c")
        assert all(x[1::2]) and not any(x[2::2])
        assert not derivative[1] and not derivative[-1]
        arrows = {"+": r"\nearrow", "-": r"\searrow"}
        assert [arrows[sign] for sign in derivative[2::2]] == values[2::2]
        if prefix == "df393b45":
            assert r"\mathbb{R}\setminus\{0\}" in content
            assert x[3:8:2] == ["-1", "0", "1"]
            assert derivative[3:8:2] == ["0", r"\parallel", "0"]
            assert values[5] == r"-\infty\parallel-\infty"


def test_printed_notation_is_preserved_in_the_demo_bank():
    bank = {q.id[:8]: q for q in load_bank(BANK_PATH)}
    for prefix, notation in {
        "f0736a66": r"Vectơ $\overrightarrow{AB}$", "6699e5f2": "biến cố độc lập",
        "087b8238": r"vectơ $\overrightarrow{AB}$", "b0916c34": r"\begin{cases}",
        "069c89f0": "tầm soát", "3258703d": r"\log_3^2(3x)", "e600e6c4": r"\log_2",
        "b1ea8601": "$y=|f(x^2+m-5)|$", "1b7d8146": "trên. Làm",
        "b759ca80": r"\mathrm{m}^2", "be833760": "m/s^2",
    }.items():
        assert notation in bank[prefix].content, prefix
    assert [o.content for o in bank["087b8238"].options] == [
        r"$\overrightarrow{" + name + "}$." for name in ("AA'", "D'C'", "CD", "AD")
    ]
    for option in bank["7bd014e1"].options:
        assert option.content.count("(x^3 + x^2 - 2x)") == option.content.count(r"\int") > 0


def test_published_solutions_keep_their_keys_and_justify_the_decisive_step():
    bank = {q.id[:8]: q for q in load_bank(BANK_PATH)}
    for prefix, (key, step) in {
        "4fb8a5fd": ("A", "Cấp số cộng"), "6699e5f2": ("D", "biến cố"),
        "069c89f0": ([True, True, False, False], r"\bar W"), "2789f17b": ("1856", "12 đỉnh"),
        "0c76ef52": ("1152", "Bỏ đường chéo này"), "e916bcec": ("5,91", r"V=2\int_0^a S(x)\,dx"),
        "41b35b92": ("", "Đạo hàm âm trên $(0;1)$"), "b1ea8601": ("C", "m-5<2"),
        "2f787d7d": ("D", "$x=0$ hoặc $x=2$"), "9baa9d25": ("D", r"$x=0$ hoặc $x=\pm\sqrt{3}$"),
        "0849662c": ("B", r"\right)'=\cos 2x-2^x"), "5d4c15f2": ("D", "hoặc $2y-1=-2y-13$"),
        "b671e7b8": ("D", r"AH\perp (A'BC)"), "7bd014e1": ("A", "F(x) & - & 0 & + & 0 & - & 0 & +"),
        "736efe4a": ("A", "h(-1)=f(-1)-1>0"), "00493b9d": ("C", "g(10)=-17353918"),
        "5b292998": ("C", "f(0)=5"),
    }.items():
        assert answer_of(bank[prefix]) == key and step in bank[prefix].solution, prefix
    assert bank["736efe4a"].solution.count(r"\begin{array}") == 2
    assert "biển cổ" not in bank["2789f17b"].solution


def test_demo_figures_match_their_inline_descriptions():
    bank = {q.id[:8]: q for q in load_bank(BANK_PATH)}
    for prefix, detail in {
        "087b8238": "B'", "65eb1c1b": "âm vô cực tới −2", "0c76ef52": "15 ô", "2789f17b": "A₁₂",
        "41b35b92": "−4, −3, −4", "5bee2f67": "qua 4", "9a7b5f54": "Cạnh AC",
        "736efe4a": "parabol", "b759ca80": "AD thẳng đứng", "2a01593e": "bên trái O",
        "c805a3cd": "BC'", "b29c21a9": "Đường gióng", "e916bcec": "đường thẳng y = 0,2",
    }.items():
        item = bank[prefix]
        image, = item.images
        assert detail in image.alt and f"![{image.alt}]({image.path})" in item.content
        assert (ROOT / "artifacts/data" / item.source_title / image.path).is_file()


def test_graph_descriptions_give_the_printed_marks_without_solving_the_question():
    bank = {q.id[:8]: q for q in load_bank(BANK_PATH)}
    for prefix, marks in {
        "65eb1c1b": ("Vạch đôi tại 1", "−2 tới dương vô cực", "âm vô cực tới −2"),
        "41b35b92": ("−1, 0, 1", "âm, 0, dương, 0, âm, 0, dương"),
        "2a01593e": ("Ox có mốc 1/2", "Oy có mốc 1"),
        "b29c21a9": ("mốc −1", "mốc −2", "chạm Ox tại O"),
    }.items():
        alt = bank[prefix].images[0].alt
        assert all(mark in alt for mark in marks), prefix
        for clue in ("cực đại", "cực tiểu", "nghịch biến", "tiệm cận", "x =", "y ="):
            assert clue not in alt.lower(), prefix


def test_reviewed_bank_answers():
    bank = {item.id: item for item in load_bank(BANK_PATH)}
    graph = bank["e5538fb4-205d-5533-90bf-8d23bb4c5574"]
    assert graph.images[0].path in graph.content and "<table" not in graph.content
    assert [option.label for option in graph.options] == list("ABCD")
    assert r"a^{\frac{5}{2}}" in bank["c34f53ab-cd4c-50eb-9657-6b907637700d"].content
    assert "Không tồn tại" in bank["062830bb-d8e8-5c5e-9cc5-c57b6e55040e"].options[3].content

    for question_id, correct in {
        "79878691-e89f-5f1c-a070-b79d87a1ffc0": "D",
        "c34f53ab-cd4c-50eb-9657-6b907637700d": "C",
        "062830bb-d8e8-5c5e-9cc5-c57b6e55040e": "D",
    }.items():
        item = bank[question_id]
        for label in "ABCD":
            result = key_evaluation(item, label)
            assert score_on_ten(result.score, maximum_score(item)) == (10 if label == correct else 0)

    for question_id, key in {
        "730d3ffe-e8c9-583e-90c5-44e50691afd5": "ĐĐĐS",
        "54b9b78f-2e71-5e4e-951c-eae4f9d0c7e0": "SĐĐĐ",
        "8aed2a80-231d-5b25-8419-f5b036ba862e": "ĐSĐS",
        "225c9c80-773a-583d-837a-75bace79bcde": "SSSĐ",
        "5e924a75-2443-548f-8adb-23973ad1397b": "ĐĐSS",
        "dcc8287a-001d-5606-b85d-4b9c95827ae3": "ĐĐSS",
    }.items():
        assert answer_of(bank[question_id]) == [label == "Đ" for label in key]


def check_attempts(tmp_path, monkeypatch, item, cases):
    from api.router import recorded
    from api.schema import SubmitRequest
    from history import db, main as history

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "history.db")
    db.init_db()
    for choice, score in cases.items():
        answer = choice if len(choice) == 1 else [None if c == "-" else c == "Đ" for c in choice]
        result = recorded(
            SubmitRequest(exam_id="test", answers=[]),
            [{"item": item, "student_answer": answer}],
            {"final_evaluations": [key_evaluation(item, answer)]},
            "student",
        )
        saved = history.get_history(result.history_id, user_id="student")
        assert result.total_score == saved.total_score == score
        assert saved.questions[0].student_answer == answer


def test_minimum_triangle_area(tmp_path, monkeypatch):
    from roles.teacher.main import reference_solution

    item = next(q for q in load_bank(BANK_PATH) if q.id == "79878691-e89f-5f1c-a070-b79d87a1ffc0")
    assert "M(-1;-1;1)" in reference_solution(item)
    assert "S=3" in item.solution
    check_attempts(tmp_path, monkeypatch, item, {"D": 10, "B": 0})


def test_power_quotient_matches_the_paper_and_solution():
    item = next(q for q in load_bank(BANK_PATH) if q.id == "c34f53ab-cd4c-50eb-9657-6b907637700d")
    formula = r"\frac{a^{\frac{5}{2}} b^{\frac{1}{2}}}{a^{\frac{3}{2}} b^{-\frac{3}{2}}}"
    assert formula in item.content and formula in item.solution
    assert [o.content for o in item.options] == ["$a^{-1}b^2$.", "$ab^{-1}$.", "$ab^2$.", "$ab$."]
    assert "= ab^2$" in item.solution


def test_tangents_with_optional_third_answer(tmp_path, monkeypatch):
    item = next(q for q in load_bank(BANK_PATH) if q.id == "730d3ffe-e8c9-583e-90c5-44e50691afd5")
    assert all("ít nhất một" in p.content for p in item.parts[2:])
    check_attempts(tmp_path, monkeypatch, item, {"ĐĐĐS": 10, "ĐĐĐĐ": 5, "ĐĐ-S": 5, "ĐĐ-Đ": 2.5})


def test_local_maximum_at_zero(tmp_path, monkeypatch):
    item = next(q for q in load_bank(BANK_PATH) if q.id == "54b9b78f-2e71-5e4e-951c-eae4f9d0c7e0")
    assert "b) đúng" in item.solution and "cực đại tại $x=0$" in item.solution
    check_attempts(tmp_path, monkeypatch, item, {"SĐĐĐ": 10, "SSĐĐ": 5})


def test_growth_has_no_global_maximum():
    item = next(q for q in load_bank(BANK_PATH) if q.id == "062830bb-d8e8-5c5e-9cc5-c57b6e55040e")
    assert r"[0; +\infty)" in item.content
    assert r"\nearrow & +\infty" in item.content
    assert r"N(t)\to+\infty" in item.solution
    assert "cực đại địa phương" in item.solution


@pytest.mark.parametrize("field", ["content", "option", "part", "solution", "part_solution"])
def test_answer_tables_are_preview_only(tmp_path, monkeypatch, field):
    from knowledge.bank import main as bank

    monkeypatch.setattr(bank, "ITEM_BANK_PATH", tmp_path / "bank.jsonl")
    grid = "<table><tr><th>Câu</th><th>Mã 101</th></tr><tr><td>1</td><td>A</td></tr></table>"
    items = load_bank(BANK_PATH)
    control = next(q for q in items if q.id == "9aa618ac-43a6-5725-b722-69848d6f0783")
    kind = "true_false" if field.startswith("part") else "multiple_choice"
    suspect = Question.model_validate(next(q for q in items if q.type == kind).model_dump())
    if field == "option":
        suspect.options[-1].content += grid
    elif field == "part":
        suspect.parts[0].content += grid
    elif field == "part_solution":
        suspect.parts[0].solution = grid
    else:
        setattr(suspect, field, "|1|2|3|4|5|6|7|8|\n|A|C|B|D|B|D|C|A|")
    doc = Document(source_url="test", title="Test", questions=[suspect, Question.model_validate(control.model_dump())])
    notices = []
    assert len(document_to_items(doc, notices=notices)) == 2
    assert len(notices) == 1 and "bảng đáp án" in notices[0]
    with pytest.warns(UserWarning, match="bảng đáp án"):
        kept, = build_item_bank(doc)
    assert kept.content == control.content and kept.content.count("<td>") == 14


def test_bank_retains_variation_tables_without_answer_grids():
    from knowledge.bank.main import question_issue

    items = load_bank(BANK_PATH)
    for item in items:
        assert question_issue(item) is None, item.id
    extrema = next(q for q in items if q.id == "3ce8b501-d236-5546-97bf-12810797491c")
    assert extrema.content.count("$-4$") == 2 and answer_of(extrema) == "C"
    minimum = next(q for q in items if q.id == "a32ba476-f2ef-5585-be50-07a7d62128dc")
    assert minimum.content.count("<td>") == 3 * 8


def test_answer_tables_need_context_in_the_same_table():
    from knowledge.bank.main import answer_table

    grades = "<table><tr>" + "".join(f"<td>{grade}</td>" for grade in "ABBCDABDAADA") + "</tr></table>"
    blood = "| A | B | AB | O | A | B |\n|---|---|---|---|---|---|\n| A | B | B | A | AB | O |"
    assert not answer_table("Tính tần suất loại A.\n" + grades)
    assert not answer_table("Thống kê nhóm máu\n" + blood)
    classes = "<table><tr><td>12A</td><td>12B</td><td>12C</td><td>12D</td></tr><tr><td>40</td><td>41</td><td>39</td><td>42</td></tr></table>"
    assert not answer_table(classes)
    assert not answer_table(classes.replace("A<", "-A<").replace("B<", "-B<").replace("C<", "-C<").replace("D<", "-D<"))
    assert answer_table("ĐÁP ÁN\n<table><tr><td>1.A 2.C</td><td>3.B 4.D</td></tr></table>")
    assert answer_table("| Mã đề | 1 | 2 | 3 | 4 |\n|---|---|---|---|---|\n| 101 | A | C | B | D |")
    assert answer_table("<table><tr><td>1.A</td><td>2.C</td><td>3.B</td><td>4.D</td></tr></table>")
    assert not answer_table("|Học sinh|1|2|3|4|\n|Xếp loại|A|B|B|A|")
    assert not answer_table("<table><tr><th>Mã 123</th></tr></table>\n" + grades)
    assert not answer_table("|Câu|1|2|3|\n\n" + blood)
    assert answer_table("**ĐÁP ÁN**\n<table><tr><td>1</td><td>2</td></tr><tr><td>A</td><td>C</td></tr></table>")
    grid = "| Câu | 1 | 2 | 3 | 4 |\n|---|---|---|---|---|\n| 834 | C | D | B | A |"
    assert answer_table("ĐÁP ÁN MÃ ĐỀ 834\n" + grid)
    assert answer_table(grid.strip("|").replace("|\n|", "\n"))
    assert answer_table(grades + "\n" + grid)


def test_every_statement_has_a_reviewed_key_and_matching_conclusion():
    items = [item for item in load_bank(BANK_PATH) if item.type == "true_false"]
    assert len(items) == 39
    for item in items:
        key = answer_of(item)
        assert len(key) == 4, item.id
        assert all(not p.content.startswith(p.label + ")") for p in item.parts)
        conclusion = ", ".join(
            f"{p.label}) {'đúng' if correct else 'sai'}" for p, correct in zip(item.parts, key)
        )
        assert item.solution.endswith(conclusion + "."), item.id


def test_key_can_be_repeated_before_the_explanation():
    from knowledge.bank.main import question_issue

    parts = [QuestionPart(label=c, content=c, solution="ĐÚNG.\n\nĐúng: theo định nghĩa.") for c in "abcd"]
    parts[1].solution = "SAI.\n\n**Sai**: thiếu điều kiện."
    question = Question(number="1", type="true_false", content="Xét các ý.", parts=parts)
    assert question_issue(question) is None
    assert answer_of(question) == [True, False, True, True]


@pytest.mark.parametrize("fault,reason", [
    ("empty", "thiếu nội dung ý c"),
    ("key", "thiếu đáp án ý c"),
    ("conflict", "có đáp án ý c khác với lời giải"),
    ("markdown", "có đáp án ý c khác với lời giải"),
    ("merged", "có lời giải ý c chứa đáp án ý d"),
    ("duplicate", "có nhiều đáp án cho ý c"),
])
def test_statement_warning_names_the_line_and_label(fault, reason):
    parts = [QuestionPart(label=c, content=c, solution="ĐÚNG.") for c in "abcd"]
    question = Question(number="7", type="true_false", content="Xét các ý.", parts=parts)
    if fault == "empty":
        parts[2].content = " "
    elif fault == "key":
        parts[2].solution = None
    elif fault == "duplicate":
        parts[2].solution = "ĐÚNG. SAI."
    elif fault == "markdown":
        question.solution = "Kết luận: **c)** **sai**."
    elif fault == "merged":
        parts[2].solution = "ĐÚNG.\n\nd) Đúng: theo định nghĩa."
    else:
        question.solution = "Mệnh đề c) sai."
    control = Question(number="6", type="short_answer", content="Tính $1+1$.")
    doc = Document(source_url="test", title="Test", questions=[control, question])
    with pytest.warns(UserWarning, match=f"Dòng 2: Câu 7 {reason}"):
        assert [q.number for q in document_to_items(doc)] == ["6"]


def test_guest_exams_follow_stations_and_use_distinct_reviewed_questions(tagged_bank, tmp_path, monkeypatch):
    from roles.learner import service
    from scripts import guest_exams

    source = guest_exams.OUT_DIR
    monkeypatch.setattr(guest_exams, "OUT_DIR", tmp_path)
    guest_exams.main()
    path, groups = service.quest_groups()
    keyed = service.keyed_questions()
    stations = [station for stage in path for station in stage["stations"] if service.keyed_only(groups[station["id"]], keyed)]
    seen = set()
    for mode in ("placement", "checkpoint"):
        name = f"{service.GRADE}-{mode}.json"
        exam = json.loads((tmp_path / name).read_text())
        assert exam == json.loads((source / name).read_text())
        for q in exam["questions"]:
            assert q["answer"] and q["id"] not in seen
            seen.add(q["id"])
        if mode == "placement":
            for q, station in zip(exam["questions"], stations[:service.PLACEMENT_QUESTIONS], strict=True):
                assert q["station"] == station["name"]
                assert q["id"] in service.station_questions(groups[station["id"]])
        else:
            assert exam["total_questions"] == service.STATION_QUESTIONS


def test_guest_exams_reject_unreviewed_sources(tmp_path, monkeypatch):
    from scripts import guest_exams

    monkeypatch.setattr(guest_exams, "OUT_DIR", tmp_path)
    item = next(q for q in guest_exams.load_items() if q["source_url"] not in guest_exams.GUEST_SOURCES)
    with pytest.raises(ValueError, match="nguồn chưa duyệt"):
        guest_exams.write("paper", {"question_ids": [item["id"]]})
    assert not (tmp_path / "paper.json").exists()


if __name__ == "__main__":
    init_db()
    refined_path = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else ROOT
        / "artifacts"
        / "data"
        / "Đề chính thức kỳ thi tốt nghiệp THPT năm 2026 môn Toán - TOANMATH.com"
        / "refined.json"
    )

    document = Document.model_validate_json(
        refined_path.read_text(encoding="utf-8")
    )

    items = build_item_bank(document)

    print(
        f"{refined_path}: {len(document.questions)} câu"
        f" -> {len(items)} item mới"
    )

    for item in items:
        print(
            f"  PHẦN {item.section} - Câu {item.number}"
            f" [{item.type}] {item.id}"
        )

    # Chạy lại cùng document phải ra 0 item mới (dedup + id deterministic).
    assert build_item_bank(document) == [], "dedup không chặn được lần chạy thứ 2"

    bank = load_bank(BANK_PATH)
    names = node_names()

    batches = -(-len(bank) // BATCH_SIZE)

    print(f"\n{BANK_PATH}: {len(bank)} item -> gọi LLM {batches} lần")

    tags = tagger(bank)

    for item in bank:
        labels = ", ".join(
            f"{names[knowledge_id]} ({knowledge_id})"
            for knowledge_id in tags[item.id]
        )

        print(f"  PHẦN {item.section} - Câu {item.number} -> {labels}")

    assert len(tags) == len(bank), "thiếu mapping cho một số item"
    assert all(1 <= len(ids) <= MAX_TAGS for ids in tags.values()), "số tag ngoài khoảng"
