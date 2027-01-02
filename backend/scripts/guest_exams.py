from __future__ import annotations

from pathlib import Path

import json

from api.router import PRACTICE_DURATION, exam_of
from knowledge.bank.main import items_of, load_items
from roles.learner.db import init_db
from roles.learner.service import GRADE, quest, quest_test


OUT_DIR = Path(__file__).resolve().parents[2] / "frontend" / "public" / "guest"
GUEST_SOURCES = {
    "generated://bang-bien-thien",
    "generated://moc-dau-vao-toan-12",
    "tu-soan://de-demo-chua-loi-01",
}


def write(name: str, test: dict | None) -> None:
    if not test or not test["question_ids"]:
        raise ValueError(f"{name}: không có câu hỏi.")

    items = items_of(set(test["question_ids"]))
    if len(items) != len(test["question_ids"]) or any(item["source_url"] not in GUEST_SOURCES for item in items):
        raise ValueError(f"{name}: thiếu câu, trùng câu hoặc có nguồn chưa duyệt.")
    exam = exam_of(test["id"], test["name"], test["grade"], PRACTICE_DURATION, items)
    if any(not question["answer"] for question in exam["questions"]):
        raise ValueError(f"{name}: có câu chưa có đáp án.")

    if "stations" in test:
        order = {question_id: position for position, question_id in enumerate(test["question_ids"])}
        exam["questions"].sort(key=lambda question: order[question["id"]])
        for question in exam["questions"]:
            question["station"] = test["stations"][question["id"]]

    (OUT_DIR / f"{name}.json").write_text(json.dumps(exam, ensure_ascii=False), encoding="utf-8")
    print(name, test["id"], len(exam["questions"]))


def main() -> None:
    init_db()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    eligible = {item["id"] for item in load_items() if item["source_url"] in GUEST_SOURCES}
    placement = quest_test(f"placement:{GRADE}", [], eligible=eligible)
    write(f"{GRADE}-placement", placement)

    runs = [{"mode": "placement", "exam_id": f"path:{GRADE}", "answers": []}]
    eligible.difference_update(placement["question_ids"])
    write(f"{GRADE}-checkpoint", quest_test(quest(runs)["placement"]["start"], runs, eligible=eligible))


if __name__ == "__main__":
    main()
