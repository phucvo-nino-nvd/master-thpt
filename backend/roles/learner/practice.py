"""Prefer an observable step in a fresh exercise, within the diagnosed topic."""

import re

from common.utils import normalized
from knowledge.bank.main import Item


def focus_reason(target: str, error: str, explanation: str, item: Item) -> str | None:
    """Find a shared operation, not just shared words or an answer option.

    The returned text is fixed. Neither the candidate's solution nor the
    learner's explanation is sent back as part of a practice recommendation.
    """
    if error in {"misread_question", "format_error", "final_value_error"}:
        return None
    prompt = " ".join(normalized(" ".join([item.content, *(p.content for p in item.parts)])).split())

    if target == "KHOANG_CACH_TU_DIEM_DEN_MAT_PHANG":
        if not re.search(r"\b(?:phap tuyen|mau so|tu so|tri tuyet doi|chia)\b", explanation):
            return None
        # Equidistant planes, for instance, can have cancelling denominators.
        # Look for a worked point-to-plane distance with a normal's length.
        solution = re.sub(r"\s+", "", item.solution or "")
        if re.search(r"d\([^=]{1,70}\)=\\[dt]?frac\{(?:\\left)?\|[^=]{1,140}?\|\}\{\\sqrt\{", solution.replace(r"\right|", "|")):
            if error == "calculation_error":
                return "Lời giải có bước chia cho độ dài vectơ pháp tuyến. Em tính từng phần rồi mới làm tròn."
            return "Lời giải dùng khoảng cách từ điểm đến mặt phẳng. Em thử đặt đúng tử và mẫu trước khi thay số."
        return None

    if target in {"DAO_HAM", "DAO_HAM_TAI_MOT_DIEM", "NGUYEN_HAM", "HO_NGUYEN_HAM"}:
        trig = r"\b(?:sin|cos|tan|cot)\b"
        if re.search(trig, explanation) and re.search(trig, prompt):
            return "Câu này có hàm lượng giác. Em kiểm tra lại hàm và dấu sau khi áp dụng quy tắc."
        power = r"(?<![a-z_])x\s*(?:\^\s*\{?\d|[²³⁴⁵⁶⁷⁸⁹])"
        if re.search(power + r"|\b(?:so mu|luy thua|da thuc|x mu|x binh|x lap phuong)\b", explanation):
            if re.search(power, prompt):
                return "Em có thể đối chiếu hệ số và số mũ của lũy thừa ở một biểu thức khác."

    if target in {"DIEM_CUC_TRI", "GIA_TRI_CUC_TRI", "BANG_BIEN_THIEN", "HAM_SO_DONG_BIEN", "HAM_SO_NGHICH_BIEN"}:
        if "bang bien thien" in explanation and "bang bien thien" in prompt:
            return "Đề có bảng biến thiên. Em đọc dấu và chiều biến thiên trên từng khoảng."
        if re.search(r"\b(?:doi dau|xet dau|dao ham bang (?:0|khong))\b", explanation):
            if re.search(r"(?:dao ham|f['’])", prompt) and "cuc tri" in prompt:
                return "Em thử xét dấu đạo hàm ở hai phía của mỗi nghiệm trước khi kết luận có cực trị."

    if target in {"GIA_TRI_LON_NHAT", "GIA_TRI_NHO_NHAT", "PHUONG_PHAP_TIM_GIA_TRI_LON_NHAT_NHO_NHAT"}:
        if re.search(r"\b(?:dau mut|hai dau|dau doan|cuoi doan|bien cua doan)\b", explanation) and "tren doan" in prompt:
            return "Câu này xét một đoạn. Em đối chiếu kết quả ở hai đầu mút với các điểm bên trong."

    if target == "TIEM_CAN":
        for direction, name in (("dung", "đứng"), ("ngang", "ngang"), ("xien", "xiên")):
            cue = "tiem can " + direction
            if cue in explanation and cue in prompt:
                return f"Đề có nhắc đến tiệm cận {name}. Em đối chiếu với giới hạn tương ứng."
    return None
