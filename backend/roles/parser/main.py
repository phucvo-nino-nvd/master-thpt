from __future__ import annotations

from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4
from datalab_sdk import DatalabClient, ConvertOptions
from dotenv import load_dotenv

import base64
import json
import os
import re
import requests
import zlib

from common.schema import Document
from common.utils import write_json
from ..crawler.refine import page_count
from ..crawler.schema import CrawledDoc, CrawlerResponse
from .refine import append_content, image_markers, parse_html, refine, refine_exams, smartreader_blocks


load_dotenv(override=True)

client = DatalabClient(api_key=os.environ.get("DATALAB_API_KEY"))

READER_SOURCES = {"toanmath.com", "www.toanmath.com", "drive.google.com", "drive.usercontent.google.com"}
MAX_PDF_BYTES = 32 * 1024 * 1024

question_options = ConvertOptions(
    output_format="json",
    disable_image_extraction=False,
    disable_image_captions=False,
    mode="balanced"
)

textbook_options = ConvertOptions(
    output_format="markdown",
    disable_image_extraction=True,
    disable_image_captions=True,
)


class SmartReaderNotConfigured(RuntimeError):
    pass


class WorksheetPreview(Document):
    pages_read: int
    warnings: list[str]


def scan_smartreader(url: str | bytes) -> dict:
    token_id = os.getenv("VNPT_SMARTREADER_TOKEN_ID", "").strip()
    token_key = os.getenv("VNPT_SMARTREADER_TOKEN_KEY", "").strip()
    token = os.getenv("VNPT_SMARTREADER_ACCESS_TOKEN", "").strip().removeprefix("Bearer ").strip()
    if not (token_id and token_key and token):
        raise SmartReaderNotConfigured("Chưa cấu hình VNPT SmartReader.")

    headers = {"Token-id": token_id, "Token-key": token_key, "Authorization": f"Bearer {token}"}

    def post(path: str, **kwargs) -> dict:
        response = requests.post(
            "https://api.idg.vnpt.vn" + path, headers=headers, timeout=(5, 120), allow_redirects=False, **kwargs
        )
        if response.status_code != 200:
            raise RuntimeError(f"SmartReader {path} trả về HTTP {response.status_code}.")
        body = response.json()
        if body["message"] != "IDG-00000000" or not isinstance(body["object"], dict):
            raise RuntimeError(f"SmartReader không xử lý được yêu cầu {path}.")
        return body["object"]

    try:
        if isinstance(url, bytes):
            data = url
        else:
            source = urlsplit(url)
            if source.scheme != "https" or source.netloc not in READER_SOURCES:
                raise ValueError("SmartReader cần đường dẫn HTTPS từ nguồn đề được hỗ trợ.")
            with requests.get(url, stream=True, timeout=(5, 30), allow_redirects=False) as response:
                if response.status_code != 200:
                    raise RuntimeError(f"Không tải được đề, HTTP {response.status_code}.")
                data = bytearray()
                for chunk in response.iter_content(65536):
                    if len(data) + len(chunk) > MAX_PDF_BYTES:
                        raise ValueError("Đề vượt quá giới hạn 32 MB của Parser.")
                    data.extend(chunk)
        if not data.startswith(b"%PDF-"):
            raise ValueError("Nhánh SmartReader cần đề định dạng PDF.")

        uploaded = post(
            "/file-service/v1/addFile",
            files={"file": ("exam.pdf", data, "application/pdf")},
            data={"title": "exam.pdf", "description": "Đề thi Toán"},
        )
        file_hash = uploaded["hash"]
        if not isinstance(file_hash, str) or not file_hash.strip():
            raise RuntimeError("SmartReader không trả mã tệp.")
        ocr = post("/rpa-service/aidigdoc/v1/ocr/scan-table", json={
            "file_hash": file_hash, "file_type": "pdf", "token": str(uuid4()), "details": True,
        })
        if not isinstance(ocr.get("paragraphs"), list):
            raise RuntimeError("SmartReader không trả nội dung đề.")
        return ocr
    except requests.RequestException:
        raise RuntimeError("Không kết nối được nguồn đề hoặc SmartReader.") from None
    except (KeyError, TypeError):
        raise RuntimeError("Phản hồi SmartReader không hợp lệ.") from None


def file_format(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    return None


def upload_page_count(data: bytes) -> tuple[int, bool]:
    """Count the pages of a PDF, and say whether every place they can be stored was read."""
    count = page_count(data)
    unread = len(re.findall(rb"/Type\s*/ObjStm\b", data))

    # PDF page objects may be stored alongside other objects in a compressed stream.
    # Bound the work across the whole upload, including malformed overlapping streams.
    remaining = MAX_PDF_BYTES
    for stream in re.finditer(rb"<<([^<>]{0,1024}/Type\s*/ObjStm\b[^<>]{0,1024})>>\s*stream(?:\r\n?|\n)", data):
        if b"/FlateDecode" not in stream[1] or remaining <= 0:
            continue
        # The compressed data ends itself. /Length can be a reference to another object.
        decoder = zlib.decompressobj()
        body = memoryview(data)[stream.end():stream.end() + remaining]
        try:
            objects = decoder.decompress(body, remaining)
        except zlib.error:
            continue
        remaining -= len(objects) + len(body) - len(decoder.unused_data)
        if decoder.eof:
            count += page_count(objects)
            unread -= 1
    return count, unread <= 0


def parse_question(
    crawled: CrawlerResponse | bytes, *, provider: Literal["datalab", "smartreader"] = "datalab",
    title: str = "Đề tải lên", grade: int | None = None,
) -> list[Path] | WorksheetPreview:
    if provider not in {"datalab", "smartreader"}:
        raise ValueError(f"Unknown OCR provider: {provider}")

    artifacts_dir = Path(__file__).resolve().parents[3] / "artifacts"
    saved: list[Path] = []

    if isinstance(crawled, bytes):
        upload = crawled
        docs = [CrawledDoc(url=f"upload://{uuid4()}", title=title)]
    else:
        upload = None
        docs = crawled.docs
        grade = crawled.request.grade

    for doc in docs:
        if provider == "smartreader":
            if Path(doc.title).name != doc.title or doc.title == "..":
                raise ValueError("Tên đề SmartReader không hợp lệ.")
            ocr = scan_smartreader(upload if upload is not None else doc.url)
            images = {}
        else:
            if upload is not None:
                with NamedTemporaryFile(suffix=f".{file_format(upload)}", delete_on_close=False) as temp:
                    temp.write(upload)
                    temp.close()
                    reader = DatalabClient(api_key=os.getenv("DATALAB_API_KEY"))
                    result = reader.convert(file_path=temp.name, options=question_options)
            else:
                result = client.convert(file_url=doc.url, options=question_options)
            ocr = result.json
            images = result.images or {}

        if upload is not None:
            notices = []
            if provider == "smartreader":
                ocr = smartreader_blocks(ocr, notices)
            elif isinstance(ocr, str):
                ocr = json.loads(ocr)
            pages = [page for page in ocr["children"] if page.get("block_type") == "Page"]
            expected, complete = upload_page_count(upload) if upload.startswith(b"%PDF-") else (1, True)
            if len(pages) < expected:
                notices.append(f"OCR chỉ đọc được {len(pages)}/{expected} trang. Hãy kiểm tra các trang còn thiếu.")
            elif not complete:
                notices.append("Không xác định được hết số trang trong PDF gốc. Hãy kiểm tra lại số trang.")
            for index, page in enumerate(pages, 1):
                if not any(
                    parse_html(block.get("html"))[0] for block in page.get("children") or []
                    if block.get("block_type") not in {"PageHeader", "PageFooter"}
                ):
                    notices.append(f"OCR không đọc được chữ ở trang {index}. Hãy đối chiếu đề gốc.")
            refined = refine(ocr, doc.url, doc.title, "images", grade, notices=notices)
            for question in refined.questions:
                for image in question.images:
                    encoded = images.get(image.id, "")
                    kind = file_format(base64.b64decode(encoded[:16]))
                    replacement = "[Xem hình trong bản gốc]"
                    if kind in {"jpeg", "png", "webp"}:
                        replacement = f"![{image.alt or ''}](data:image/{kind};base64,{encoded})"
                    marker = image_markers([image])
                    question.content = question.content.replace(marker, replacement)
                    # Splitting inline options can leave a standalone figure in the last answer.
                    for part in question.options + question.parts:
                        if marker in part.content:
                            part.content = part.content.replace(marker, "").strip()
                            append_content(question, replacement)
                question.images.clear()
            return WorksheetPreview(**dict(refined), pages_read=len(pages), warnings=list(dict.fromkeys(notices)))

        directory = artifacts_dir / ("smartreader" if provider == "smartreader" else "data")
        write_json(directory / doc.title / "raw.json", {"ocr": ocr})
        exams = refine_exams(ocr, doc.url, doc.title, "images", grade)
        if provider == "smartreader" and not any(exam.questions for exam in exams):
            raise ValueError("Không tìm thấy câu hỏi trong kết quả SmartReader.")

        for exam in exams:
            document_dir = directory / exam.title
            images_dir = document_dir / "images"
            images_dir.mkdir(parents=True, exist_ok=True)
            names = images if exam.title == doc.title else {image.id for question in exam.questions for image in question.images}
            for name in names:
                if name in images:
                    (images_dir / name).write_bytes(base64.b64decode(images[name]))
            refined_path = document_dir / "refined.json"
            write_json(refined_path, exam.model_dump())
            saved.append(refined_path)

    return saved


def parse_textbook(paths: list[str | Path]) -> list[Path]:
    """Convert textbook PDFs to raw Markdown files."""
    artifacts_dir = Path(__file__).resolve().parents[3] / "artifacts"
    textbooks_dir = artifacts_dir / "textbooks"
    textbooks_dir.mkdir(parents=True, exist_ok=True)

    saved: list[Path] = []

    for path in paths:
        path = Path(path)

        result = client.convert(str(path), options=textbook_options)

        output_path = textbooks_dir / f"{path.stem}.md"
        output_path.write_text(result.markdown, encoding="utf-8")

        saved.append(output_path)

    return saved
