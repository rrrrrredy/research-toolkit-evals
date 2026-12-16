"""Offline surgical controls, including the real sealed ledger in strict replay mode."""
from contextlib import ExitStack, nullcontext
from hashlib import sha256
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import toolkit_loader  # Resolve the tested checkout before runtime imports.
import benchmark_transport as tx
from check_benchmark_replays import STATIONS
from check_track_b_eval import decode_review, exit_response, response, route
from eval_controls import frozen_rule, offline, supports_v42
import run_v4_2_surgical as run

PRIOR = dict(author=dict(remaining=417889, reserved_or_used=7082111, reserved_unknown=908311, known_tokens=6173800),
             judge=dict(remaining=29012, reserved_or_used=1470988, reserved_unknown=17661, known_tokens=1453327))


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        offline()
        if sha256(run.SUMMARY.read_bytes()).hexdigest() != "b5c1d030fb6cfa6fc7b37e38c152fa36ad44a3d2c36a6d5ade93974dfae6749f":
            raise AssertionError("Sealed v4.2.0 summary changed")
        cls.cases = run.release.inputs()[1]
        case = cls.cases[1][0]
        lines = ["|".join(case["required_table_headers"])]
        for site, period, total, missing, rate, complete in case["anchor_truth"]["rows"]:
            lines.append(f"{site}|{period}|{total}|{missing}|{rate}%|{complete}%")
        lines += ["\n本期减上期\n" + STATIONS, "上期权重重算10.20%，不能取消复检，无法归因。 MP01 MP02 MP03"]
        cls.draft = "\n".join(lines)

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        if supports_v42():
            # Simulate this sealed experiment with its original checker. The live
            # candidate is exercised separately by check_benchmark_replays.
            stack.enter_context(frozen_rule("p2-v2"))
            check = run.verify_draft.verify_draft("**14+28=72**", mode="enforce")
            self.assertEqual((check["rule_version"], check["blocked"]), ("p2-v2", False))
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        def swap(module, key, *args, **kwargs):
            return stack.enter_context(patch.object(module, key, *args, **kwargs))
        swap(run, "RUN", self.root / "private")
        swap(run, "SUMMARY", self.root / "summary.json")
        swap(run.track, "KEYFILE", self.root / "absent")
        swap(run.probe, "KEYFILE", self.root / "absent")
        self.creds = swap(run.track, "credentials", return_value=nullcontext())
        swap(run.release.p2, "route", side_effect=route)
        swap(run.release.p2, "source_commit", return_value=run.BASE)
        self.post = swap(tx, "post", side_effect=self.reply)
        self.seen = []

    def reply(self, profile, wire, timeout):
        payload = tx.strict(wire)
        issued = [p for p in (run.RUN / "calls").glob("*.json") if tx.read(p)["error"] == "interrupted"]
        path, = issued
        row, _ = run.release.p2.checked(path)
        self.seen.append(row["id"])
        model = payload["model"]
        self.assertEqual(profile, run.release.p2.OPENAI_PROFILE if model == run.release.ASTRA else model)
        self.assertEqual(row["request_sha256"], tx.sha(wire.decode()))
        self.assertEqual(row["input_reserved"], run.rg.calibrated_prompt_tokens(payload))
        self.assertEqual(tx.charge(row), payload[route(model)[1]] + row["input_reserved"])
        if len(payload["messages"]) == 2:
            self.assertEqual(payload["messages"][0]["content"], run.writer())
            text = self.draft if model != "LongCat-2.5" else "Local evidence and limitations. " * 90
        else:
            job = decode_review(payload)
            self.assertEqual(job["route"], "standard")
            self.assertTrue(job["instructions"].startswith(run.standard_review.instructions_for("zh", 3)))
            text = tx.canonical(exit_response(job))
        return 200, tx.canonical(response(model, text)).encode()

    def execute(self):
        with patch.object(run, "inputs", return_value=(PRIOR, self.cases, {})):
            return run.execute(True)

    def test_version_and_history(self):
        if supports_v42():
            if os.getenv("EVALS_REQUIRE_LOCAL_REPLAYS") == "1":
                self.assertEqual(run.execute(False)["prior"], PRIOR)
            with patch.object(run, "V4B", "changed"), self.assertRaisesRegex(tx.Halt, "history_drift"):
                run.inputs()
        else:
            self.assertEqual(run.verify_draft.RULE_VERSION, "p2-v1")
            with self.assertRaisesRegex(tx.Halt, "runtime_drift"):
                run.execute(True)
        self.creds.assert_not_called()
        self.post.assert_not_called()

    def test_serial_delivery_and_redaction(self):
        if not supports_v42():
            return
        summary = self.execute()
        self.assertTrue(summary["passed"], summary["halt"])
        self.assertEqual(self.seen, [u + step for u in run.SCHEDULE for step in ("_0_write", "_0_exit")])
        self.assertEqual(summary["budget"]["author"]["remaining"], 417889 - 8 * 20)
        self.assertEqual(summary["budget"]["new_judge"], {"attempts": 0, "tokens": 0})
        self.assertEqual(summary["core_shadow_APS"], 1)
        self.assertEqual(tx.read(run.SUMMARY), summary)
        for value in ("private mock", "Recomputed", "Local evidence", "MP01", str(self.root), "response"):
            self.assertNotIn(value, tx.canonical(summary))
        with self.assertRaises(tx.Halt):
            self.execute()
        self.assertEqual(self.post.call_count, 8)

    def test_stop_before_retail(self):
        if not supports_v42():
            return
        self.draft = self.draft.replace("上期权重重算", "重算")
        result = self.execute()
        self.assertEqual(result["halt"], "core_shadow_APS")
        self.assertEqual(list(result["units"]), list(run.CORE))
        self.assertFalse(result["passed"])

    def test_blocked_draft_and_revision(self):
        if not supports_v42():
            return
        self.draft += "\n500×7.64×30 − 187,000 = −28,300"
        with patch.object(run, "adjudicate", side_effect=tx.Halt("preflight_not_confirmed")):
            summary = self.execute()
        self.assertEqual(summary["halt"], "preflight_not_confirmed")
        self.assertEqual(self.post.call_count, 1)
        self.assertEqual(summary["units"][run.CORE[0]]["preflight"][0]["rules"], {"inline_arithmetic": 1})

    def test_confirmed_defect_before_rewrite(self):
        if not supports_v42():
            return
        self.draft += "\n500×7.64×30 − 187,000 = −28,300"
        def confirm(path, pre):
            self.draft = type(self).draft
        with patch.object(run, "adjudicate", side_effect=confirm):
            result = self.execute()
        first = result["units"][run.CORE[0]]
        self.assertTrue(result["passed"], result["halt"])
        self.assertEqual(first["revision"]["status"], "sufficient")
        self.assertEqual(first["revision"]["prompt_reservation"], "calibrated")
        self.assertEqual([p["blocked"] for p in first["preflight"]], [True, False])
        self.assertEqual(self.seen[:3], ["v42_3_1_0_write", "v42_3_1_1_write", "v42_3_1_1_exit"])

    def test_round_shortfall(self):
        if not supports_v42():
            return
        unit = run.CORE[0]
        model = run.SCHEDULE[unit][0]
        book = self.book(unit)
        book.exit_body = dict(model=model, messages=[])
        book.rows["prior"] = dict(pool="author", unit=unit, tokens=84000, billing="known", record_sha256="test")
        with self.assertRaisesRegex(tx.UnitLimit, "exit_shortfall"):
            self.write(book, "_1_write")
        self.assertGreater(book.units[unit]["revision"]["round_shortfall"], 0)
        self.post.assert_not_called()
        book.rows["prior"]["tokens"] = 110000
        with self.assertRaisesRegex(tx.UnitLimit, "write_shortfall"):
            self.write(book, "_1_write")
        self.post.assert_not_called()

    def book(self, unit):
        book = run.Book(PRIOR, {})
        book.active = unit
        book.units[unit] = {"reviews": []}
        return book

    def write(self, book, suffix="_0_write"):
        model = run.SCHEDULE[book.active][0]
        return book.call(book.active + suffix, model, run.release.p0.chat(run.writer(), {}), 32768,
                         unit=book.active, until=time.time() + 30, review=False, slot=None)

    def test_single_use_breakers_and_reservations(self):
        if not supports_v42():
            return
        model = run.release.ASTRA
        body = dict(model=model, messages=[])
        bound = run.rg.calibrated_prompt_tokens(body)
        self.assertEqual(run.allocation(body, 24576, True, bound + 4096)[2], 4096)
        with self.assertRaisesRegex(tx.Halt, "insufficient_budget"):
            run.allocation(body, 24576, True, bound + 4095)
        unit = run.CORE[0]
        over = response(model, "ok")
        over["usage"].update(prompt_tokens=30000, total_tokens=30007)
        for n, (status, reply, reason) in enumerate((
                (400, {}, "bad_request"), (401, {}, "authentication"), (403, {}, "forbidden"),
                (200, response("gpt-6.2-astra", "ok"), "model_mismatch"),
                (200, response(model, next(iter(tx.PROVIDERS.values()))[0] + "_API_KEY"), "unsafe_response"),
                (200, over, "reservation_exceeded"), (200, {}, "model_mismatch"),
                (503, {}, "service_unavailable"))):
            with self.subTest(reason=reason), patch.object(run, "RUN", self.root / f"case{n}"):
                self.post.side_effect = None
                self.post.return_value = (status, tx.canonical(reply).encode())
                book = self.book(unit)
                with self.assertRaisesRegex(tx.Halt, reason):
                    self.write(book)
                row, = book.rows.values()
                if row["billing"] != "known":
                    self.assertEqual(book.budget()["new_author"]["reserved_unknown"], row["reserved"])
                with self.assertRaises(tx.Halt):
                    self.write(book)
                with self.assertRaises(tx.Halt):
                    self.book(unit)
                self.assertEqual(self.post.call_count, n + 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
