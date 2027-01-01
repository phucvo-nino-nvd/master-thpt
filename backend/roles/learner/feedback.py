"""Turn a confirmed diagnosis into a hint and, when possible, one fresh exercise."""

from __future__ import annotations

import csv
import re

from pydantic import ValidationError

from common.utils import normalized
from history.main import attempted_question_ids
from knowledge.bank import main as bank_store
from knowledge.bank.dedup import make_fingerprint
from knowledge.bank.main import Item, items_of, question_issue
from knowledge.graph.query import requires
from roles.teacher.rubric import answer_of
from .schema import ErrorDiagnosis
from .service import ERROR_CONFIDENCE_THRESHOLD, knowledge_of, pending_of


# Prefer a format that lets the learner check this particular step. For reading
# and format mistakes, keep the original response format where possible.
GUIDANCE = {
    "wrong_concept": (
        "Có thể em đã dùng nhầm khái niệm",
        "Em thử nêu định nghĩa rồi chỉ ra dữ kiện nào trong đề khớp với định nghĩa đó.",
        "multiple_choice",
    ),
    "wrong_formula": (
        "Công thức em dùng có thể chưa phù hợp",
        "Em viết lại công thức bằng ký hiệu rồi kiểm tra từng đại lượng trước khi thay số.",
        "multiple_choice",
    ),
    "wrong_condition": (
        "Có thể em đã bỏ sót một điều kiện",
        "Em liệt kê các điều kiện của bài rồi đối chiếu từng kết quả với các điều kiện ấy.",
        "true_false",
    ),
    "wrong_setup": (
        "Cách lập biểu thức có thể chưa khớp với đề",
        "Em ghi rõ mỗi ký hiệu đại diện cho gì rồi viết lại từng dữ kiện bằng ký hiệu đó.",
        "short_answer",
    ),
    "algebra_error": (
        "Có thể em đã nhầm ở bước biến đổi",
        "Em viết mỗi phép biến đổi trên một dòng rồi kiểm tra lại dấu và hệ số giữa hai dòng.",
        "short_answer",
    ),
    "calculation_error": (
        "Có thể em đã nhầm khi tính",
        "Em tính lại từng phép tính trong ngoặc rồi kiểm tra thứ tự nhân, chia, cộng, trừ.",
        "short_answer",
    ),
    "misread_question": (
        "Có thể em đã đọc nhầm dữ kiện hoặc yêu cầu",
        "Em gạch dưới điều đề hỏi rồi so từng dữ kiện trong đề với phần em đã chép ra.",
        None,
    ),
    "reasoning_error": (
        "Một bước suy luận có thể còn thiếu căn cứ",
        "Ở mỗi bước suy ra kết luận, em thử nêu giả thiết hoặc định lý cho phép làm vậy.",
        "true_false",
    ),
    "final_value_error": (
        "Có thể em đã ghi nhầm kết quả cuối",
        "Em đối chiếu dòng tính cuối với đáp án đã nộp, nhất là dấu và đơn vị.",
        "short_answer",
    ),
    "format_error": (
        "Có thể em đã ghi đáp án chưa đúng dạng",
        "Em đọc lại yêu cầu về cách ghi đáp án rồi thử viết lại kết quả theo đúng mẫu.",
        None,
    ),
}

PRACTICE_REASON = {
    "multiple_choice": "So sánh các phương án trong một câu trắc nghiệm cùng chủ đề.",
    "true_false": "Kiểm tra căn cứ của từng nhận định trong một câu đúng/sai.",
    "short_answer": "Tự tính và điền kết quả, không có phương án cho sẵn.",
}

FIGURE_REFERENCE = re.compile(
    r"\b(?:như hình|hình vẽ|hình minh họa|hình \d+|"
    r"(?:hình|đồ thị|sơ đồ|biểu đồ|bảng(?: biến thiên| xét dấu)?) "
    r"(?:được (?:cho|vẽ) )?(?:như |ở |ở phía |phía )?(?:bên|dưới|trên|sau))\b",
    re.I,
)


def has_explanation(transcript: str) -> bool:
    # An answer or an admission of guessing alone is not a worked step.
    text = " ".join(normalized(transcript).split()).strip(" .!?…")
    if re.fullmatch(r"(?:dung|sai|d|s)(?:[ ,;./-]+(?:dung|sai|d|s)){1,3}", text):
        return False
    return bool(re.search(r"\w", text)) and not re.fullmatch(
        r"(?:em |minh )?(?:da )?(?:(?:khong|chua) (?:biet|hieu|nho|ro|chac)(?: cach)?(?: lam)?(?: (?:cau|bai|cho|y) nay)?|"
        r"(?:(?:chon|khoanh|doan|tra loi|nghi|tinh ra) )?(?:bua |dai )?(?:(?:dap an|phuong an|ket qua) )?"
        r"(?:la )?(?:[a-d]|dung|sai|[+-]?\d+(?:[.,]\d+)?(?:/[+-]?\d+)?)|"
        r"(?:chon|khoanh|doan)(?: bua| dai)?|lam sai|quen roi)"
        r"(?: thoi| nua)?(?: a)?",
        text,
    )


def _reviewed_pairs() -> set[tuple[str, str, str, str]]:
    """Optional teacher-reviewed source/skill/error/target links, never answer text."""
    path = bank_store.ITEM_BANK_PATH.with_name("practice_pairs.csv")
    try:
        with path.open(encoding="utf-8-sig", newline="") as source:
            return {
                (row["source_id"], row["knowledge_id"], row["error_type"], row["practice_id"])
                for row in csv.DictReader(source, strict=True)
                if row.get("review_status") == "teacher_verified" and None not in row
                and all(row.get(k) for k in ("source_id", "knowledge_id", "error_type", "practice_id"))
            }
    except (OSError, UnicodeError, csv.Error):
        # A missing or malformed optional review sheet must not suppress normal feedback.
        return set()


def _usable(item: Item) -> bool:
    # A practice link must work on its own, without a missing figure or source PDF.
    if item.type not in PRACTICE_REASON or not item.number.isdecimal() or item.images:
        return False
    fields = [part.content.strip() for part in [item, *item.options, *item.parts]]
    text = " ".join(" ".join(fields).split())
    if not all(fields) or re.search(r"!\[|<img\b|\[Xem (?:hình|biểu đồ)", text, re.I):
        return False
    # Some variation tables still say "như hình bên" after conversion to HTML or LaTeX.
    if re.search(r"<table\b.*?</table>|\\begin\{array\}.*?\\end\{array\}", text, re.I):
        text = re.sub(
            r"\bbảng(?: biến thiên| xét dấu)?(?: trên đoạn [^.!?]+?)? (?:như )?"
            r"(?:hình(?: vẽ)? )?(?:bên|dưới|trên|sau)\b",
            "", text, flags=re.I,
        )
    if FIGURE_REFERENCE.search(text):
        return False
    if item.type == "multiple_choice" and [option.label for option in item.options] != list("ABCD"):
        return False
    return bool(answer_of(item)) and not question_issue(item)


def feedback_for(
    *,
    diagnoses: dict[str, ErrorDiagnosis | None],
    items: dict[str, Item],
    transcripts: dict[str, str],
    user_id: str,
) -> dict[str, dict[str, str | None]]:
    if not transcripts:
        return {}
    nodes, edges = requires()
    tags = knowledge_of(list(transcripts))
    feedback = {}
    preferred = {}
    for qid, transcript in transcripts.items():
        diagnosis = diagnoses.get(qid)
        target = diagnosis.knowledge_id if diagnosis else None
        tagged = tags.get(qid, [])
        # Match the candidate boundary of diagnose_transcripts, per question.
        prerequisite_for = next(
            (nodes[src]["name"] for src, dst in edges if src in tagged and src in nodes and dst == target),
            None,
        ) if target and target not in tagged else None
        if (
            not diagnosis or not target or target not in nodes or (target not in tagged and not prerequisite_for)
            or diagnosis.confidence < ERROR_CONFIDENCE_THRESHOLD
            or diagnosis.error_type not in GUIDANCE or not has_explanation(transcript)
            or qid not in items
        ):
            feedback[qid] = {
                "status": "clarify",
                "title": "Chưa đủ thông tin để xác định chỗ vướng",
                "action": "Em đã dùng dữ kiện nào và làm bước gì để đi đến đáp án đó?",
                "concept": None,
                "prerequisite_for": None,
                "knowledge_id": None,
                "practice_question_id": None,
                "practice_reason": None,
            }
            continue
        title, action, kind = GUIDANCE[diagnosis.error_type]
        if diagnosis.error_type == "calculation_error" and diagnosis.arithmetic_checks:
            expression = diagnosis.arithmetic_checks[0].partition(" = ")[0]
            if len(diagnosis.arithmetic_checks) == 1 and re.fullmatch(r"-?\d+(?:\.\d+)?/-?\d+(?:\.\d+)?", expression):
                action = "Em thử nhân kết quả của mình với số chia. Em có thu lại số bị chia không?"
            else:
                action = "Em tính lại rồi so với phép tính đã kiểm tra bên dưới. Hai kết quả bắt đầu khác nhau ở bước nào?"
        preferred[qid] = kind or items[qid].type
        feedback[qid] = {
            "status": "guided",
            "title": title,
            "action": action,
            "concept": nodes[target]["name"],
            "prerequisite_for": prerequisite_for,
            "knowledge_id": target,
            "practice_question_id": None,
            "practice_reason": None,
        }

    if not preferred or not user_id:
        return feedback

    # solved_question_ids omits wrong and older attempts. Exclude those too.
    seen = attempted_question_ids(user_id=user_id)
    seen.update(items)
    targets = sorted({feedback[qid]["knowledge_id"] for qid in preferred})
    pending = pending_of(targets, seen)
    ids = {qid for group in pending.values() for qid in group}
    if not ids:
        return feedback

    bank = {row["id"]: row for row in items_of(ids)}
    candidate_tags = knowledge_of(sorted(ids))
    prerequisites = set(edges)
    reviewed = _reviewed_pairs()
    used = {make_fingerprint(item) for item in items.values()}
    for qid, kind in preferred.items():
        hint = feedback[qid]
        target = hint["knowledge_id"]
        diagnosis = diagnoses[qid]
        assert diagnosis is not None and target is not None

        def approved(candidate: str) -> bool:
            return (qid, target, diagnosis.error_type, candidate) in reviewed

        def priority(candidate: str) -> tuple[bool, bool, bool, str]:
            question_type = bank.get(candidate, {}).get("type")
            return not approved(candidate), question_type != kind, question_type != items[qid].type, candidate

        for candidate in sorted(pending.get(target, []), key=priority):
            if candidate not in bank or candidate in seen:
                continue
            # A question also tagged with a dependent would skip ahead again.
            if any((other, target) in prerequisites for other in candidate_tags.get(candidate, [])):
                continue
            try:
                item = Item.model_validate(bank[candidate])
            except ValidationError:
                continue
            fingerprint = make_fingerprint(item)
            if fingerprint in used or not _usable(item):
                continue
            hint["practice_question_id"] = candidate
            hint["practice_reason"] = (
                "Giáo viên đã đối chiếu câu này với bước cần luyện. " if approved(candidate) else ""
            ) + PRACTICE_REASON[item.type]
            seen.add(candidate)
            used.add(fingerprint)
            break
    return feedback
