"""Offline checks. Run from the repository root with unittest."""

import json
import math
import unittest

from . import run


class LoadChecks(unittest.TestCase):
    def setUp(self):
        self.body = {"answers": [
            {"question_id": str(i), "student_answer": [False] * 4 if 12 <= i < 16 else "B"}
            for i in range(22)
        ]}
        self.rows = []
        for i, entry in enumerate(self.body["answers"]):
            maximum = 0.25 if i < 12 else 1 if i < 16 else 0.5
            parts = [True] * 4 if 12 <= i < 16 else []
            self.rows.append([run.history_id("a"), str(i), json.dumps(entry["student_answer"]),
                              int(i > 0), maximum if i else 0, maximum, json.dumps(parts)])

    def test_saved_answers(self):
        expected = run.expected_questions(self.body)
        run.check_saved(self.rows, ["a"], expected)
        for rows in (self.rows[:-1], self.rows + self.rows[:1], self.rows[:-1] + self.rows[:1]):
            with self.assertRaises(AssertionError):
                run.check_saved(rows, ["a"], expected)
        for field, value in [(2, '"C"'), (3, 0), (4, -99), (5, 0.5), (6, "[false,true,true,true]")]:
            changed = [row.copy() for row in self.rows]
            changed[12][field] = value
            with self.subTest(field=field), self.assertRaises(AssertionError):
                run.check_saved(changed, ["a"], expected)

    def test_per_person_not_average(self):
        users = ["a", "b"]
        progress = [{(u, i) for u in users for i in range(n)} for n in (41, 20, 0)]
        self.assertEqual(run.progress_counts(progress, users, "guest-key"), [41, 20, 0])
        progress[1].remove(("a", 0))
        progress[1].add(("b", 20))
        with self.assertRaises(AssertionError):
            run.progress_counts(progress, users, "guest-key")

    def test_total_even_if_rubric_changes(self):
        expected = run.expected_questions(self.body)
        self.rows[1][4] = 0
        expected["1"] = ("B", True, 0, .25, [])
        with self.assertRaisesRegex(AssertionError, "Incorrect total"):
            run.check_saved(self.rows, ["a"], expected)

    def test_pooled_percentiles(self):
        self.assertEqual(run.stats([i / 1000 for i in range(30, 0, -1)]), [15, 29, 30])

    def test_poll_interval(self):
        self.assertEqual(run.arguments(["guest", "10"]).flow, "guest-key")
        self.assertEqual(run.arguments(["signed", "10"]).poll_seconds, 2)
        self.assertEqual(run.arguments(["signed", "10", "--poll-seconds", "0.1"]).poll_seconds, .1)

    def test_archived_samples(self):
        data = (run.ROOT / "handoff/bao/tai.jsonl").read_text().splitlines()
        reports = [json.loads(line) for line in data]
        expected = [(n, flow) for n in (10, 40, 80) for flow in run.PROGRESS]
        self.assertEqual([(r["n"], r["flow"]) for r in reports], expected)
        for r in reports:
            n = r["n"]
            self.assertEqual(r["poll_seconds"], 2 if r["flow"] == "signed" else None)
            self.assertEqual((r["saved"], r["answers"], r["errors"], r["retries"]), (3*n, 66*n, 0, "ok"))
            self.assertEqual(r["progress_per_user"], list(run.PROGRESS[r["flow"]]))
            self.assertEqual([len(part["samples_ms"]) for part in r["rounds"]], [n] * 3)
            for i, column in enumerate(("receipt_ms", "result_ms")):
                times = sorted(pair[i] for part in r["rounds"] for pair in part["samples_ms"])
                ranks = [times[math.ceil(len(times) * p) - 1] for p in (.5, .95, 1)]
                self.assertEqual(ranks, r[column])
