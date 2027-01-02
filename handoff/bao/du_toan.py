"""Rebuild the Vietnamese monthly budget with Python 3.10+ or verify it with --check."""

import argparse
import csv
import json
from fractions import Fraction
from io import StringIO
from math import ceil
from pathlib import Path

# Public list prices checked 2027-01-02. No temporary credits or negotiated rates.
DATE = "02/01/2027"
LINKS = {
    "USD": "https://wise.com/vn/currency-converter/usd-to-vnd-rate/history/01-01-2027",
    "Lightsail": "https://aws.amazon.com/lightsail/pricing/",
    "Workers": "https://developers.cloudflare.com/workers/platform/pricing/",
    "Pages": "https://developers.cloudflare.com/pages/functions/pricing/",
    "Clerk": "https://clerk.com/pricing",
    "Billing": "https://clerk.com/billing",
    "Stripe": "https://stripe.com/global?locale=en-US",
    "STT": "https://vnptai.io/smartvoice/vi/service-packages?service=speech-to-text",
    "TTS": "https://vnptai.io/smartvoice/vi/service-packages?service=text-to-speech",
    "SmartBot": "https://vnptai.io/smartbot/vi/price",
    "SmartReader": "https://vnptai.io/smartreader/vi/price",
    "OpenRouter": "https://openrouter.ai/api/v1/models",
    "Jev": "https://openrouter.ai/typesafe/jev-1.13",
    "Nạp tiền": "https://openrouter.ai/docs/faq",
    "Tavily": "https://docs.tavily.com/documentation/api-credits",
    "Datalab": "https://www.datalab.to/pricing",
}
VND_PER_USD = 26_030  # Wise mid-market, 2027-01-01
LIGHTSAIL_USD, WORKERS_USD = 12, 5  # One Linux IPv4 instance and one paid account per month
CLERK_FREE_MRU = 50_000  # Retained users per app, Clerk Free
CLERK_PCT, STRIPE_PCT, STRIPE_USD = 0.7, 2.9, 0.30  # Example only: US Stripe seller and US card
STT = (3_000, 2_100_000)  # VNPT STT 01, minutes and VND per monthly block
TTS = (500_000, 190_000)  # VNPT TTS 01, characters and VND per monthly block
BOT = (50_000, 30_250_000)  # SmartBot GenAI 01, requests and VND
READER = (5_000, 3_500_000)  # SmartReader 5, pages and VND
TAVILY_FREE, SEARCH_CREDITS, CREDIT_USD = 1_000, 2, .008  # Monthly credits, advanced search, USD/credit
DATALAB_USD_PER_1K = 4  # Convert Balanced per 1,000 pages
TOPUP_PCT, TOPUP_MIN_USD = 5.5, .80  # OpenRouter PayGo Standard, card purchase
# Public model list and Jev model page. USD per million input, output tokens. IDs from .env.example.
GPT, JEV = "openai/gpt-oss-120b", "typesafe/jev-1.13"
FLASH, TAGGER = "deepseek/deepseek-v4.1-flash", "deepseek/deepseek-v3.2"
RATES = {GPT: (.09, .36), JEV: (.042, 0), FLASH: (.05, .24), TAGGER: (.26, .38)}

# Round 1, proposal/en/30_innovation.md and minh_chung/chi_phi/mo_hinh.py (2026-12-26).
PAID_PCT, MONTHLY_VND = 8, 129_000
PRO_PRICE_USD = round(MONTHLY_VND / VND_PER_USD, 2)  # One USD checkout per Pro per month
ROUND1_PRO, ROUND1_FREE, SEASON_VND, SEASON_MONTHS = 2_783, 32_014, 399_000, 5
ROUND1_CLIPS, ROUND1_TTS, ROUND1_CHATS = 40, 20_000, 40  # Per Pro per month
CARD_SHARE, AUDIO_REUSE = .11, .50
MINUTES_PER_CLIP = .5  # One 30-second recording per request, no rounding

# Planning scenarios, 2027-01-02. These are monthly usage assumptions, not observed traffic.
SIZES = (100, 1_000, 10_000)
LEVELS = ("Ít", "Cơ sở", "Nhiều", "Kho trống")
USAGE = {  # Label with unit, low, base, high. Percentages are points, not fractions.
    "exams": ("Đề thi chấm nền/người", 1, 3, 5),
    "practice": ("Câu luyện/người", 10, 24, 60),
    "wrong": ("Sai trong nhóm có khóa trừ câu ngắn dạng số (%)", 14, 20, 30),
    "numeric": ("Sai trong câu ngắn có khóa số, trả lời bằng số (%)", 20, 30, 40),
    "verify": ("Lượt gọi Flash/câu cần kiểm lại", 2, 3, 5),
    "hints": ("Gợi ý/người", 2, 8, 20),
    "solutions": ("Lời giải chi tiết/người", 1, 4, 12),
    "typed": ("Lời giải thích gõ tay/người", 1, 3, 6),
    "recheck": ("Lời giải thích cần phân loại lần hai (%)", 5, 10, 20),
    "trial": ("Người dùng Free ghi âm thử một lần (%)", 25, 50, 100),
    "clips": ("Bản ghi/Pro", 5, 20, 40),
    "tts": ("Ký tự đọc thành tiếng/Pro", 2_500, 10_000, 20_000),
    "chat": ("Tin hỏi trợ lý/Pro", 5, 20, 40),
    "searches": ("Lượt tìm tài liệu/100 người", 10, 50, 200),
    "papers": ("Đề mới đọc qua Datalab/100 người", 1, 5, 20),
    "written": ("Nhóm câu tự soạn/100 người", 0, 1, 5),
}
PAGES_PER_PAPER, WRONG_UNKEYED_PCT = 8, 50  # Assumed new PDF length and share judged wrong
QUESTIONS, WRITTEN, BATCH = 22, 6, 8  # Paper size, practice minimum and tag batch (.env.example)
NEW_PDF_PCT = 10  # Empty reserve: one new file per successful search, otherwise author six questions
SEARCH_BUDGET = 5_000  # Proposed monthly cap for 10,000 users, not enforced by the product
SMARTREADER_PAGES = 0  # No teacher PDF uploads in the main scenarios
REVIEW_VND_PER_QUESTION = None  # No agreed review fee for new items
V_VND_PER_CALL = None  # No quote for a possible VNPT V replacement
# Measured offline with do_prompt.py on the bank in this branch. Uniform sampling within each pool.
SAMPLE = json.loads(Path(__file__).with_name("mau_chi_phi.json").read_text(encoding="utf-8"))
PAPERS = SAMPLE["papers"]
EXAM_MIX = {k: sum(row[k] for row in PAPERS.values()) for k in SAMPLE["practice"]}
PRACTICE_MIX = SAMPLE["practice"]
ACTIVITY = {  # Model and assumed billed output tokens per call, including reasoning
    "grade": (GPT, 160), "diagnosis": (JEV, 0), "review": (JEV, 0), "recheck": (JEV, 0),
    "hint": (GPT, 80), "solution": (GPT, 600), "chat": (GPT, 350), "verify": (FLASH, 220),
    "author": (GPT, 1_800), "tag": (TAGGER, 220),
}
EXTRA_INPUT_PCT = 15  # Allowance for tools, chat history and message formatting


def package(amount, block):
    units, vnd = block
    return ceil(Fraction(str(amount)) / units) * vnd


def scenario(level):
    index = LEVELS.index("Cơ sở" if level == "Kho trống" else level) + 1
    return {key: values[index] for key, values in USAGE.items()}


def input_tokens(count, prompt):
    return round(Fraction(count * prompt * (100 + EXTRA_INPUT_PCT), 100))


def question_counts(exams, practice):
    # Round once after combining the two different sampling frames.
    return {key: round(Fraction(exams * QUESTIONS * EXAM_MIX[key], EXAM_MIX["total"])
                       + Fraction(practice * PRACTICE_MIX[key], PRACTICE_MIX["total"]))
            for key in EXAM_MIX}


def restocking(n, level, s, search_cap):
    if level == "Kho trống":
        # One topic per graded paper/practice question, no spare items, no year filter, top_k=1.
        searches = n * (s["exams"] + s["practice"])
        if search_cap is not None:
            searches = min(searches, search_cap)
        papers = round(Fraction(searches * NEW_PDF_PCT, 100))
        return searches, papers, searches - papers
    return tuple(round(Fraction(n * s[k], 100)) for k in ("searches", "papers", "written"))


def estimate(n, level, *, minutes=MINUTES_PER_CLIP, output_factor=1, paid_pct=PAID_PCT, search_cap=None, **changes):
    if search_cap is not None and (search_cap < 0 or level != "Kho trống"):
        raise ValueError("Giới hạn tìm phải không âm và chỉ áp dụng khi kho trống.")
    if unknown := changes.keys() - USAGE.keys():
        raise ValueError(f"Tham số không có trong bảng giả định {sorted(unknown)}")
    s = scenario(level) | changes
    pro = round(n * paid_pct / 100)
    clips = pro * s["clips"] + round(Fraction((n - pro) * s["trial"], 100))
    characters = pro * s["tts"]
    mix = question_counts(n * s["exams"], n * s["practice"])
    missing = mix["missing"]
    other_keyed = mix["total"] - missing - mix["numeric_key"]
    wrong = round(Fraction(other_keyed * s["wrong"], 100))
    numeric = round(Fraction(mix["numeric_key"] * s["numeric"], 100))
    searches, papers, batches = restocking(n, level, s, search_cap)
    reviews = n * s["typed"] + clips
    calls = {
        "grade": wrong + missing,
        "diagnosis": wrong + numeric + round(Fraction(missing * WRONG_UNKEYED_PCT, 100)),
        "review": reviews, "recheck": round(Fraction(reviews * s["recheck"], 100)),
        "hint": n * s["hints"], "solution": n * s["solutions"], "chat": pro * s["chat"],
        "verify": mix["verify"] * s["verify"], "author": batches,
        "tag": papers * ceil(QUESTIONS / BATCH) + batches * ceil(WRITTEN / BATCH),
    }
    tokens_in = tokens_out = 0
    model_usd = 0
    for key, count in calls.items():
        model, reply = ACTIVITY[key]
        price_in, price_out = (Fraction(str(rate)) for rate in RATES[model])
        inputs = input_tokens(count, SAMPLE["prompts"][key]["tokens"])
        outputs = count * reply * output_factor
        tokens_in += inputs
        tokens_out += outputs
        model_usd += (inputs * price_in + outputs * price_out) / 1_000_000

    fees = {
        "nap_d": round(max(TOPUP_MIN_USD, model_usd * TOPUP_PCT / 100) * VND_PER_USD),
        "tim_de_d": round(max(0, searches * SEARCH_CREDITS - TAVILY_FREE) * CREDIT_USD * VND_PER_USD),
        "doc_de_d": round(papers * PAGES_PER_PAPER * DATALAB_USD_PER_1K / 1_000 * VND_PER_USD)
                    + package(SMARTREADER_PAGES, READER),
    }
    costs = {
        "co_dinh_d": (LIGHTSAIL_USD + WORKERS_USD) * VND_PER_USD,
        "stt_d": package(clips * minutes, STT), "tts_d": package(characters, TTS),
        "mo_hinh_d": round(model_usd * VND_PER_USD), "khac_d": sum(fees.values()),
    }
    total = sum(costs.values())
    us_card = round(pro * (PRO_PRICE_USD * (CLERK_PCT + STRIPE_PCT) / 100 + STRIPE_USD) * VND_PER_USD)
    return {
        "nguoi": n, "muc": level, "pro": pro, "phut": clips * minutes, "ky_tu": characters,
        "luot_goi": sum(calls.values()), **costs, "van_hanh_d": total,
        "moi_nguoi_d": round(total / n), "moi_pro_d": round(total / pro) if pro else None,
        "phi_the_my_qua_stripe_my_d": us_card, **fees, "luot_tim": searches, "tep_moi": papers,
        "trang_datalab": papers * PAGES_PER_PAPER, "cau_soan": batches * WRITTEN,
        "cau_moi": papers * QUESTIONS + batches * WRITTEN, "cau_cham": mix["total"],
        "khop_khoa": other_keyed + mix["numeric_key"] - wrong - numeric, "sai_so": numeric,
        "thieu_khoa": missing, "thieu_khoa_ngan": mix["missing_short"], "cau_kiem_lai": mix["verify"],
        "token_vao": tokens_in, "token_ra_tinh_phi": tokens_out, **calls,
    }


def proposal():
    voice = package((ROUND1_PRO * ROUND1_CLIPS + ROUND1_FREE) * MINUTES_PER_CLIP, STT)
    speech = package(ROUND1_PRO * ROUND1_TTS * (1 - AUDIO_REUSE), TTS)
    bot = package(round(ROUND1_PRO * ROUND1_CHATS * (1 - CARD_SHARE)), BOT)
    cost = voice + speech + bot + READER[1]
    return cost, cost * 100 / (ROUND1_PRO * SEASON_VND / SEASON_MONTHS)


def vn(value):
    if value is None:
        return "—"
    if isinstance(value, str):
        return value
    if value == int(value):
        return f"{int(value):,}".replace(",", ".")
    return str(value).replace(".", ",")


def table(header, rows):
    def line(values):
        return "| " + " | ".join(map(vn, values)) + " |"
    return "\n".join([line(header), line(["---"] + ["---:"] * (len(header) - 1)), *map(line, rows)])


def csv_text(rows):
    buffer = StringIO()
    writer = csv.DictWriter(buffer, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def sensitivity(n):
    base = estimate(n, "Cơ sở")["van_hanh_d"]
    effects = [(estimate(n, "Cơ sở", **{k: high})["van_hanh_d"] - base, label, normal, high)
               for k, (label, _, normal, high) in USAGE.items()]
    return sorted(effects, reverse=True)


def document(rows):
    def link(name):
        return f"[{name}]({LINKS[name]})"

    def amount(row, key="van_hanh_d"):
        return vn(row[key])

    base = estimate(10_000, "Cơ sở")
    empty = estimate(10_000, "Kho trống")
    limited = estimate(10_000, "Kho trống", search_cap=SEARCH_BUDGET)
    full = estimate(10_000, "Cơ sở", clips=ROUND1_CLIPS, chat=ROUND1_CHATS, trial=100)
    rounded = estimate(10_000, "Cơ sở", minutes=1)["van_hanh_d"] - base["van_hanh_d"]
    old, ratio = proposal()
    usage = scenario("Cơ sở")
    impacts = [sensitivity(n)[0] for n in SIZES]
    drivers = ", ".join(f"{label[0].lower() + label[1:]} ở {vn(n)} người (+{vn(delta)} đ)"
                        for n, (delta, label, _, _) in zip(SIZES, impacts, strict=True))
    header = "Học sinh|Mức|Pro|Phút STT|Ký tự TTS|Lượt mô hình|Vận hành|Mỗi người|Mỗi Pro|Phí thẻ Mỹ"
    keys = "nguoi muc pro phut ky_tu luot_goi van_hanh_d moi_nguoi_d moi_pro_d phi_the_my_qua_stripe_my_d".split()
    monthly = table(header.split("|"), ([r[k] for k in keys] for r in rows))
    prices = ", ".join(f"{model.split('/')[-1]} {vn(i)}/{vn(o)}" for model, (i, o) in RATES.items())
    return f"""# Chi phí vận hành một tháng

**VI** · Với 10.000 học sinh hoạt động, {PAID_PCT}% dùng Pro và {amount(base, 'luot_tim')} lượt tìm đề, nhóm ước tính chi phí vận hành {amount(base)} đ/tháng, tức {amount(base, 'moi_nguoi_d')} đ/người. Đây là kịch bản cơ sở, chưa tính phí thu tiền, thuế, tiếp thị và duyệt câu.

**EN** · With 10,000 monthly active learners, {PAID_PCT}% on Pro and {base['luot_tim']:,} document searches, we estimate monthly operating costs of VND {base['van_hanh_d']:,}, or VND {base['moi_nguoi_d']:,} per learner. This base case excludes payment processing, taxes, marketing and human review.

Đơn vị tiền là đồng/tháng. Hai cột bình quân lấy chi vận hành chia cho số học sinh hoặc số Pro. **Phí thẻ Mỹ tính riêng**, chỉ minh họa khi bên bán có tài khoản Stripe Mỹ và khách dùng thẻ Mỹ.

{monthly}

## Cách tính và rủi ro

- [Bảng chi tiết](du_toan.csv) tách từng khoản. Mức cơ sở 10.000 người gồm hạ tầng {amount(base, 'co_dinh_d')} đ, nhận dạng giọng nói {amount(base, 'stt_d')} đ, đọc thành tiếng {amount(base, 'tts_d')} đ, mô hình {amount(base, 'mo_hinh_d')} đ, nạp tiền và tìm/đọc đề {amount(base, 'khac_d')} đ.
- Mức cơ sở chọn đều {usage['exams']} đề và {usage['practice']} câu luyện/người. Trong [kho của nhánh này](mau_chi_phi.json), `answer_of` không lấy được khóa của {EXAM_MIX['missing']}/{EXAM_MIX['total']} câu thi ({len(PAPERS)} đề 22 câu) và {PRACTICE_MIX['missing']}/{PRACTICE_MIX['total']} câu luyện có nhãn. Giả sử không bỏ trống, sai {WRONG_UNKEYED_PCT}% câu thiếu khóa, {usage['numeric']}% câu ngắn có khóa số và {usage['wrong']}% câu có khóa còn lại.
- [Chấm nền](../../backend/main.py) bỏ qua câu khớp khóa. Nếu cả khóa và đáp án đều là số, trả lời sai chỉ gọi Jev. Câu sai khác và mọi câu thiếu khóa gọi GPT, nếu sai thì gọi Jev. Flash kiểm {EXAM_MIX['verify']}/{EXAM_MIX['missing']} và {PRACTICE_MIX['verify']}/{PRACTICE_MIX['missing']} câu thiếu khóa, cơ sở {usage['verify']} lượt/câu cần kiểm. Mỗi lời kể gọi Jev một lần, {usage['recheck']}% thêm một lần sau kiểm phép tính. Gợi ý, giải, chat, soạn mỗi nhóm gọi GPT một lần. Gắn nhãn tối đa {BATCH} câu/lượt. Chưa tính thử lại.
- **Kho trống** giả định vẫn có bài đang làm, hết câu dự phòng mỗi lần [bổ sung](../../backend/main.py). Mỗi đề đều có lỗi. Mỗi đề và mỗi câu luyện kích hoạt một lượt tìm. Ở 10.000 người, {NEW_PDF_PCT}% trong {amount(empty, 'luot_tim')} lượt tìm mang về {amount(empty, 'tep_moi')} tệp mới, mỗi tệp {PAGES_PER_PAPER} trang và {QUESTIONS} câu. Mỗi lượt còn lại soạn {WRITTEN} câu, tổng {amount(empty, 'cau_soan')} câu soạn. Đây là kịch bản cực đoan.
- **Đề xuất giới hạn** {vn(SEARCH_BUDGET)} lượt tìm/tháng cho 10.000 người, hoãn cả đọc và soạn bù khi hết ngân sách. Khi kho trống, phí tìm giảm từ {amount(empty, 'tim_de_d')} xuống {amount(limited, 'tim_de_d')} đ, tổng vận hành từ {amount(empty)} xuống {amount(limited)} đ. Sản phẩm chưa áp giới hạn này.
- Cơ sở giả định {usage['trial']}% Free thử một lần, mỗi Pro ghi {usage['clips']} đoạn × {vn(MINUTES_PER_CLIP * 60)} giây, gửi đọc {vn(usage['tts'])} ký tự và hỏi {usage['chat']} tin. Tính tròn mỗi đoạn lên một phút sẽ tăng {vn(rounded)} đ ở 10.000 người. Nếu 100% Free thử, mỗi Pro ghi 40 đoạn và hỏi 40 tin, giữ nguyên mục khác thì vận hành tốn {amount(full)} đ. Chưa đo mùa thi thực tế.
- Khi tăng từng giả định riêng từ cơ sở lên nhiều, yếu tố ảnh hưởng nhất là {drivers}.
- Với 10.000 người ở mức cơ sở, tiền duyệt là {amount(base, 'cau_moi')} × `REVIEW_VND_PER_QUESTION`. Nếu thay mô hình và giữ số lượt, tiền gọi V là {amount(base, 'luot_goi')} × `V_VND_PER_CALL`. Chưa có hai đơn giá này.

## Giá tham chiếu và tái lập

Tra ngày {DATE}, [Wise 01/01/2027]({LINKS['USD']}) {vn(VND_PER_USD)} đ/USD. Làm tròn từng khoản đến đồng.

- {link('Lightsail')} Linux IPv4 2 GB {LIGHTSAIL_USD} USD, {link('Workers')} và {link('Pages')} chung gói {WORKERS_USD} USD, {link('Clerk')} miễn tới {vn(CLERK_FREE_MRU)} MRU. Chưa kiểm sức tải máy. Ví dụ {link('Billing')} thu {vn(CLERK_PCT)}% + {vn(STRIPE_PCT)}% + {vn(STRIPE_USD)} USD mỗi giao dịch {vn(PRO_PRICE_USD)} USD theo giá đề xuất {vn(MONTHLY_VND)} đ. {link('Stripe')} chưa liệt kê Việt Nam cho bên bán mở tài khoản trực tiếp.
- Mua tròn gói tháng {link('STT')} {vn(STT[1])} đ/{vn(STT[0])} phút, {link('TTS')} {vn(TTS[1])} đ/{vn(TTS[0])} ký tự. {link('Tavily')} nâng cao {SEARCH_CREDITS} tín dụng/lượt, miễn {vn(TAVILY_FREE)} rồi {vn(CREDIT_USD)} USD/tín dụng. {link('Datalab')} Balanced {DATALAB_USD_PER_1K} USD/1.000 trang.
- {link('OpenRouter')} và {link('Jev')} tính USD/triệu token vào/ra, {prices}. {link('Nạp tiền')} {vn(TOPUP_PCT)}%, tối thiểu {vn(TOPUP_MIN_USD)} USD/lần. Đếm đầu vào giả lập bằng `o200k_base`, cộng {EXTRA_INPUT_PCT}% cho định dạng, lịch sử và công cụ. Token ra là giả định.
- Vòng 1 dùng {vn(ROUND1_PRO)} Pro, {vn(ROUND1_FREE)} Free, cả {link('SmartBot')} và {link('SmartReader')}. Bốn dịch vụ VNPT tốn {vn(old)} đ, bằng {vn(round(ratio, 1))}% doanh thu gói 399.000 đ/5 tháng quy theo tháng. Mục tiêu {PAID_PCT}% tính trên người hoàn thành bài đầu vào. Bảng này dùng người hoạt động tháng, OpenRouter và Datalab.

Từ gốc kho chạy `python handoff/bao/du_toan.py --check` để so bảng, bỏ `--check` để tạo lại. Xem [giả định và đơn giá](du_toan.py). Dùng Python backend chạy `python handoff/bao/do_prompt.py --check` để so mẫu, thay bằng `--write` để đo lại. Lần đầu có thể cần tải bộ từ công khai.
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    rows = [estimate(n, level) for n in SIZES for level in LEVELS]
    for extension, content in ((".csv", csv_text(rows)), (".md", document(rows))):
        output = Path(__file__).with_suffix(extension)
        if args.check:
            if output.read_text(encoding="utf-8") != content:
                raise SystemExit(f"Khác kết quả tính trong {output.name}")
        else:
            output.write_text(content, encoding="utf-8")
    print(f"{len(rows)} kịch bản, đã {'đối chiếu' if args.check else 'ghi'} Markdown và CSV.")


if __name__ == "__main__":
    main()
