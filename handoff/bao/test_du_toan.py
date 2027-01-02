"""Run from the repository root with python -m unittest handoff.bao.test_du_toan."""

import csv
from pathlib import Path
import unittest
from unittest.mock import patch

from handoff.bao import du_toan as budget


class MonthlyBudget(unittest.TestCase):
    def test_published_rows_and_operating_totals(self):
        root = Path(__file__).parent
        rows = [budget.estimate(n, level) for n in budget.SIZES for level in budget.LEVELS]
        markdown = (root / "du_toan.md").read_text(encoding="utf-8")
        self.assertEqual(markdown, budget.document(rows))
        with (root / "du_toan.csv").open(encoding="utf-8") as f:
            saved = list(csv.DictReader(f))
        self.assertEqual(len(saved), 12)
        for row, actual in zip(rows, saved, strict=True):
            self.assertEqual(actual, {k: str(v) for k, v in row.items()})
            total = sum(row[key] for key in ("co_dinh_d", "stt_d", "tts_d", "mo_hinh_d", "khac_d"))
            self.assertEqual(row["van_hanh_d"], total)
            self.assertEqual(row["khac_d"], sum(row[k] for k in ("nap_d", "tim_de_d", "doc_de_d")))
            self.assertEqual(row["moi_nguoi_d"], round(total / row["nguoi"]))
            self.assertEqual(row["moi_pro_d"], round(total / row["pro"]))
            self.assertEqual(row["luot_goi"], sum(row[k] for k in budget.ACTIVITY))
            self.assertIn(f"| {budget.vn(total)} | {budget.vn(row['moi_nguoi_d'])} | "
                          f"{budget.vn(row['moi_pro_d'])} | {budget.vn(row['phi_the_my_qua_stripe_my_d'])} |", markdown)

    def test_whole_blocks_and_round_one(self):
        for block in (budget.STT, budget.TTS, budget.BOT, budget.READER):
            quantity, price = block
            self.assertEqual(budget.package(0, block), 0)
            self.assertEqual(budget.package(quantity, block), price)
            self.assertEqual(budget.package(quantity + .5, block), 2 * price)
        cost, pct = budget.proposal()
        self.assertEqual(cost, 125_040_000)
        self.assertEqual(round(pct, 1), 56.3)

    def test_keyed_numeric_and_matches(self):
        keyed = dict(total=22, missing=0, missing_short=0, numeric_key=6, verify=0)
        with patch.object(budget, "EXAM_MIX", keyed):
            for numeric in (0, 10):
                row = budget.estimate(100, "Cơ sở", practice=0, numeric=numeric, wrong=0)
                self.assertEqual(row["grade"] + row["verify"], 0)
                self.assertEqual(row["diagnosis"], 18 * numeric)

    def test_measured_mix_and_activity_counts(self):
        self.assertEqual(budget.EXAM_MIX, dict(total=132, missing=82, missing_short=28, numeric_key=8, verify=76))
        self.assertEqual(budget.PRACTICE_MIX, dict(total=260, missing=129, missing_short=30, numeric_key=16, verify=123))
        row = budget.estimate(10_000, "Cơ sở")
        self.assertEqual(row["thieu_khoa"], 410_000 + 119_077)
        self.assertEqual(row["thieu_khoa_ngan"], 140_000 + 27_692)
        self.assertEqual(row["grade"], 63_231 + 529_077)
        self.assertEqual(row["verify"], (380_000 + 113_538) * 3)
        self.assertEqual(row["diagnosis"], 63_231 + 16_431 + 264_538)
        self.assertEqual(row["tag"], 500 * 3 + 100)
        self.assertEqual(row["review"], 30_000 + 20_600)
        self.assertEqual(row["recheck"], 5_060)
        self.assertEqual(row["luot_goi"], 2_610_482)
        self.assertEqual(row["phut"], 10_300)
        self.assertEqual(row["stt_d"], 4 * 2_100_000)
        self.assertEqual(row["tts_d"], 16 * 190_000)
        self.assertEqual(budget.input_tokens(650, 16_361), 12_229_848)

    def test_empty_reserve_and_search_budget(self):
        row = budget.estimate(10_000, "Kho trống")
        self.assertEqual(row["luot_tim"], 270_000)
        self.assertEqual(row["tep_moi"], 27_000)
        self.assertEqual(row["trang_datalab"], 27_000 * 8)
        self.assertEqual(row["cau_soan"], 243_000 * 6)
        self.assertEqual(row["tag"], 27_000 * 3 + 243_000)
        self.assertEqual(row["cau_moi"], 27_000 * 22 + 243_000 * 6)
        limited = budget.estimate(10_000, "Kho trống", search_cap=5_000)
        self.assertEqual(limited["luot_tim"], 5_000)
        self.assertEqual(limited["tim_de_d"], 1_874_160)
        self.assertEqual((limited["tep_moi"], limited["author"]), (500, 4_500))
        self.assertLess(limited["van_hanh_d"], row["van_hanh_d"])
        off = budget.estimate(100, "Kho trống", search_cap=0)
        self.assertEqual(off["luot_tim"] + off["cau_moi"] + off["tag"] + off["author"], 0)

    def test_fees_and_zero_payers(self):
        small = budget.estimate(100, "Cơ sở")
        self.assertEqual(small["co_dinh_d"], 17 * 26_030)
        self.assertEqual(small["nap_d"], round(.8 * 26_030))
        self.assertEqual(small["tim_de_d"], 0)
        base = budget.estimate(10_000, "Cơ sở")
        self.assertEqual(base["phi_the_my_qua_stripe_my_d"], 9_965_533)
        with patch.object(budget, "STRIPE_USD", 1):
            higher = budget.estimate(10_000, "Cơ sở")
            self.assertGreater(higher["phi_the_my_qua_stripe_my_d"], base["phi_the_my_qua_stripe_my_d"])
            self.assertEqual(higher["van_hanh_d"], base["van_hanh_d"])
        for pct in (0, .1):
            free = budget.estimate(100, "Cơ sở", paid_pct=pct)
            self.assertEqual(free["phi_the_my_qua_stripe_my_d"], 0)
            self.assertIsNone(free["moi_pro_d"])
            self.assertEqual(budget.vn(free["moi_pro_d"]), "—")
            self.assertGreater(free["van_hanh_d"], 0)
