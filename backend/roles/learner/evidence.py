"""Conservative checks on the learner's own words, before suggesting an error."""

from __future__ import annotations

import re
from fractions import Fraction

from common.utils import normalized


_NUMBER = r"-?[0-9]{1,32}(?:[.,][0-9]{1,20})?"
_CALCULATION = re.compile(
    rf"(?<![\w.,+*/^√%)-])(?P<expression>{_NUMBER}(?:[+*/-]{_NUMBER})+)"
    rf"\s*(?:=|≈|la|ra|bang|duoc)\s*(?P<result>{_NUMBER})"
    r"(?![\w+*/^√%(-]|[.,][0-9])"
)
_CORRECTION = re.compile(
    r"\b(?:sua|dinh chinh|tinh lai|lam lai|doi lai|noi nham|dung ra|phai la|chot|cuoi cung|a khong|y em la|"
    r"(?:luc dau|ban dau|dau tien) .{1,120}? (?:sau do|sau khi|bay gio))\b"
)
_REVISED_VALUE = re.compile(
    rf"\b(?:sua(?: lai)?|dinh chinh|tinh lai|dung ra|phai la|y em la) (?:ket qua )?"
    rf"(?:(?:thanh|la|ra|bang|duoc) )?({_NUMBER})(?![\w+*/^√%(-]|[.,][0-9])"
)
_SIGN = re.compile(
    r"\b(?:doi dau|nham dau|sai dau|mat dau|bo dau|quen dau|dau (?:am|duong|tru|cong)|"
    r"giu (?:nguyen )?dau|doi chieu|xet dau)\b"
)
_DERIVATIVE = re.compile(r"\bdao ham\b|\b[a-z]['′]")
_ZERO = re.compile(r"\b(?:bang|la|khac) (?:khong|0)\b")
_GUESS = re.compile(
    r"\b(?:doan|chon dai|khoanh dai|bua|ngau nhien|cam tinh|an may|may rui|may man|truc giac|"
    r"thay (?:.{1,22} )?(?:quen|giong|dung|hop ly)|nhin (?:thay )?[^,;.!?]{1,32} trong (?:dap an|phuong an)|"
    r"theo cam giac|khong co ly do)\b"
)
_TRY_AGAIN = "Nếu thử làm lại, em sẽ bắt đầu từ dữ kiện nào trong đề?"
_SIGN_QUESTION = "Em viết lại biểu thức ngay trước và sau chỗ em nói về dấu được không?"
_DERIVATIVE_QUESTION = "Em đã xét dấu của đạo hàm ở những khoảng nào?"
_UNSURE = re.compile(
    r"\b(?:(?:khong|chua) (?:biet|hieu|nho|ro|chac|lam duoc|co (?:cach|can cu|loi giai)|nghi ra)|"
    r"quen roi|khong lam|het gio|het thoi gian|bi bi|chiu)\b"
)
_ANSWER = re.compile(
    r"(?:(?:em|minh|toi|thi|da|chi|la|bang|chon|khoanh|ghi|dien|nop|tra loi|nghi|tinh|doan|"
    r"duoc|ra|nhan|dap an|phuong an|ket qua|cau|y|so|cuoi cung|cua|bai|nay|may tinh|bam|casio|chac) )*"
    r"(?:[a-d]|(?:dung|sai|d|s)(?:[ ,;./-]+(?:dung|sai|d|s)){0,3}|"
    r"(?:[a-z] ?= ?)?[+-]?\d+(?:[.,]\d+)?(?: ?/ ?[+-]?\d+)?"
    r"(?: ?(?:%|cm|mm|m|km|kg|dong|do)[²³]?)?)"
    r"(?: la dap an(?: cua (?:em|minh|toi))?)?(?: thoi| nua| roi| a| nhe)*"
)
_STEP = re.compile(
    r"(?:\d|\b[a-z])\s*[+*×÷·-]\s*-?(?:\d|[a-z]\b)|\w\s*(?:[=<>≤≥^]|[²³])|"
    r"\b(?:(?<!nhin )(?:thay|the) (?:[a-z] (?:bang|vao)|gia tri|vao|bien|diem|du kien|\d+)|"
    r"(?:lay|giu|dem|chon) (?:moi|tat ca|ca hai|cac) (?:nghiem|diem|gia tri)|"
    r"(?:nhan|cong|tru) (?:am )?-?\d+(?:[.,]\d+)? (?:voi|vao|cho|tu|roi)|"
    r"chia|nhan voi|cong voi|tru di|binh phuong|chuyen ve|chuyen hang tu|rut gon|quy dong|"
    r"loai|so sanh|doi dau tu|doi chieu khi|dong bien|nghich bien|lon hon|nho hon|bang nhau|"
    r"tu (?:am|duong) (?:sang|thanh)|ca hai ve)\b|"
    r"\b(?:dao ham|ham so|do thi|he so|nghiem)\b.{0,40}\b(?:am|duong|tang|giam|di len|di xuong)\b|"
    r"\b(?:doi dau|xet dau) (?:khi |o )?(?:di )?(?:qua|hai phia|ben trai|ben phai|tren khoang)\b|"
    r"\bcong thuc [^,;.!?]{1,60}? (?:vi|nen|do) \w|"
    r"\b(?:lay|dung|ap dung|tinh|dat) [^,;.!?]{1,90}? (?:cho|tai|voi|de|la|bang|ra) \w"
)
_WITHDRAWN = re.compile(
    r"\b(?:(?:la|nham|cua) (?:bai|cau) (?:khac|ben canh|truoc)|"
    r"(?:chua tung|khong he|chua he|chang he) (?:chia|nhan|cong|tru|tinh|lay|dat|giai|thay|dung|lam))\b"
)
_COPIED = re.compile(r"\b(?:chep|ghi) (?:lai )?(?:de(?: bai)?|du kien|cau hoi)\b")
_NEXT_CLAUSE = re.compile(r"(?:[;!?]|[,.](?!\d)|\b(?:sau do|roi|tiep theo|nhung|ma em)\b)\s*")


def _text(transcript: str) -> str:
    return " ".join(normalized(transcript).split()).replace("−", "-").strip(" .!?…,:;")


def _arithmetic(text: str) -> str:
    # Match the notation emitted by the existing Verifier. Do not evaluate
    # expressions from the transcript, or reinterpret operators it does not support.
    text = text.translate(str.maketrans("×·⋅÷−", "***/-"))
    for word, sign in (("cong", "+"), ("tru", "-"), ("nhan(?: voi)?", "*"), ("chia(?: cho)?", "/")):
        text = re.sub(rf"\b{word}\b", sign, text)
    return re.sub(r" *([+*/^√%⁰¹²³⁴⁵⁶⁷⁸⁹-]) *", r"\1", text)


def _reported(value: str) -> tuple[Fraction, Fraction]:
    value = value.replace(",", ".")
    places = len(value.partition(".")[2])
    return Fraction(value), Fraction(1, 2 * 10 ** places) if places else Fraction(0)


def _conflict(text: str) -> bool:
    math = _arithmetic(text)
    claims = {}
    for claim in _CALCULATION.finditer(math):
        key = claim["expression"].replace(",", ".")
        value, tolerance = _reported(claim["result"])
        if key in claims:
            previous, precision, end = claims[key]
            if abs(previous - value) > max(precision, tolerance) and not _CORRECTION.search(math, end, claim.start()):
                return True
        claims[key] = value, tolerance, claim.end()
    if _CORRECTION.search(text):
        return False
    choices = set(re.findall(r"\b(?:chon|khoanh|dap an)(?: la)? ([a-d])\b", text))
    results = set(re.findall(r"\bket qua (?:la |bang )?(-?\d+(?:[.,]\d+)?)\b", text))
    if (len(choices) > 1 or len(results) > 1) and not re.search(r"\b(?:tung y|y [a-d]|cau \d+)\b", text):
        return True
    if re.search(r"\bdoi dau (?:nhung|vua|ma|roi|va) (?:lai )?(?:em )?khong doi dau\b", text):
        return True
    return bool(re.search(
        r"\b(?:vua|luc thi|luc) (?:la )?(am|duong) (?:vua|luc thi|luc) (?:la )?(?!\1\b)(?:am|duong)\b",
        text,
    ))


def missing_step(transcript: str) -> str | None:
    """Return one follow-up if the text cannot support a diagnosis on its own."""
    text = _text(transcript)
    # A quoted expression is not a solution. Do keep any subsequent actual
    # work, including a new step the learner reports after a retraction.
    withdrawn = list(_WITHDRAWN.finditer(text))
    copied = _COPIED.search(text)
    if withdrawn or copied:
        marker = withdrawn[-1] if withdrawn else copied
        rest = _NEXT_CLAUSE.split(text[marker.end():], maxsplit=1)
        later = rest[1] if len(rest) == 2 else ""
        if _STEP.search(later) or _CALCULATION.search(_arithmetic(later)):
            text = later
        elif withdrawn:
            return "Khi nộp câu này, em thực sự đã làm bước nào?"
        elif not _STEP.search(text[:marker.start()]):
            return "Sau khi chép đề, em đã thử biến đổi dữ kiện nào trước tiên?"
    if _conflict(text):
        return "Khi nộp bài, em đã dùng kết quả nào trong hai kết quả vừa nêu?"
    if _ANSWER.fullmatch(re.sub(r" *: *", " ", text)):
        return _TRY_AGAIN if _GUESS.search(text) else "Ngay trước khi chốt đáp án, em đã làm bước nào?"
    if _STEP.search(text) or _CALCULATION.search(_arithmetic(text)):
        return None
    # Testing where a derivative vanishes is a mathematical step, even if
    # the student explicitly says they skipped the subsequent sign test.
    if _DERIVATIVE.search(text) and _ZERO.search(text):
        if not _UNSURE.search(text) or re.search(r"\b(?:dem|cho|dat|lay|giai|vi|nen)\b", text):
            return None
    # Without accents, “đoạn” (interval) and “đoán” (guess) collapse to the same word.
    if _GUESS.search(_text(re.sub(r"\bđoạn\b", "interval", transcript, flags=re.I))):
        return _TRY_AGAIN
    if _SIGN.search(text):
        return _DERIVATIVE_QUESTION if _DERIVATIVE.search(text) else _SIGN_QUESTION
    if "cong thuc" in text:
        return "Em viết lại công thức em đã dùng trước khi thay số được không?"
    if _UNSURE.search(text) or not re.search(r"\w", text):
        return "Em có thể chỉ ra một dữ kiện trong đề mà em hiểu được không?"
    bare_statement = re.search(
        r"\b(?:dap an|phuong an|chon|khoanh|bam may|may tinh|lam sai|tinh sai|thay so|dieu kien xac dinh)\b",
        text,
    ) and not re.search(r"\b(?:vi|nen|do|neu|dua vao|tu)\b", text)
    if len(text.split()) <= 2 or bare_statement or re.fullmatch(
        r"(?:(?:em|minh|toi) )?(?:da )?(?:tinh|lam|ghi|doc|nham|quen|dung|ap dung)"
        r"(?: sai| nham| roi| a| thoi| dao ham| tich phan| dinh ly| dieu kien)*", text
    ):
        return "Em có thể viết lại bước đầu tiên em đã thử không?"
    return None


def verified_result_agrees(transcript: str, checks: list[str]) -> bool:
    """A single correct calculation cannot support an arithmetic-error label."""
    if len(checks) != 1:
        return False
    parts = checks[0].split(" = ")
    if len(parts) < 2 or not re.fullmatch(r"-?\d{1,64}(?:[./]\d{1,64})?", parts[1]):
        return False
    math = _arithmetic(_text(transcript))
    claims = list(_CALCULATION.finditer(math))
    if not claims or any(c["expression"].replace(",", ".") != parts[0] for c in claims):
        return False
    claim = claims[-1]
    tail = math[claim.end():]
    if _STEP.search(tail):
        return False
    # A student may correct just the result without repeating the expression.
    revised = _REVISED_VALUE.search(tail)
    value, tolerance = _reported(revised[1] if revised else claim["result"])
    try:
        return abs(Fraction(parts[1]) - value) <= tolerance
    except (ValueError, ZeroDivisionError):
        return False


def follow_up(transcript: str, question_type: str) -> str:
    """The learner gave a step but the model or topic match was inconclusive."""
    text = _text(transcript)
    if _CORRECTION.search(text):
        return "Khi nộp bài, em đã dùng kết quả trước hay sau khi sửa?"
    if _SIGN.search(text):
        return _DERIVATIVE_QUESTION if _DERIVATIVE.search(text) else _SIGN_QUESTION
    if "dieu kien" in text:
        return "Em đã dùng điều kiện nào để giữ hoặc loại nghiệm?"
    if "cong thuc" in text:
        return "Em đã thay dữ kiện nào của đề vào công thức đó?"
    if _CALCULATION.search(_arithmetic(text)):
        return "Em đã dùng kết quả của phép tính này ở bước nào tiếp theo?"
    if "chia" in text or "/" in text:
        return "Em dựa vào đâu để chọn số chia trong bước này?"
    if question_type == "true_false":
        return "Em muốn kiểm tra lại nhận định nào trong các ý của câu này?"
    if question_type == "multiple_choice":
        return "Dữ kiện nào trong đề khiến em chọn phương án đó?"
    return "Em có thể viết lại dòng tính ngay trước kết quả đã nộp không?"


def sign_action(transcript: str) -> str | None:
    text = _text(transcript)
    if not _SIGN.search(text) or _CORRECTION.search(text):
        return None
    if "chuyen ve" in text:
        return "Em viết lại hai vế trước và sau khi chuyển hạng tử. Dấu của hạng tử ấy thay đổi thế nào?"
    if _DERIVATIVE.search(text):
        return "Em so sánh dấu của đạo hàm ở hai phía của điểm đang xét. Dấu có đổi khi đi qua điểm đó không?"
    if "doi chieu" in text and ("chia" in text or "nhan" in text):
        return "Em kiểm tra dấu của số dùng để nhân hoặc chia cả hai vế. Chiều bất đẳng thức thay đổi thế nào?"
    return "Em so sánh biểu thức trước và sau bước biến đổi. Quy tắc nào quyết định dấu ở bước đó?"
