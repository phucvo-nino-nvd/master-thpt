from pathlib import Path
from unittest.mock import MagicMock, Mock

import base64
import json
import pytest
import sys

from roles.crawler.schema import CrawledDoc, CrawlerRequest, CrawlerResponse
from roles.parser import main as parser
from roles.parser.main import client, question_options
from roles.parser.refine import refine


ROOT = Path(__file__).resolve().parents[3]


def test_smartreader_is_opt_in_and_does_not_replace_datalab_output(tmp_path, monkeypatch):
    monkeypatch.setattr(parser, "__file__", str(tmp_path / "backend/roles/parser/main.py"))
    doc = CrawledDoc(url="https://toanmath.com/exam.pdf", title="exam")
    crawled = CrawlerResponse(request=CrawlerRequest(grade=12, concept="Hàm số"), query="", docs=[doc], missing=0)
    convert = Mock(return_value=Mock(json={"children": []}, images={"fig.jpg": "YWJj"}))
    monkeypatch.setattr(client, "convert", convert)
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
    assert post.call_args_list[1].kwargs["json"]["file_hash"] == "hash-1"
    assert preview == tmp_path / "artifacts/smartreader/exam/refined.json"
    assert json.loads(original.read_text())["questions"] == []
    question, = json.loads(preview.read_text())["questions"]
    assert question["options"] == [{"label": label, "content": "$x < " + str(i) + "$"} for i, label in enumerate("ABCD")]


def test_smartreader_requires_credentials_before_downloading(monkeypatch):
    monkeypatch.delenv("VNPT_SMARTREADER_TOKEN_KEY", raising=False)
    monkeypatch.setattr(parser.requests, "get", lambda *a, **kw: pytest.fail("Unexpected download"))
    with pytest.raises(RuntimeError, match="SmartReader"):
        parser.scan_smartreader("https://toanmath.com/exam.pdf")


if __name__ == "__main__":
    pdf_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "sample.pdf"
    grade = int(sys.argv[2]) if len(sys.argv) > 2 else None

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
