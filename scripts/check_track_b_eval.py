"""Track B controls. The synthetic suite never opens credentials or any network connection."""
import toolkit_loader  # Resolve the tested checkout before any runtime imports.
from contextlib import ExitStack
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import benchmark_transport as tx
from check_reasoning_guard import decode_review
from check_run_benchmark import exit_response, response
from eval_controls import frozen_p2_inputs, offline, supports_v42
import run_release_slice as release
import run_track_b_eval as track
import track_b_budget as budget


def route(model):
    provider = release.reasoning_guard.PROVIDERS[model]
    return provider.endpoints[0], provider.output_field


def reply(profile, body, timeout):
    payload = tx.strict(body)
    model = payload["model"]
    if profile != (release.p2.OPENAI_PROFILE if model == release.ASTRA else model):
        raise AssertionError("provider")
    if len(payload["messages"]) == 2:
        text = "# Decision\n\n" + "Evidence for the recommendation and limitations. " * 75
    else:
        text = tx.canonical(exit_response(decode_review(payload)))
    return 200, tx.canonical(response(model, text)).encode()


class TrackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        offline()
        _, cls.cases = release.inputs()

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.prior = {"author": dict(known_tokens=4977905, reserved_unknown=869306, reserved_or_used=5847211,
                                     remaining=1652789),
                      "judge": dict(known_tokens=1453327, reserved_unknown=17661, reserved_or_used=1470988,
                                    remaining=29012)}
        stack.enter_context(patch.object(release.p2, "route", side_effect=route))
        self.post = stack.enter_context(patch.object(tx, "post", side_effect=reply))
        stack.enter_context(patch.object(track, "credentials", side_effect=AssertionError("credentials")))
        self.spec = track.protocol()
        self.messages = release.p0.chat(track.writer_prompt("en"), self.cases[8][1])

    def book(self):
        return track.TrackBook(self.root, self.prior, {}, self.spec)

    def write(self, book, messages=None):
        return book.call("trackb_0_8_0_write", release.DEEP, messages or self.messages, 32768,
                         unit="trackb_0_8", until=time.time()+30)

    def test_historical_rule_is_scoped(self):
        import verify_draft
        current = verify_draft.RULE_VERSION
        with frozen_p2_inputs():
            self.assertEqual((release.RULE_VERSION, release.p2.RULE_VERSION), ("p2-v1", "p2-v1"))
            result = release.verify_draft("14+28=72", mode="enforce")
            self.assertEqual((result["rule_version"], result["blocked"]), ("p2-v1", False))
        self.assertEqual((verify_draft.RULE_VERSION, release.RULE_VERSION), (current, current))
        with patch.object(verify_draft, "RULE_VERSION", "unknown"), self.assertRaises(AssertionError):
            supports_v42()
        if supports_v42():
            with patch.object(release.reasoning_guard, "check_revision_budget", None), self.assertRaises(AssertionError):
                supports_v42()

    def test_prompts(self):
        self.assertEqual(release.BASE, "71d45f9f555bcfb0c2bbc688d597f9a306a2abef")
        for source, size, checksum in (
            (None, 16_947, "47b5863ebe4fb390bb7e4ce581b805953db6e6ca95cfd174388c2205c3aa3279"),
            ("b74bb4cb7c8dcbb764d3aec95eed67f88eb94e85", 17_095,
             "f0beede3d4c6f84e04ec60f57fc6d07cbc32704508450b7bf62b87197597223c"),
        ):
            with frozen_p2_inputs(source=source):
                frozen = release.p2.p2_prompt()
                self.assertEqual((len(frozen.encode()), tx.sha(frozen)), (size, checksum))
        self.assertEqual(release.p0.ROOT, toolkit_loader.TOOLKIT_ROOT)
        original = release.p2.p2_prompt()
        for name in ("SKILL.md", "references/writing-style.md", "references/quality-gates.md"):
            content = (release.p0.ROOT / name).read_text(encoding="utf-8")
            self.assertTrue(content.strip())
            self.assertIn(content, original)
        for lang, words in (("en", ("self-selected", "independent verification", "## Voice")),
                            ("zh", ("自招样本", "因果关系", "独立核查", "## 叙述立场"))):
            text = track.writer_prompt(lang)
            self.assertLess(len(text.encode()), len(original.encode()))
            for word in words:
                self.assertIn(word, text)
            for word in ("check-draft", "verify_draft", "analysis/calc_ledger", "subagents-and-review-loop",
                         "research-workflow.md", "writing-examples"):
                self.assertNotIn(word, text)
            print(tx.canonical(dict(language=lang, bytes=len(text.encode()), previous=len(original.encode()))))
        self.assertEqual(release.p2.p2_prompt(), original)

    def test_allocations_and_output_digits(self):
        for model, floor in track.EXIT_MIN.items():
            messages = [dict(role="user", content="证据" * 300)]
            wire = budget.serialize(model, messages, 24576)
            bound = budget.prompt_bound(wire)
            self.assertLess(bound, len(wire.encode()) + 512)
            full = track.allocate(model, messages, 24576, True, 120000, 120000)
            self.assertEqual(full.cap, 24576)
            limited = track.allocate(model, messages, 24576, True, bound + floor, 120000)
            self.assertEqual(limited.cap, floor)
            self.assertLessEqual(limited.reserved, bound + floor)
            self.assertEqual(limited.prompt, budget.prompt_bound(limited.wire))
            self.assertEqual(tx.strict(limited.wire)[route(model)[1]], floor)
            with self.assertRaisesRegex(tx.UnitLimit, "unit_budget"):
                track.allocate(model, messages, 24576, True, bound + floor - 1, 120000)
            with self.assertRaisesRegex(tx.Halt, "author_budget"):
                track.allocate(model, messages, 24576, True, 120000, bound + floor - 1)
        self.post.assert_not_called()

    def test_usage_coverage(self):
        approved = dict(reconstructed=340, measured=332, measured_underestimates=0,
                        missing_usage=8, unknown_reservations=396823)
        budget.require_measured(approved)
        for change in (dict(measured_underestimates=1), dict(measured=331, missing_usage=9),
                       dict(unknown_reservations=396822), dict(unknown_reservations=396824),
                       dict(reconstructed=341), dict(measured=340, missing_usage=0)):
            with self.subTest(change=change), self.assertRaisesRegex(tx.Halt, "incomplete_prompt_usage"):
                budget.require_measured({**approved, **change})

    def test_individual_historical_reservations(self):
        messages = release.p0.chat(release.p0.COMMON, {"text": "测量"})
        wire = budget.serialize(release.DEEP, messages, 32768)
        row = dict(model=release.DEEP, messages=[dict(sha256=tx.sha(release.p0.COMMON)), messages[1]],
                   request_sha256=tx.sha(wire), output_limit=32768,
                   reserved=len(wire.encode()) + 512 + 32768, billing="unknown_billing")
        with self.assertRaisesRegex(tx.Halt, "unverified_billing"):
            budget.calibration({"x": dict(row, billing="known", tokens=0)})
        with self.assertRaisesRegex(tx.Halt, "historical_wire_drift"):
            budget.calibration({"x": dict(row, reserved=row["reserved"]-1)})
        with patch.object(tx, "charge", return_value=row["reserved"]-1), \
                self.assertRaisesRegex(tx.Halt, "unverified_billing"):
            budget.calibration({"x": row})
        with self.assertRaisesRegex(tx.Halt, "insufficient_calibration_margin"):
            budget.calibration({"x": dict(row, billing="known", usage={"prompt_tokens": budget.weight(wire)//3})})

    def test_restart_and_pairing(self):
        book = self.book()
        with self.assertRaisesRegex(tx.Halt, "batch_order"):
            track.run_batch(book, self.cases, 2, 1)
        with self.assertRaisesRegex(tx.Halt, "invalid_batch"):
            track.run_batch(book, self.cases, 1, 11)
        self.assertEqual(track.run_batch(book, self.cases, 1, 1)["completed"], 1)
        self.assertEqual(self.post.call_count, 2)
        self.assertTrue(book.records["trackb_0_8"]["delivered"])
        resumed = self.book()
        self.assertEqual(track.run_batch(resumed, self.cases, 1, 1)["completed"], 2)
        self.assertEqual(self.post.call_count, 4)
        self.assertEqual(resumed.remaining, track.AUTHOR_CAP-80)
        originals = {f"unit_0_{i}_{k}": dict(resumed.records[f"trackb_0_{i}"], method=method)
                     for i in (8, 9) for k, method in enumerate(release.METHODS)}
        result = track.summary(resumed, ({}, originals), self.cases, {})
        self.assertEqual(result["groups"]["long"]["V4-TrackB"]["delivered"], 2)
        model = result["groups"]["long"]["by_model"][release.DEEP]
        self.assertEqual(model["V4"]["planned"], model["V4-TrackB"]["planned"])
        self.assertEqual(model["V4-TrackB"]["usage"]["known_tokens"], 80)
        self.assertEqual(result["budget"]["new_author"]["reservation_exceeded"], 0)
        self.assertEqual(result["budget"]["new_judge"], {"attempts": 0, "tokens": 0})
        self.assertEqual(result["budget"]["judge"]["remaining"], 29012)
        for word in ("Evidence for", "private mock", str(self.root), "report", "execution_id"):
            self.assertNotIn('"' + word + '"' if word == "report" else word, tx.canonical(result))

    def test_replay_drift_or_lost_receipt(self):
        saved = self.write(self.book())
        self.assertEqual(self.write(self.book()), saved)
        with self.assertRaisesRegex(tx.Halt, "request_drift"):
            self.write(self.book(), self.messages + [{"role": "user", "content": "different"}])
        with self.assertRaisesRegex(tx.Halt, "duplicate_request"):
            self.book().call("trackb_0_9_0_write", release.DEEP, self.messages, 32768,
                             unit="trackb_0_9", until=time.time()+30)
        (self.root / "calls" / (saved["id"] + ".json")).unlink()
        with self.assertRaisesRegex(tx.Halt, "lost_call"):
            self.book()
        self.assertEqual(self.post.call_count, 1)

    def test_crash_unknown_never_resent(self):
        self.post.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.write(self.book())
        book = self.book()
        lost = self.write(book)
        self.assertEqual(lost["billing"], "unknown_billing")
        self.assertEqual(book.remaining, track.AUTHOR_CAP - lost["reserved"])
        track.run_batch(book, self.cases, 1, 1)
        self.assertFalse(self.book().records["trackb_0_8"]["delivered"])
        self.assertEqual(self.post.call_count, 1)

    def test_timeout_and_no_judges(self):
        with self.assertRaisesRegex(tx.Halt, "unauthorized_request"):
            self.book().call("judge", release.DEEP, self.messages, 24576)
        self.post.side_effect = TimeoutError
        row = self.write(self.book())
        self.assertEqual(row["error"], "timeout")
        self.assertEqual(self.write(self.book()), row)
        self.assertEqual(self.post.call_count, 1)

    def test_fatal_errors_persist(self):
        for reason, raw in (("bad_request", (400, b"{}")),
                            ("model_mismatch", (200, tx.canonical(response("wrong", "x")).encode())),
                            ("reservation_exceeded", (200, tx.canonical(dict(response(release.DEEP, "x"),
                                usage=dict(prompt_tokens=55000, completion_tokens=2, total_tokens=55002))).encode()))):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as temp:
                self.root = Path(temp)
                self.post.side_effect = lambda *args: raw
                with self.assertRaisesRegex(tx.Halt, reason):
                    self.write(self.book())
                with self.assertRaisesRegex(tx.Halt, reason):
                    self.book()
        self.assertEqual(self.post.call_count, 3)

    def test_floors_and_batch3_threshold(self):
        book = self.book()
        with patch.object(track, "AUTHOR_CAP", 1000):
            result = track.run_batch(book, self.cases, 1, 1)
            self.assertEqual((result["stop"], result["new"]), ("author_budget", 0))
        self.post.assert_not_called()
        book.stop_reason = None
        book.records = {k: {} for k, (batch, _, _) in track.SCHEDULE.items() if batch < 3}
        usage = dict(unit="trackb_0_8", billing="known", tokens=1000000, error=None, usage={})
        book.rows = {"prior": usage}
        self.assertTrue(track.batch_allowed(book, 3))
        book.rows["third"] = dict(usage, unit="trackb_0_4", tokens=100)
        self.assertTrue(track.batch_allowed(book, 3))
        usage["tokens"] += 1
        self.assertFalse(track.batch_allowed(book, 3))

    def test_file_lock(self):
        code = ("import sys, toolkit_loader; from pathlib import Path; from task_lock import task_lock\n"
                "try:\n with task_lock(Path(sys.argv[1])): sys.exit(1)\nexcept ValueError: sys.exit(0)")
        with track.task_lock(self.root):
            subprocess.run([sys.executable, "-B", "-c", code, str(self.root)],
                           cwd=Path(__file__).resolve().parent, check=True)


class Captured(Exception):
    pass


class Replay:
    """Stop at the first originally unsent request, including a format repair."""
    carried = False

    def __init__(self, historical):
        self.historical = historical
        self.consumed = []
        self.observation = None

    def unit(self, name):
        return self.consumed

    def call(self, name, model, messages, cap, *, unit, until, review, slot):
        wire = budget.serialize(model, messages, cap)
        row = self.historical.get(name)
        if row:
            if row["request_sha256"] != tx.sha(wire) or row["unit"] != unit:
                raise tx.Halt("replay_identity")
            self.consumed.append(row)
            return row
        left = track.UNIT_LIMIT - tx.totals(self.consumed)["reserved_or_used"]
        needed = len(wire.encode()) + 512 + cap
        if not review or needed <= left:
            raise tx.Halt("wrong_block")
        plan = track.allocate(model, messages, cap, review, left, track.AUTHOR_CAP)
        self.observation = dict(unit=unit, model=model, step=name, available=left, old_reserved=needed,
                                input_reserved=plan.prompt, output=plan.cap, reserved=plan.reserved,
                                headroom=left-plan.reserved, permitted=plan.reserved <= left)
        raise Captured()


class TrackReplay:
    """Rebuild and authenticate original author/exit wires without dispatch."""
    carried = False

    def __init__(self, calls):
        self.calls = calls
        self.seen = {}
        self.blocked = {}

    def unit(self, unit):
        return [self.calls[k] for k in self.seen if self.calls[k]["unit"] == unit]

    def call(self, name, model, messages, cap, *, unit, until, review, slot):
        row = self.calls.get(name)
        if name == "trackb_2_2_1_exit_step1":
            # The validation text on this historical repair predates v4.0.2.
            # Rebuild its wire only. The current validator still judges the reply.
            prior = messages[-1]["content"].replace("verdict must be one of: pass, issues_found, inconclusive.",
                                                    "Return the standard review verdict and its basis.")
            messages = [*messages[:-1], dict(messages[-1], content=prior)]
        wire = budget.serialize(model, messages, row["output_limit"] if row else cap)
        if not row:
            self.blocked[unit] = (wire, review, cap)
            raise tx.UnitLimit("unit_budget")
        if (name in self.seen or row["unit"] != unit or row["model"] != model or
                row["request_sha256"] != tx.sha(wire) or row["input_reserved"] != budget.prompt_bound(wire)):
            raise tx.Halt("request_drift " + name)
        self.seen[name] = wire
        return row


def replay_track(cases):
    from run_exit_v4_probe import SNAPSHOTS
    if release.snapshot_digest(track.RUN) != dict(SNAPSHOTS)[track.RUN]:
        raise tx.Halt("Track B snapshot changed")
    def load(group):
        return {p.stem: release.p2.checked(p)[0] for p in sorted((track.RUN / group).glob("*.json"))}
    book = TrackReplay(load("calls"))
    records = load("records")
    core = []
    with patch.object(release.p2, "route", side_effect=route), patch.object(tx, "post", side_effect=AssertionError):
        for unit, row in records.items():
            _, m, i = track.SCHEDULE[unit]
            case, packet = cases[i]
            with ExitStack() as stack:
                if unit in ("trackb_3_8", "trackb_4_9"):
                    # Reconstruct prior inputs from the sealed preflights. Check the same drafts
                    # independently with the current rules in check_benchmark_replays.py.
                    prior = []
                    for f in row["preflights"]:
                        errors = [f"Tier A {a['rule']} in final.md at line(s) {a['lines']}." for a in f["findings"]]
                        prior.append(dict(ok=not f["blocked"], errors=errors, preflight=dict(
                            mode="enforce", rule_version=release.RULE_VERSION, tier_a_count=f["count"],
                            tier_a=f["findings"], blocked=f["blocked"])))
                    stack.enter_context(patch.object(release.workflow, "check_draft", side_effect=prior))
                result = release.author(book, unit, release.MODELS[m], "V4", case, packet,
                                        budget.writer_prompt(case["language"]), i < 4)
            if i < 4:
                core.append((result, track.shadow(case, result)))
    if set(book.seen) != set(book.calls):
        raise tx.Halt("incomplete_track_reconstruction")
    return book, core


def verify_v42(cases, calls):
    guard = release.reasoning_guard
    book, core = replay_track(cases)
    systems = [*release.systems().values(), release.p0.JUDGE, budget.build_review_messages({})[0]["content"]]
    lookup = {tx.sha(text): text for text in systems}
    historical = {}
    for key, row in calls.items():
        first, *rest = row["messages"]
        messages = [dict(role="system", content=lookup[first["sha256"]]), *rest]
        historical[key] = budget.serialize(row["model"], messages, row["output_limit"])
    for label, rows, wires, expected, unknown in (("release", calls, historical, 332, 396823),
                                                  ("track", book.calls, book.seen, 69, 39005)):
        margins = []
        held = 0
        for name, wire in wires.items():
            row = rows[name]
            if tx.sha(wire) != row["request_sha256"]:
                raise tx.Halt("request_drift " + name)
            prompt = (row.get("usage") or {}).get("prompt_tokens")
            if prompt is None:
                if row["billing"] != "unknown_billing" or tx.charge(row) != row["reserved"]:
                    raise tx.Halt("unknown_billing_drift")
                held += row["reserved"]
                continue
            bound = guard.calibrated_prompt_tokens(tx.strict(wire))
            if row["billing"] != "known" or type(prompt) is not int or prompt <= 0 or 5 * bound < 6 * prompt:
                raise tx.Halt("insufficient_production_margin " + name)
            margins.append(bound / prompt - 1)
        if len(margins) != expected or held != unknown:
            raise tx.Halt("production_denominator")
        print(f"{label}: {len(margins)} measured, 0 underestimates, min margin {min(margins):.4%}, held={held}")

    gaps = {"trackb_0_9": 10852, "trackb_3_9": 8267, "trackb_4_9": 6257}
    if book.blocked.keys() != gaps.keys():
        raise tx.Halt("missing_revision")
    for unit, (wire, review, cap) in book.blocked.items():
        body = tx.strict(wire)
        model = body["model"]
        left = track.UNIT_LIMIT - tx.totals(book.unit(unit))["reserved_or_used"]
        # Track B counted the serialized output field as input. Keep that measured
        # overhead separate from the current prompt_frame estimate.
        overhead = budget.prompt_bound(wire) - guard.calibrated_prompt_tokens(body)
        def diagnose(delta):
            return guard.check_revision_budget(
                guard.TokenBudget(left), model, None if review else body, body if review else None,
                write_cap=0 if review else cap + delta,
                exit_floor=guard.EXIT_MIN_OUTPUT[model] + delta if review else 0,
                prompt_reservation="calibrated")
        old, now = diagnose(overhead), diagnose(0)
        if (old["round_shortfall"] != gaps[unit] or old["status"] != now["status"] or
                now["status"] != ("exit_shortfall" if review else "write_shortfall")):
            raise tx.Halt("headroom_drift")
        print(unit, old["status"], "historical", old["round_shortfall"], "current", now["round_shortfall"])

    score = (sum(r["delivered"] for r, _ in core), round(sum(r["APS"] for r, _ in core) / 20, 6),
             round(sum(s for _, s in core) / 20, 6))
    if len(core) != 20 or score != (20, 0.932292, 0.969792):
        raise tx.Halt("counterfactual_drift")
    print("Counterfactual core delivered/20, APS, shadow APS:", score)


def historical(*, v42):
    cases, calls, records, pools = budget.inherited()
    print(tx.canonical(pools), flush=True)
    if v42:
        verify_v42(cases, calls)
    result = budget.calibration(calls)
    print(tx.canonical(result), flush=True)
    gaps = {"unit_0_5_0": 33142, "unit_3_8_0": 14053, "unit_3_9_0": 18993, "unit_4_9_0": 19895}
    blocks = {key for key, row in records.items() if row.get("method") == "V4" and row.get("error") == "unit_budget"}
    if blocks != gaps.keys():
        raise tx.Halt("block_denominator")
    with patch.object(release.p2, "route", side_effect=route), \
            patch.object(tx, "post", side_effect=AssertionError("offline")):
        for key in sorted(blocks):
            old = records[key]
            case, packet = cases[int(key.split("_")[2])]
            replay = Replay(calls)
            try:
                release.author(replay, key, old["model"], "V4", case, packet, release.p2.p2_prompt(), old["core"])
            except Captured:
                pass
            obs = replay.observation
            if not obs or obs["old_reserved"] - obs["available"] != gaps[key] or not obs["permitted"]:
                raise tx.Halt("replay_mismatch")
            print(tx.canonical(obs), flush=True)
    return result


if __name__ == "__main__":
    if sys.argv[1:] == ["--historical"]:
        offline()
        v42 = supports_v42()
        with frozen_p2_inputs():
            budget.require_measured(historical(v42=v42))
    else:
        unittest.main(verbosity=2, failfast=True)
