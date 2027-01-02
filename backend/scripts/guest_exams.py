"""Build the public guest papers only from slots approved for demo in the question audit."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from api.router import PRACTICE_DURATION, exam_of
from knowledge.bank.main import items_of

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "frontend/public/guest"
AUDIT = ROOT / "handoff/bao/cau_demo.csv"
PAPERS = {
    "12-placement": ("placement:12", "Bài xác định trình độ", 16),
    "12-checkpoint": ("toan-12-tap-1:0001", "Tính đơn điệu và cực trị của hàm số", 6),
}


def selections(path: Path) -> dict[str, list[str]]:
    """Never fill a missing guest slot with a question from the unrestricted bank."""
    slots: dict[str, dict[int, str]] = {key: {} for key in PAPERS}
    with path.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            if None in row or None in row.values():
                raise ValueError(f"Sai số cột ở câu {row['question_id']}.")
            for label in row["set"].split(" | "):
                match = re.fullmatch(r"(12-placement|12-checkpoint) ô ([1-9]\d*)", label)
                if not match:
                    continue
                name, position = match.groups()
                if row["verdict"] != "dung_duoc" or int(position) in slots[name]:
                    raise ValueError(f"{label} bị trùng hoặc câu chưa được phép dùng thử.")
                slots[name][int(position)] = row["question_id"]

    result = {}
    for name, (_, _, count) in PAPERS.items():
        entries = slots[name]
        if sorted(entries) != list(range(1, count + 1)) or len(set(entries.values())) != count:
            raise ValueError(f"{name} cần đủ {count} câu khác nhau, đúng thứ tự.")
        result[name] = [entries[i] for i in range(1, count + 1)]
    return result


def build_paper(name: str, ids: list[str]) -> dict:
    exam_id, title, size = PAPERS[name]
    items = items_of(set(ids))
    if len(items) != size or {item["id"] for item in items} != set(ids):
        raise ValueError(f"Kho câu hỏi không khớp danh sách {name}.")
    for item in items:
        source = item["source_url"]
        own = source.startswith("generated://") or source == "tu-soan://de-demo-chua-loi-01"
        if not own or source == "generated://cau-tu-soan-chua-loi":
            raise ValueError(f"Không đưa câu ngoài hoặc câu luyện lại {item['id']} vào đề khách.")
    exam = exam_of(exam_id, title, 12, PRACTICE_DURATION, items)
    exam["questions"].sort(key=lambda question: ids.index(question["id"]))
    if any(q["answer"] in ("", [], None) for q in exam["questions"]):
        raise ValueError(f"Đề {name} có câu chưa có đáp án.")
    return exam


def main() -> None:
    papers = {name: build_paper(name, ids) for name, ids in selections(AUDIT).items()}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, paper in papers.items():
        (OUT_DIR / f"{name}.json").write_text(
            json.dumps(paper, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
        )
        print(name, paper["exam_id"], len(paper["questions"]))


if __name__ == "__main__":
    main()
