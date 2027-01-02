from pathlib import Path
from unittest.mock import MagicMock, Mock

import base64
import json
import os
import pytest
import sys

from common.schema import Document
from knowledge.bank.main import document_to_items, make_item_id
from roles.crawler.schema import CrawledDoc, CrawlerRequest, CrawlerResponse
from roles.parser import main as parser
from roles.parser.main import question_options
from roles.parser.refine import refine
from roles.teacher.rubric import answer_of


ROOT = Path(__file__).resolve().parents[3]


def test_log_parentheses_require_agreement_with_both_repeated_stem_and_solution():
    stem = r"Tìm $a = \log_6 1 + 2^b + 3^b$."
    formula = r"\log_6(1 + 2^b + 3^b)"
    corrected = f"Tìm $a = {formula}$."
    for repeated, working, expected in (
        (corrected, formula, corrected),
        (corrected, "6^a", stem),
        ("Tìm b.", formula, stem),
    ):
        lines = ["PHẦN I", f"Câu 46: {stem}", "HƯỚNG DẪN GIẢI", "PHẦN I", f"Câu 46: {repeated}", working]
        ocr = {"children": [{"block_type": "Page", "children": [{"html": line} for line in lines]}]}
        assert refine(ocr, "qa", "QA").questions[0].content == expected


def test_end_marker_with_instructions_keeps_the_data_table_but_not_the_answer_sheet():
    lines = [
        "PHẦN I", "Câu 1: Cho bảng số liệu sau.",
        "<table><tr><td>12</td><td>34</td></tr></table>",
        "A. 12 B. 34 C. 46 D. 22",
        "----- HẾT -----<br>Thí sinh không được sử dụng tài liệu.",
        "<table><tr><td>Mã 101</td><td>C</td></tr></table>",
    ]
    ocr = {"children": [{"block_type": "Page", "children": [{"html": text} for text in lines]}]}
    question, = refine(ocr, "qa", "QA").questions
    assert "<td>12</td><td>34</td>" in question.content
    assert "Thí sinh" not in question.content and "Mã 101" not in question.content
    assert [option.label for option in question.options] == list("ABCD")


def test_option_grid_keeps_math_without_table_tags():
    blocks = [
        {"html": "PHẦN I"},
        {"html": "Câu 11. Chọn nguyên hàm."},
        {"block_type": "ListGroup", "html": (
            "<table><tr><td><b>A.</b> <math>x+C</math>.</td><td>B. <math>x^2+C</math>.</td></tr>"
            "<tr><td>C. <math>x^3+C</math>.</td><td>D. <math>x^4+C</math>.</td></tr></table>"
        )},
    ]
    question, = refine({"children": [{"block_type": "Page", "children": blocks}]}, "qa", "QA").questions
    assert question.content == "Chọn nguyên hàm."
    assert [(o.label, o.content) for o in question.options] == [
        ("A", "$x+C$."), ("B", "$x^2+C$."), ("C", "$x^3+C$."), ("D", "$x^4+C$."),
    ]


def test_two_exams_with_repeated_numbers_keep_separate_solutions(tmp_path, monkeypatch):
    monkeypatch.setattr(parser, "__file__", str(tmp_path / "backend/roles/parser/main.py"))
    pages = []
    for i, key in enumerate(("B", "A")):
        lines = [
            "CHƯƠNG IX", "ĐỀ TEST SỐ 01", "PHẦN I",
            f"Câu 6: Đề {i + 1}<br>A. 13. B. 11. C. 10. D. 12.",
            "HẾT", "HƯỚNG DẪN GIẢI", "PHẦN I", f"Câu 6: Chọn {key}.",
        ]
        pages.append({"block_type": "Page", "page": i, "children": [{"html": text} for text in lines]})
    ocr = {"children": pages}
    convert = Mock(return_value=Mock(json=ocr, images={}))
    monkeypatch.setattr(parser, "DatalabClient", Mock(return_value=Mock(convert=convert)))
    doc = CrawledDoc(url="https://toanmath.com/exams.pdf", title="Đạo hàm")
    crawled = CrawlerResponse(request=CrawlerRequest(grade=12, concept="Đạo hàm"), query="", docs=[doc], missing=0)
    paths = parser.parse_question(crawled, provider="datalab")
    assert len(paths) == 2
    items = [document_to_items(Document.model_validate_json(path.read_text()))[0] for path in paths]
    assert items[0].id == make_item_id(doc.url, "I", "6")
    assert items[0].id != items[1].id
    assert [item.solution for item in items] == ["Chọn B.", "Chọn A."]
    assert all([option.label for option in item.options] == list("ABCD") for item in items)
    assert all("A. 13" not in item.content for item in items)
    preview = document_to_items(refine(ocr, doc.url, doc.title))
    assert [answer_of(item) for item in preview] == ["B", "A"]
    assert len({item.id for item in preview}) == 2


def test_recovered_parts_use_the_answer_table_and_ignore_graph_labels():
    lines = [
        "PHẦN II", "Câu 3: Cho đồ thị (C).<br>a) Đồ thị (C) qua O.<br>b) Hai.<br>c) Ba.<br>d) Bốn.",
        "HƯỚNG DẪN GIẢI", "PHẦN II", "Câu 3: Cho đồ thị (C).", "a) Đồ thị (C) qua O.", "Lời giải",
        "<table><tr><td>a) Đúng</td><td>b) Sai</td><td>c) Đúng</td><td>d) Sai</td></tr></table>",
    ]
    ocr = {"children": [{"block_type": "Page", "children": [{"html": text} for text in lines]}]}
    item, = document_to_items(refine(ocr, "qa", "QA"))
    assert [p.label for p in item.parts] == list("abcd")
    assert "(C)" in item.content and "(C)" in item.parts[0].content
    assert answer_of(item) == [True, False, True, False]


def test_smartreader_is_opt_in_and_does_not_replace_datalab_output(tmp_path, monkeypatch):
    monkeypatch.setattr(parser, "__file__", str(tmp_path / "backend/roles/parser/main.py"))
    monkeypatch.setitem(parser.CONFIG["providers"], "ocr", "datalab")
    doc = CrawledDoc(url="https://toanmath.com/exam.pdf", title="exam")
    crawled = CrawlerResponse(request=CrawlerRequest(grade=12, concept="Hàm số"), query="", docs=[doc], missing=0)
    convert = Mock(return_value=Mock(json={"children": []}, images={"fig.jpg": "YWJj"}))
    monkeypatch.setattr(parser, "DatalabClient", Mock(return_value=Mock(convert=convert)))
    get, post = MagicMock(), Mock()
    monkeypatch.setattr(parser.requests, "get", get)
    monkeypatch.setattr(parser.requests, "post", post)

    original, = parser.parse_question(crawled)
    get.assert_not_called()
    post.assert_not_called()
    assert (original.parent / "images/fig.jpg").read_bytes() == b"abc"
    assert original == tmp_path / "artifacts/data/exam/refined.json"

    for key in ("TOKEN_ID", "TOKEN_KEY", "ACCESS_TOKEN"):
        monkeypatch.setenv("VNPT_SMARTREADER_" + key, "test")
    response = get.return_value.__enter__.return_value
    response.status_code = 200
    response.iter_content.return_value = [b"%PDF-test"]
    cells = [
        {"type": "Paragraph", "text": "PHẦN I\nCâu 1. Chọn đáp án."},
        *({"type": "Formula", "text": r"\text{" + label + ".} x < " + str(i)} for i, label in enumerate("ABCD")),
        {"type": "Footer", "text": "Trang 1"},
    ]
    post.side_effect = [
        Mock(status_code=200, **{"json.return_value": {"message": "IDG-00000000", "object": obj}})
        for obj in ({"hash": "hash-1"}, {"paragraphs": [{"cells": cells}]})
    ]
    preview, = parser.parse_question(crawled, provider="smartreader")
    convert.assert_called_once_with(file_url=doc.url, options=question_options)
    assert post.call_args_list[0].kwargs["files"]["file"][1] == b"%PDF-test"
    assert post.call_args_list[0].kwargs["data"]["title"] == "exam.pdf"
    assert post.call_args_list[1].kwargs["json"]["file_hash"] == "hash-1"
    assert preview == tmp_path / "artifacts/smartreader/exam/refined.json"
    assert json.loads(original.read_text())["questions"] == []
    question, = json.loads(preview.read_text())["questions"]
    assert question["options"] == [{"label": label, "content": "$x < " + str(i) + "$"} for i, label in enumerate("ABCD")]


def test_smartreader_default_allows_images_word_and_datalab_override(monkeypatch, tmp_path):
    monkeypatch.setattr(parser, "__file__", str(tmp_path / "backend/roles/parser/main.py"))
    monkeypatch.setitem(parser.CONFIG["providers"], "ocr", "smartreader")
    reader = Mock(return_value={"paragraphs": []})
    datalab = Mock()
    datalab.return_value.convert.return_value = Mock(json={"children": []}, images={})
    monkeypatch.setattr(parser, "scan_smartreader", reader)
    monkeypatch.setattr(parser, "DatalabClient", datalab)

    parser.parse_question(b"%PDF-test")
    datalab.assert_not_called()
    parser.parse_question(b"\x89PNG\r\n\x1a\n")
    parser.parse_question(b"%PDF-test", provider="datalab")
    doc = CrawledDoc(url="https://toanmath.com/exam.docx?v=1", title="exam")
    parser.parse_question(CrawlerResponse(request=CrawlerRequest(grade=12, concept="Hàm số"), query="", docs=[doc], missing=0))
    assert datalab.return_value.convert.call_count == 3
    assert datalab.return_value.convert.call_args.kwargs["file_url"] == doc.url
    reader.assert_called_once_with(b"%PDF-test")


def test_smartreader_requires_credentials_before_downloading(monkeypatch):
    monkeypatch.delenv("VNPT_SMARTREADER_TOKEN_KEY", raising=False)
    monkeypatch.setattr(parser.requests, "get", lambda *a, **kw: pytest.fail("Unexpected download"))
    with pytest.raises(RuntimeError, match="SmartReader"):
        parser.scan_smartreader("https://toanmath.com/exam.pdf")


if __name__ == "__main__":
    pdf_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "sample.pdf"
    grade = int(sys.argv[2]) if len(sys.argv) > 2 else None

    client = parser.DatalabClient(api_key=os.getenv("DATALAB_API_KEY"))
    result = client.convert(file_path=pdf_path, options=question_options)

    document_dir = ROOT / "artifacts" / "data" / pdf_path.stem
    images_dir = document_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)

    with open(document_dir / "raw.json", "w", encoding="utf-8") as f:
        json.dump({"ocr": result.json}, f, ensure_ascii=False, indent=2)

    for image_name, image in (result.images or {}).items():
        with open(images_dir / image_name, "wb") as f:
            f.write(base64.b64decode(image))

    refined = refine(
        ocr=result.json,
        source_url=str(pdf_path),
        title=pdf_path.stem,
        image_path_prefix="images",
        grade=grade,
    )

    refined_path = document_dir / "refined.json"
    with open(refined_path, "w", encoding="utf-8") as f:
        json.dump(refined.model_dump(), f, ensure_ascii=False, indent=2)

    print(f"{refined_path}: {len(refined.questions)} câu")

    for question in refined.questions:
        print(
            f"  PHẦN {question.section} - Câu {question.number}"
            f" [{question.type}]"
            f" options={len(question.options)}"
            f" parts={len(question.parts)}"
            f" images={len(question.images)}"
            f" solution={'có' if question.solution else 'không'}"
        )
