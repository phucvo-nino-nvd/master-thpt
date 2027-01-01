from uuid import NAMESPACE_URL, uuid5
from pydantic import BaseModel, Field
from pathlib import Path

import json
import os
import re
import tempfile
import warnings

from common.schema import (
    Document,
    Evaluation,
    ImageRef,
    Option,
    Question,
    QuestionPart,
    QuestionType,
    SourceBlock,
)


ITEM_BANK_PATH = Path(__file__).resolve().parents[3] / "artifacts" / "item_bank.jsonl"
SECTIONS = {"multiple_choice": "I", "true_false": "II", "short_answer": "III"}
GENERATED_PREFIX = "generated://"
VERDICT_RE = re.compile(
    r"^(?:sai|chưa đúng|đúng)\s*[.,!:]\s*"
    r"|\b(?:em|bạn)\s+(?:đã\s+)?(?:chọn\s+|trả lời\s+|làm\s+)?(?:sai|chưa đúng|đúng|chưa đưa ra câu trả lời|chưa trả lời)\b[^.,;!]*[.,;!]\s*",
    re.IGNORECASE,
)
SENTENCE_START_RE = re.compile(r"(^|[.!?]\s+)(\w)")
ADDRESS_RE = re.compile(r"\b(?:em|bạn)\b", re.IGNORECASE)


class Item(BaseModel):
    id: str
    fingerprint: str = ""

    # Provenance
    source_url: str
    source_title: str
    section: str | None = None
    number: str

    grade: int | None = None

    # Question data
    type: QuestionType = "unknown"
    content: str

    options: list[Option] = Field(default_factory=list)
    parts: list[QuestionPart] = Field(default_factory=list)
    images: list[ImageRef] = Field(default_factory=list)

    solution: str | None = None

    source_blocks: list[SourceBlock] = Field(default_factory=list)


def bank_rows() -> list[dict]:
    if not ITEM_BANK_PATH.exists():
        return []

    with open(ITEM_BANK_PATH, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def title_only(source: str, title: str, content: str) -> bool:
    if not source.startswith(GENERATED_PREFIX):
        return False
    stem = content.strip().casefold().removeprefix("câu tự sinh:").strip()
    topic = title.strip().casefold().removeprefix("câu tự sinh:").strip()
    return not stem or stem == topic


def load_items() -> list[dict]:
    return [
        row for row in bank_rows()
        if not title_only(row["source_url"], row["source_title"], row["content"])
    ]


def source_urls() -> list[str]:
    return sorted({item["source_url"] for item in load_items()})


def items_of(question_ids: set[str]) -> list[dict]:
    return [item for item in load_items() if item["id"] in question_ids]


def make_item_id(source_url: str, section: str | None, number: str) -> str:
    key = "|".join([
        source_url.strip(),
        section or "",
        number.strip(),
    ])

    return str(uuid5(NAMESPACE_URL, key))


def numbered(questions: list[Question], source_url: str) -> list[Question]:
    counters: dict[str | None, int] = {}

    for item in bank_rows():
        if item["source_url"] == source_url:
            section = item["section"]
            counters[section] = max(counters.get(section, 0), int(item["number"]))

    ordered = []

    for question in questions:
        section = SECTIONS.get(question.type)
        counters[section] = counters.get(section, 0) + 1

        ordered.append(
            question.model_copy(
                update={"section": section, "number": str(counters[section])}
            )
        )

    return ordered


def answer_table(text: str) -> bool:
    if "<t" not in text.lower() and "|" not in text:
        return False

    tables = r"<table\b[^>]*>[\s\S]*?</table>|(?:^[^|<\n]*\|.*\|.*(?:\n|$))+"
    for table in re.finditer(tables, text, re.I | re.M):
        if table[0].startswith("<"):
            cells = re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", table[0], re.I | re.S)
        else:
            cells = re.split(r"[|\n]", table[0])
        values = [re.sub(r"<[^>]+>", "", cell).strip(" \n\r\t*$.") for cell in cells]
        letters = sum(value in ("A", "B", "C", "D") for value in values)
        # Cells such as "1.A 2.C". Classes 12A and 12-B repeat one number without a separator.
        pairs = set(re.findall(r"(?<!\d)(\d{1,3})\s*[.:)]\s*[A-D]\b", " ".join(values)))
        heading = text[:table.start()].rstrip().rpartition("\n")[2].strip(" *#")
        marked = any(re.match(r"m[ãā]\s*(?:đề\b|:?\s*\d+)|đáp án\b", value, re.I) for value in [heading, *values])
        if len(pairs) >= 4 or marked and (letters or pairs):
            return True
        if not letters:
            continue
        if any(re.fullmatch(r"câu\s*\d*", value, re.I) for value in values):
            return True

        # Some answer grids have just two rows: question numbers, then letters.
        labels = [value for value in values if value.strip(":-") and value not in ("A", "B", "C", "D")]
        if letters >= len(labels) >= 3 and all(re.fullmatch(r"\d{1,3}", label) for label in labels):
            start = int(labels[0])
            if all(int(label) == start + i for i, label in enumerate(labels)):
                return True
    return False


def unbalanced_math(text: str) -> bool:
    pairs = {"$": "$", "$$": "$$", r"\(": r"\)", r"\[": r"\]"}
    closing = []
    position = 0
    # Read escapes together so \$ stays literal and \\[2pt] stays a row break.
    while match := re.compile(r"\\.|\$\$?").search(text, position):
        token, position = match[0], match.end()
        if token == "$$" and closing and closing[-1] == "$":
            token, position = "$", position - 1  # Adjacent formulas, e.g. $x$$y$ or $x$$$y$$.
        if closing and token == closing[-1]:
            closing.pop()
        elif token in pairs:
            closing.append(pairs[token])
        elif token in pairs.values():
            return True
    return bool(closing)


def question_issue(question: Question) -> str | None:
    if question.type == "true_false":
        labels = [part.label for part in question.parts]
        if labels != list("abcd"):
            missing = ", ".join(label for label in "abcd" if label not in labels)
            detail = f" Thiếu nhãn {missing}." if missing else ""
            return f"có nhãn {', '.join(labels) or 'trống'}.{detail} Cần đủ bốn ý theo thứ tự a, b, c, d."

    for field in [question, *question.options, *question.parts]:
        location = f" ở ý {field.label}" if isinstance(field, QuestionPart) else ""
        for text in (field.content, getattr(field, "solution", None) or ""):
            if answer_table(text):
                return "có bảng giống bảng đáp án. Hãy kiểm tra lại với đề gốc."
            if unbalanced_math(text):
                return f"có dấu phân cách công thức không thành cặp{location}. Hãy kiểm tra lại công thức."

    if question.type == "true_false":
        from roles.teacher.rubric import VERDICT_RE as part_verdict

        keyed = any(part.solution for part in question.parts)
        solution = re.sub(r"[*_]", "", question.solution or "")
        for part in question.parts:
            if not part.content.strip():
                return f"thiếu nội dung ý {part.label}."
            if not keyed:
                continue
            verdict = part_verdict.match(part.solution or "")
            if not verdict:
                return f"thiếu đáp án ý {part.label}."
            # The key table and the explanation can both start with the same verdict.
            rest = part.solution[verdict.end():].lstrip(" .:*\n")
            while repeated := part_verdict.match(rest):
                if repeated[1].upper() != verdict[1].upper():
                    return f"có nhiều đáp án cho ý {part.label}."
                rest = rest[repeated.end():].lstrip(" .:*\n")
            for label in re.findall(r"^\s*([a-d])\)\s*\**(?:đúng|sai)\b", rest, re.I | re.M):
                if label.lower() != part.label:
                    return f"có lời giải ý {part.label} chứa đáp án ý {label.lower()}."
            conclusions = re.findall(rf"\b{part.label}\)\s*(đúng|sai)\b", solution, re.I)
            if any(word.upper() != verdict[1].upper() for word in conclusions):
                return f"có đáp án ý {part.label} khác với lời giải."

    return None


def document_to_items(document: Document, *, notices: list[str] | None = None) -> list[Item]:
    items: list[Item] = []

    for line, question in enumerate(document.questions, 1):
        if question.type not in SECTIONS:
            continue

        issue = question_issue(question)
        if title_only(document.source_url, document.title, question.content):
            issue = "chưa có đề bài, chỉ có tên chủ đề."
        if issue:
            message = f"Dòng {line}: Câu {question.number} {issue}"
            if notices is None:
                warnings.warn(message)
                continue
            notices.append(message)

        item = Item(
            id=make_item_id(
                source_url=document.source_url,
                section=question.section,
                number=question.number,
            ),

            source_url=document.source_url,
            source_title=document.title,

            section=question.section,
            number=question.number,

            grade=document.grade,

            type=question.type,
            content=question.content,

            options=question.options,
            parts=question.parts,
            images=question.images,

            solution=question.solution,

            source_blocks=question.source_blocks,
        )

        items.append(item)

    return items


def lock_bank(lock) -> None:
    if os.name == "nt":
        import msvcrt
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
    else:
        import fcntl
        fcntl.flock(lock, fcntl.LOCK_EX)


def build_item_bank(document: Document) -> list[Item]:
    from .dedup import dedup_items, make_fingerprint

    items = document_to_items(document)
    unique_items = dedup_items(items)

    path = ITEM_BANK_PATH
    path.parent.mkdir(parents=True, exist_ok=True)

    existing_fingerprints: set[str] = set()
    existing_ids: set[str] = set()
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue

                old_item = Item.model_validate_json(line)
                existing_fingerprints.add(old_item.fingerprint or make_fingerprint(old_item))
                existing_ids.add(old_item.id)

    new_items: list[Item] = []
    for item in unique_items:
        item.fingerprint = make_fingerprint(item)

        if item.fingerprint in existing_fingerprints or item.id in existing_ids:
            continue

        existing_fingerprints.add(item.fingerprint)
        existing_ids.add(item.id)
        new_items.append(item)

    with open(path.with_suffix(".lock"), "a") as lock:
        lock_bank(lock)
        with open(path, "a", encoding="utf-8") as f:
            for item in new_items:
                f.write(
                    json.dumps(
                        item.model_dump(),
                        ensure_ascii=False,
                    )
                    + "\n"
                )

    return new_items


def neutral_solution(feedback: str) -> str | None:
    solution = SENTENCE_START_RE.sub(lambda match: match.group(1) + match.group(2).upper(), VERDICT_RE.sub("", feedback).strip())

    return None if not solution or ADDRESS_RE.search(solution) else solution


def save_solution(item: Item, student_answer: str | list[bool | None], evaluation: Evaluation) -> None:
    solution = neutral_solution(evaluation.feedback)

    if evaluation.correct or not solution or (isinstance(student_answer, str) and not student_answer.strip()) or not ITEM_BANK_PATH.exists():
        return

    with open(ITEM_BANK_PATH.with_suffix(".lock"), "a") as lock:
        lock_bank(lock)
        rows = bank_rows()
        row = next((row for row in rows if row["id"] == item.id), None)
        if row is None or row.get("solution"):
            return

        if item.type == "true_false":
            if not isinstance(student_answer, list) or None in student_answer or not (len(student_answer) == len(row["parts"]) == len(evaluation.part_correct)):
                return
            for part, given, correct in zip(row["parts"], student_answer, evaluation.part_correct):
                if not part.get("solution"):
                    part["solution"] = "ĐÚNG." if given == correct else "SAI."
        row["solution"] = solution

        with tempfile.TemporaryDirectory(dir=ITEM_BANK_PATH.parent) as directory:
            temporary = Path(directory) / ITEM_BANK_PATH.name
            temporary.write_text(
                "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                encoding="utf-8",
            )
            temporary.replace(ITEM_BANK_PATH)
