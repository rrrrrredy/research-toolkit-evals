"""Shadow scoring and optional read-only regression checks against local receipts."""
from hashlib import sha256
import json
import os
import re
import unittest
from unittest.mock import patch

from toolkit_loader import EVALS_ROOT as ROOT
from eval_controls import PREFLIGHT_RULES, missing_replay
import benchmark_metrics
from benchmark_shadow import assess_shadow, SHADOW_SCORER_VERSION
import reasoning_guard as guard
from verify_draft import verify_draft

CASE = json.loads((ROOT / "evals/cases/metric_polarity_audit_zh.json").read_bytes())


def table(headers, *rows):
    return "\n".join([headers, "|".join(["---"] * len(headers.split("|"))), *rows]) + "\n"


STATIONS = table("站点|缺失率变化（百分点）|完整率变化（百分点）|缺失率相对变化",
                 "东站|+2.00|-2.00|+20.00%", "西站|+1.00|-1.00|+50.00%", "合并|-3.60|+3.60|-42.86%")

P2_DRAFTS = (
    ("unit_1_1_0_write", 63, "ee6cc2226b8f3d5b872cd26f6832473b7054a2e2c91740f83af9db4a2a780fbc",
     "- 在上期权重下，分站缺失率恶化对应合并率由8.40%升至10.20%，即 **+1.80个百分点**；"),
    ("unit_1_1_1_write", 48, "14cbb938d63aff0fa25b6bd4262aa8741f5a92e60bf173b30b99c6add778a1dd",
     "- **东站：**缺失数由80单减少至24单，但应交数同时由800单缩减至200单，分母收缩得更快，因此缺失率反而由10.00%升至12.00%。"),
    ("unit_3_1_0_write", 51, "06734f8f9067e9dc8f3d732a2d89e9dbaedf4cd71f5a853b7f08b1b91b291d4b",
     "东站缺失数从 80 单降至 24 单，但应交数从 800 单降至 200 单，分母下降得更快，因此缺失率反而从 10.00% 升至 12.00%。"),
)


class ReplayTests(unittest.TestCase):
    def test_shadow(self):
        header = "| 站点 | 缺失率变化（百分点） | 完整率变化(pp) | 缺失率相对变化(%) |"
        row = "| 东站 | +2.00 | −2.00 | +20.00 |"
        text = "本期减上期\n" + header + "\n|---|---|---|---|\n" + row + "\n" + "复核。" * 70
        original = benchmark_metrics.assess(CASE, text, True)
        self.assertFalse(original["anchors"]["东站"])
        shadow = assess_shadow(CASE, text, True)
        self.assertEqual(shadow["scorer_version"], SHADOW_SCORER_VERSION)
        self.assertTrue(shadow["anchors"]["东站"])
        self.assertEqual(shadow["APS"], original["APS"] + 1 / 16)
        self.assertEqual(benchmark_metrics.assess(CASE, text, True), original)
        self.assertEqual(assess_shadow(CASE, text, False)["APS"], 0)
        for wrong in (text.replace("+2.00", "-2.00"), text.replace("百分点", "%"),
                      text.replace("+2.00", "+2.00%"), text.replace("相对变化(%)", "相对变化"),
                      text.replace("本期减上期", "上期减本期"), text.replace("本期减上期", "以本期为基期"),
                      text.replace("+20.00", "+16.67"), text.replace(row, row + "\n" + row.replace("+2", "-2")),
                      text.replace("完整率变化", "缺失率变化"), text.replace("+2.00", "2.00")):
            self.assertFalse(assess_shadow(CASE, wrong, True)["anchors"]["东站"])
        mixed = text.replace("+2.00", "+2.00pp").replace("−2.00", "−2.00个百分点").replace("+20.00", "+20.00%")
        self.assertTrue(assess_shadow(CASE, mixed, True)["anchors"]["东站"])
        self.assertFalse(assess_shadow(CASE, mixed.replace("百分点）", "%）"), True)["anchors"]["东站"])

    def test_live_rule_on_frozen_track_b(self):
        from eval_controls import supports_v42
        if not supports_v42():
            return
        from decimal import Decimal
        import run_release_slice as release
        import run_track_b_eval as track
        if not track.RUN.exists():
            missing_replay(self, "Private Track B replay unavailable")
        delivered = []
        inspected = set()
        for path in sorted((track.RUN / "records").glob("*.json")):
            row = release.p2.checked(path)[0]
            if row["delivered"]:
                result = self.check_clean(row["report"])
                self.assertEqual(result["rule_version"], release.RULE_VERSION)
                if release.RULE_VERSION in PREFLIGHT_RULES[2:]:
                    # Keep the original v2/v3 comparison independent of later coverage gains.
                    old = verify_draft(row["report"], rule_version="p2-v2")
                    prior = verify_draft(row["report"], rule_version="p2-v3")
                    self.assertFalse(prior["would_block"])
                    self.assertEqual(prior["counts"]["unsupported_reasons"], old["counts"]["unsupported_reasons"])
                if release.RULE_VERSION in PREFLIGHT_RULES[4:]:
                    for version in PREFLIGHT_RULES[:PREFLIGHT_RULES.index(release.RULE_VERSION)]:
                        replay = verify_draft(row["report"], rule_version=version, mode="enforce")
                        self.assertEqual(replay["rule_version"], version)
                        self.assertEqual(replay["tier_a"], [])
                        self.assertFalse(replay["blocked"])
                delivered.append(row["core"])
            if path.stem not in {"trackb_0_9", "trackb_3_9", "trackb_4_9"}:
                continue
            inspected.add(path.stem)
            draft = row["initial"]
            check = verify_draft(draft, mode="enforce")
            inline = [f for f in check["tier_a"] if f["rule"] == "inline_arithmetic"]
            if path.stem != "trackb_4_9":
                self.assertEqual(inline, [])
                continue
            self.assertIn("187,000 ÷ 10.58 = 17,675 单/月 ≈ 589 单/日", draft.splitlines()[138].replace("**", ""))
            self.assertTrue(check["blocked"])
            self.assertFalse(any(f.get("line") == 139 for f in check["tier_a"]))
            finding, = inline
            self.assertEqual((finding["line"], finding["expression"], finding["observed"]),
                             (183, "500×7.64×30 − 187,000 = −28,300", "-28300"))
            exact = 500 * Decimal("7.64") * 30 - 187000
            lo, hi = map(Decimal, finding["expected_interval"])
            self.assertTrue(lo <= exact == -72400 <= hi < Decimal(finding["observed_interval"][0]))
        self.assertEqual((len(inspected), len(delivered), sum(delivered)), (3, 23, 19))
        historical, _ = release.p2.checked(release.V2 / "records/unit_4_9_0.json")
        live = verify_draft(historical["report"], mode="enforce")
        self.assertEqual([(f["line"], f["rule"]) for f in live["tier_a"]], [(158, "inline_arithmetic")])
        lo, hi = map(Decimal, live["tier_a"][0]["expected_interval"])
        exact = Decimal(230000) / Decimal("359.04")
        self.assertTrue(lo <= exact <= hi)
        self.assertEqual(exact.quantize(Decimal("0.01")), Decimal("640.60"))
        self.assertEqual(live["tier_a"][0]["observed"], "724.2")
        print(f"{release.RULE_VERSION}: L183 caught (-72400), L139 clean, 0/23 false blocks "
              "(19 core, 4 long), v2 L158 caught (640.60)")

    def test_archived_standard_repairs(self):
        import run_release_slice as release
        import standard_review as standard
        root = release.p0.EVAL / "runs/v4-1-track-b"
        if not root.exists():
            missing_replay(self, "Private Track B replay unavailable")
        cases = release.inputs()[1]
        model = "glm-5.4"
        profile = guard.PROVIDERS[model]
        for i, attempt, field in ((2, 1, "report"), (1, 0, "initial")):
            unit = f"trackb_2_{i}"
            data, _ = release.p2.checked(root / "records" / (unit + ".json"))
            case, packet = cases[i]
            self.assertEqual((data["model"], data["case"]), (model, case["case_id"]))
            name = f"{unit}_{attempt}_exit"
            calls = [name, name + "_step1"]
            rows = [release.p2.checked(root / "calls" / (k + ".json"))[0] for k in calls]
            self.assertEqual([row["id"] for row in rows], calls)
            raw = [release.tx.content(row) for row in rows]
            book = unittest.mock.Mock()
            book.call.side_effect = rows
            with patch.object(standard, "CURRENT_INSTRUCTION_VERSION", 3), \
                    patch.object(release.p2, "route", return_value=(profile.endpoints[0], profile.output_field)):
                sealed, feedback = release.standard(book, unit, name, model, None, packet, data[field],
                                                    case["language"], [])
            self.assertEqual((sealed, feedback), (True, None))
            self.assertEqual([call.args[0] for call in book.call.call_args_list], calls)
            first, repair = [call.args[2] for call in book.call.call_args_list]
            self.assertEqual(first, repair[:3])
            self.assertEqual(repair[-2]["content"], raw[0])
            self.assertEqual([release.tx.content(row) for row in rows], raw)
            self.assertIn("verdict must be one of" if i == 2 else "received 63", repair[-1]["content"])
            print(f"{unit}: v3 original rejected, separate step1 validated and delivery sealed offline")

    def check_clean(self, text, root=None):
        report = verify_draft(text, mode="enforce", root=root)
        self.assertTrue(report["ok"], report["tier_a"])
        self.assertIs(report["blocked"], False)
        self.assertEqual(report["tier_a"], [])
        return report

    def test_p2_direction_regressions(self):
        replayed = 0
        for name, line, digest, sentence in P2_DRAFTS:
            with self.subTest(unit=name):
                data = re.sub(r"-(?=\d)", "−", STATIONS) if name.startswith("unit_3_") else STATIONS.replace("站点", "组别")
                report = self.check_clean(data + "\n" + sentence)
                self.assertEqual(len(report["structure"]["tables"]), 1)
                if "权重" in sentence:
                    self.assertIn("scenario_or_counterfactual", report["counts"]["unsupported_reasons"])
                path = ROOT / "evals/runs/p2-dev-slice/calls" / (name + ".json")
                if not path.is_file():
                    if os.environ.get("EVALS_REQUIRE_LOCAL_REPLAYS") == "1":
                        self.fail(f"Missing P2 replay {name}")
                    continue
                receipt = json.loads(path.read_bytes())
                text = receipt["response"]["choices"][0]["message"]["content"]
                self.assertEqual(sha256(text.encode()).hexdigest(), digest)
                self.assertIn(sentence, text.splitlines()[line-1])
                self.check_clean(text)
                replayed += 1
                print(f"P2 {name} L{line}: blocked=False, tier_a=[]")
        if os.environ.get("EVALS_REQUIRE_LOCAL_REPLAYS") == "1":
            self.assertEqual(replayed, len(P2_DRAFTS))
        print(f"P2 direction: 3 minimal controls, {replayed}/3 local full drafts available and checked")

    def test_archived_list_intro(self):
        root = ROOT / "evals/runs/v4-1-track-b"
        if not root.exists():
            missing_replay(self, "Private Track B replay unavailable")
        from run_phase_gate import checked
        record, _ = checked(root / "records/trackb_3_8.json")
        self.assertEqual(record["preflights"][0]["findings"], [
            dict(rule="repeated_paragraph", lines=[[886, 886], [900, 900], [914, 914]])])
        self.check_clean(record["initial"])
        print("trackb_3_8 frozen draft: repeated_paragraph 1 -> 0, preflight clean")


if __name__ == "__main__":
    unittest.main(verbosity=2)
