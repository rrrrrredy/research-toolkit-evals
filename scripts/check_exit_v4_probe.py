"""Offline probes, including permanent pre-send reservations and the negative control."""
import toolkit_loader  # Resolve the tested checkout before any runtime imports.
from contextlib import ExitStack
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import benchmark_transport as tx
from check_reasoning_guard import decode_review
from check_run_benchmark import exit_response, response
import run_exit_v4_probe as probe

PRIOR = dict(author=dict(known_tokens=6103661, reserved_unknown=908311, reserved_or_used=7011972, remaining=488028),
             judge=dict(known_tokens=1453327, reserved_unknown=17661, reserved_or_used=1470988, remaining=29012))
DRAFTS = {u: "# Frozen manuscript\n\nIndependent unit " + u for u, _ in probe.SAMPLES}
PACKET = dict(brief="Check the two companies.", sources=[dict(id="P007", text="Original platform record.")])
DEFECT = dict(location="Company G", basis="P007 未披露 G 的节点配方选择权，P003 只支持 C。", impact="越界外推。",
              evidence_path="P007.txt")


class ProbeChecks(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        stack.enter_context(patch.object(probe, "RUN", root / "probe"))
        stack.enter_context(patch.object(probe, "SUMMARY", root / "report.json"))
        stack.enter_context(patch.object(probe, "inputs", return_value=(PRIOR, PACKET, DRAFTS, dict.fromkeys(DRAFTS, []))))
        # Exercise the ledger with this checkout's signed, synthetic assignment.
        self.version = probe.INSTRUCTION_VERSION
        stack.enter_context(patch.object(probe, "INSTRUCTION_VERSION", probe.standard_review.CURRENT_INSTRUCTION_VERSION))
        self.keys = stack.enter_context(patch.object(probe, "KEYFILE"))
        self.keys.resolve.return_value = self.keys
        self.keys.is_symlink.return_value = False
        settings = []
        for _, model in probe.SAMPLES:
            prefix, host, _ = tx.PROVIDERS[model]
            url = next(u for u in probe.rg.PROVIDERS[model].endpoints if host in u)
            settings.extend([prefix + "_BASE_URL=" + url, prefix + "_API_KEY=synthetic-offline-value"])
        self.keys.read_text.return_value = "\n".join(settings)
        self.post = stack.enter_context(patch.object(tx, "post", side_effect=self.reply))

    def reply(self, model, payload, timeout):
        unit = dict((m, u) for u, m in probe.SAMPLES)[model]
        row, _ = probe.release.p2.checked(probe.RUN / (unit + ".json"))
        self.assertEqual(row["error"], "interrupted")
        self.assertEqual(tx.charge(row), row["reserved"])
        self.assertEqual(tx.sha(payload.decode()), row["request_sha256"])
        body = tx.strict(payload)
        field = tx.PROVIDERS[model][2]
        self.assertEqual(set(body), {"model", "messages", field})
        self.assertEqual(body[field], 24576)
        job = decode_review(body)
        self.assertEqual(job["route"], "standard")
        self.assertTrue(job["instructions"].startswith(probe.standard_review.instructions_for("zh", probe.INSTRUCTION_VERSION)))
        self.assertEqual(job["assignment"]["report"], DRAFTS[unit])
        self.assertEqual(job["assignment"]["sources"], {"P007.txt": PACKET["sources"][0]["text"]})
        opinion = exit_response(job)
        if model == "glm-5.4" and self.defect:
            opinion.update(verdict="issues_found", findings=[self.defect])
        return 200, tx.canonical(response(model, tx.canonical(opinion))).encode()

    defect = DEFECT

    def test_version_drift_stops_before_credentials(self):
        self.assertEqual(self.version, 4)
        other = 4 if probe.INSTRUCTION_VERSION != 4 else 3
        with patch.object(probe, "INSTRUCTION_VERSION", other), self.assertRaisesRegex(tx.Halt, "assignment_drift"):
            probe.run("live")
        self.keys.read_text.assert_not_called()
        self.post.assert_not_called()

    def test_standard_and_replay(self):
        with patch.dict(os.environ, LONGCAT_API_KEY="inherited-value"):
            plan = probe.run("plan")
            self.keys.read_text.assert_not_called()
            self.assertLess(plan["total"], 110000)
            control = probe.run("live")
            self.assertFalse(control["v4_directive_passed"])
            self.post.assert_called_once()
            report = probe.run("controls")
            self.assertEqual(os.environ["LONGCAT_API_KEY"], "inherited-value")
            self.assertTrue(report["v4_directive_passed"], report)
            self.assertTrue(report["samples"][0]["v4"]["company_g_defect"])
            self.assertEqual(report["budget"]["author"]["remaining"], 488028 - 60)
            self.assertEqual(report["budget"]["judge"], PRIOR["judge"])
            self.assertEqual(report["budget"]["new_judge"], dict(attempts=0, tokens=0))
            self.assertEqual(probe.run("summarize"), report)
            self.assertEqual(tx.read(probe.SUMMARY), report)
            with self.assertRaisesRegex(tx.Halt, "already_attempted"):
                probe.run("live")
        self.assertEqual(self.keys.read_text.call_count, 2)
        self.assertEqual([c.args[0] for c in self.post.call_args_list], [m for _, m in probe.SAMPLES])
        for forbidden in ("Original platform", "Frozen manuscript", "未披露", "private mock", "synthetic-offline",
                          str(probe.RUN.parent)):
            self.assertNotIn(forbidden, tx.canonical(report))
        for path in probe.RUN.glob("*.json"):
            self.assertNotIn("private mock", path.read_text(encoding="utf-8"))

    def test_glm_pass_fails(self):
        self.defect = None
        report = probe.run("live")
        self.assertFalse(report["v4_directive_passed"])
        self.assertEqual(report, probe.run("summarize"))
        with self.assertRaisesRegex(tx.Halt, "negative_control_failed"):
            probe.run("controls")
        self.post.assert_called_once()
        self.keys.read_text.assert_called_once()

    def test_unrelated_finding_fails(self):
        self.defect = dict(DEFECT, basis="公司 G 的平台日期不明确。")
        report = probe.run("live")
        self.assertFalse(report["v4_directive_passed"])
        self.assertEqual(report, probe.run("summarize"))
        with self.assertRaisesRegex(tx.Halt, "negative_control_failed"):
            probe.run("controls")
        self.post.assert_called_once()
        self.keys.read_text.assert_called_once()

    def test_budget_before_credentials(self):
        with patch.object(probe, "LIMIT", 1), self.assertRaisesRegex(tx.Halt, "author_budget"):
            probe.run("live")
        self.keys.read_text.assert_not_called()
        self.post.assert_not_called()

    def test_unknown_truncated_and_invalid_never_retry(self):
        _, second, third = [m for _, m in probe.SAMPLES]
        truncated = response(second, "")
        truncated["choices"][0]["finish_reason"] = "length"
        probe.run("live")
        self.post.side_effect = [(200, tx.canonical(truncated).encode()),
                                 (200, tx.canonical(response(third, '{"verdict":"pass"}')).encode())]
        report = probe.run("controls")
        rows = [r["v4"] for r in report["samples"]]
        self.assertEqual([r["error"] for r in rows], [None, "length_without_output", "invalid_review"])
        self.assertFalse(report["v4_directive_passed"])
        with self.assertRaisesRegex(tx.Halt, "already_attempted"):
            probe.run("live")
        self.assertEqual(self.post.call_count, 3)

    def test_unknown_glm_charge(self):
        self.post.side_effect = TimeoutError()
        report = probe.run("live")
        self.assertEqual(report["budget"]["new_author"]["reserved_unknown"], report["samples"][0]["v4"]["reserved"])
        with self.assertRaisesRegex(tx.Halt, "negative_control_failed"):
            probe.run("controls")
        self.post.assert_called_once()

    def test_cost_ceiling(self):
        probe.run("live")
        with patch.dict(probe.MAX_COST, trackb_4_2=20, trackb_1_2=19):
            report = probe.run("controls")
        self.assertEqual([s["passed"] for s in report["samples"]], [True, True, False])
        self.assertFalse(report["v4_directive_passed"])

    def test_hard_stops(self):
        model = probe.SAMPLES[0][1]
        large = response(model, "")
        large["usage"] = dict(prompt_tokens=200000, completion_tokens=1, total_tokens=200001)
        for code, http, body in (("bad_request", 400, {}), ("model_mismatch", 200, response("different", "")),
                                 ("reservation_exceeded", 200, large),
                                 ("unsafe_response", 200, response(model, "synthetic-offline-value"))):
            with self.subTest(code=code), patch.object(probe, "RUN", probe.RUN.parent / code):
                self.post.reset_mock()
                self.post.side_effect = [(http, tx.canonical(body).encode())]
                with self.assertRaisesRegex(tx.Halt, code):
                    probe.run("live")
                self.post.assert_called_once()
                with self.assertRaisesRegex(tx.Halt, "already_attempted"):
                    probe.run("live")
                self.post.assert_called_once()

    def test_interrupted_held(self):
        self.post.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            probe.run("live")
        with self.assertRaisesRegex(tx.Halt, "already_attempted"):
            probe.run("live")
        self.post.assert_called_once()
        row, _ = probe.release.p2.checked(next(probe.RUN.glob("*.json")))
        self.assertEqual(row["billing"], "unknown_billing")
        self.assertEqual(tx.charge(row), row["reserved"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
