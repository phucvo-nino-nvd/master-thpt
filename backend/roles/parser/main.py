from __future__ import annotations

from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4
from datalab_sdk import DatalabClient, ConvertOptions
from dotenv import load_dotenv

import base64
import json
import os
import requests

from ..crawler.schema import CrawlerResponse
from .refine import refine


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


def scan_smartreader(url: str) -> dict:
    token_id = os.getenv("VNPT_SMARTREADER_TOKEN_ID", "").strip()
    token_key = os.getenv("VNPT_SMARTREADER_TOKEN_KEY", "").strip()
    token = os.getenv("VNPT_SMARTREADER_ACCESS_TOKEN", "").strip().removeprefix("Bearer ").strip()
    if not (token_id and token_key and token):
        raise RuntimeError("Chưa cấu hình VNPT SmartReader.")

    source = urlsplit(url)
    if source.scheme != "https" or source.netloc not in READER_SOURCES:
        raise ValueError("SmartReader cần đường dẫn HTTPS từ nguồn đề được hỗ trợ.")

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

        uploaded = post("/file-service/v1/addFile", files={"file": ("exam.pdf", data, "application/pdf")})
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


def parse_question(
    crawled: CrawlerResponse, *, provider: Literal["datalab", "smartreader"] = "datalab"
) -> list[Path]:
    if provider not in {"datalab", "smartreader"}:
        raise ValueError(f"Unknown OCR provider: {provider}")

    artifacts_dir = Path(__file__).resolve().parents[3] / "artifacts"
    saved: list[Path] = []

    for doc in crawled.docs:
        if provider == "smartreader":
            if Path(doc.title).name != doc.title or doc.title == "..":
                raise ValueError("Tên đề SmartReader không hợp lệ.")
            ocr = scan_smartreader(doc.url)
            images = {}
        else:
            result = client.convert(file_url=doc.url, options=question_options)
            ocr = result.json
            images = result.images or {}

        document_dir = artifacts_dir / ("smartreader" if provider == "smartreader" else "data") / doc.title
        images_dir = document_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)

        raw_path = document_dir / "raw.json"

        with open(raw_path, "w", encoding="utf-8") as f:
            json.dump(
                {"ocr": ocr},
                f,
                ensure_ascii=False,
                indent=2,
            )

        for image_name, image in images.items():
            with open(images_dir / image_name, "wb") as f:
                f.write(base64.b64decode(image))

        refined = refine(
            ocr=ocr,
            source_url=doc.url,
            title=doc.title,
            image_path_prefix="images",
            grade=crawled.request.grade,
        )
        if provider == "smartreader" and not refined.questions:
            raise ValueError("Không tìm thấy câu hỏi trong kết quả SmartReader.")

        refined_path = document_dir / "refined.json"

        with open(refined_path, "w", encoding="utf-8") as f:
            json.dump(
                refined.model_dump(),
                f,
                ensure_ascii=False,
                indent=2,
            )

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
