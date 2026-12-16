"""One serial v4.2 validation. Only --live may open credentials. No resume or retries of uncertain calls."""
from __future__ import annotations

import argparse
from collections import Counter
import re
import sys
import tempfile
import time

from toolkit_loader import EVALS_ROOT
import benchmark_transport as tx
from benchmark_transport import Halt
from eval_controls import supports_v42
import host_review
import reasoning_guard as rg
import research_guidance
from review_runner import build_review_messages
import run_exit_v4_probe as probe
import run_release_slice as release
import run_track_b_eval as track
import standard_review
from task_lock import task_lock
from track_b_budget import serialize
import verify_draft

RUN = EVALS_ROOT / "evals/runs/v4-2-0-surgical"
SUMMARY = EVALS_ROOT / "evals/v4_2_0_surgical_summary.json"
BASE = "9d33e62b1d3db621f596b8deab73d5ad17981081"
V4B = "aae5ca10365e14363ec69869fd2a271f25c4380425a06ef7a916589a714ac3e5"
PRIOR_SUMMARY = "ac08244cf968180171cf4358480e0d8d27d74e7a7cfd6f112ad8e692921844f0"
AUTHOR_CAP, JUDGE_CAP, UNIT_LIMIT = 240_000, 0, 120_000
METRIC, RETAIL = "metric_polarity_audit_zh", "instant_retail_warehouses_zh"
SCHEDULE = {"v42_3_1": ("gpt-6.3-astra", 1), "v42_0_1": ("deepseek-v4-pro", 1),
            "v42_2_1": ("glm-5.4", 1), "v42_4_9": ("LongCat-2.5", 9)}
CORE = tuple(SCHEDULE)[:3]


def inputs():
    if (release.snapshot_digest(probe.RUN) != V4B or
            tx.sha(probe.SUMMARY.read_text(encoding="utf-8")) != PRIOR_SUMMARY):
        raise Halt("history_drift")
    prior, *_ = probe.inputs()  # Authenticates Track B, release slices and the original exit probe.
    rows = [release.p2.checked(probe.RUN / (unit + ".json"))[0] for unit, _ in probe.SAMPLES]
    budget = probe.balance(prior, rows)
    if (budget != tx.read(probe.SUMMARY)["budget"] or budget["author"]["remaining"] != 417889
            or budget["judge"]["remaining"] != 29012):
        raise Halt("budget_drift")
    cases = release.inputs()[1]
    previous = {}
    for unit, (model, index) in SCHEDULE.items():
        case = cases[index][0]
        old, _ = release.p2.checked(track.RUN / "records" / (unit.replace("v42", "trackb") + ".json"))
        if (old["model"] != model or old["case"] != case["case_id"] or case["language"] != "zh"
                or old["case"] != (METRIC if unit in CORE else RETAIL)):
            raise Halt("case_drift")
        previous[unit] = dict(APS=old["APS"], shadow_APS=track.shadow(case, old), delivered=old["delivered"],
                              known_tokens=old["known_tokens"], mix=old.get("anchors", {}).get("mix"))
    if sum(previous[k]["shadow_APS"] for k in CORE) != 3 * .875:
        raise Halt("baseline_drift")
    return {p: budget[p] for p in ("author", "judge")}, cases, previous


def writer():
    return release.p0.COMMON + "\n\n" + research_guidance.writer_guidance("zh")["prompt"]


def allocation(body, cap, review, available):
    model = body["model"]
    limit = min(available, rg.PROVIDERS[model].context_limit)
    prompt = rg.calibrated_prompt_tokens(body)
    floor = rg.EXIT_MIN_OUTPUT[model] if review else cap
    try:
        ticket = rg.TokenBudget(limit).reserve(prompt, cap, min_output=floor)
    except rg.BudgetError:
        raise Halt("insufficient_budget") from None
    wire = serialize(model, body["messages"], ticket.max_output)
    if (not floor <= ticket.max_output <= cap or ticket.tokens > limit or
            ticket.tokens != rg.calibrated_prompt_tokens(tx.strict(wire)) + ticket.max_output):
        raise Halt("reservation_drift")
    return wire, prompt, ticket.max_output


def verdict(row):
    if row["error"]:
        return "failed"
    try:
        value = tx.strict(tx.content(row)).get("verdict")
    except (ValueError, KeyError, TypeError, AttributeError):
        return "invalid"
    return value if value in ("pass", "issues_found", "inconclusive") else "invalid"


def adjudicate(path, pre):
    # Never transmit another request after a finding without a local assessment.
    # Only the private file contains the evidence, never stdout or the public summary.
    tx.save(path, pre)
    print("Paused for local preflight audit", path.stem, flush=True)
    if not sys.stdin.isatty() or sys.stdin.readline().strip() != "confirmed_defect":
        raise Halt("preflight_not_confirmed")


class Book(tx.Ledger):
    carried = False
    prompt_reservation = "calibrated"

    def __init__(self, prior, previous):
        super().__init__(RUN, BASE)
        if self.rows or (RUN / "status.json").exists():
            raise Halt("already_attempted")
        self.prior, self.previous = prior, previous
        self.units = {}
        self.stop = None
        self.exit_body = None

    def budget(self):
        result = track.balance(self.prior, self.rows.values())
        new = result["new_author"]
        new["remaining"] = AUTHOR_CAP - new["reserved_or_used"]
        return result

    def checkpoint(self):
        tx.save(RUN / "status.json", dict(budget=self.budget(), halt=self.stop, units=self.units,
                                         calls={k: v["record_sha256"] for k, v in self.rows.items()}))

    def observe_preflight(self, name, pre, home, task):
        if pre["rule_version"] != "p2-v2" or pre["mode"] != "enforce":
            raise Halt("preflight_drift")
        if len(pre["tier_a"]) < pre["tier_a_count"]:
            root = home / task
            full = verify_draft.verify_draft((root / "final.md").read_text(encoding="utf-8"),
                                             root=root, artifact="final.md", mode="enforce")
            pre = dict(pre, tier_a=full["tier_a"])
        rules = Counter(f["rule"] for f in pre["tier_a"])
        if any(not re.fullmatch("[a-z_]+", key) for key in rules) or pre["tier_a_count"] != sum(rules.values()):
            raise Halt("incomplete_preflight")
        item = dict(blocked=pre["blocked"], rules=dict(rules), confirmed=False)
        self.units[self.active]["preflight"].append(item)
        if not pre["blocked"]:
            return
        self.checkpoint()
        adjudicate(RUN / "preflights" / (name + ".json"), pre)
        item["confirmed"] = True
        if name.endswith("_0_exit"):
            # Estimate a future exit using the original material and draft. Prepare
            # a local assignment only. A blocked draft is never sent for review.
            release.workflow.status(home, task, view="summary")
            pending = release.workflow.review(home, task, [], include_assignment=True)
            job, = pending["assignments"]
            request = host_review.expand_assignment(pending, job)
            self.exit_body = dict(model=SCHEDULE[self.active][0], messages=build_review_messages(request))

    def call(self, name, model, messages, cap, *, unit, until, review, slot):
        if (self.stop or unit != self.active or unit not in SCHEDULE or model != SCHEDULE[unit][0]
                or cap != release.p0.CAPS["exit" if review else "author"]
                or not re.fullmatch(unit + (r"_[01]_exit(?:_step1)?" if review else r"_[01]_write"), name)
                or name in self.rows or bool(slot) != review or messages[0]["content"] == release.p0.JUDGE
                or (not review and messages[0]["content"] != writer())):
            raise Halt("unauthorized_request")
        spent = tx.totals(self.unit(unit))
        budget = self.budget()
        if (spent["attempts"] >= 6 or budget["new_author"]["unknown_billing"]
                or budget["new_author"]["reservation_exceeded"] or budget["new_judge"]["attempts"]):
            raise Halt("closed_dispatch")
        available = min(UNIT_LIMIT - spent["reserved_or_used"], budget["new_author"]["remaining"],
                        budget["author"]["remaining"] - 177889)
        body = dict(model=model, messages=messages)
        if name.endswith("_0_exit"):
            self.exit_body = body
        if name.endswith("_1_write"):
            if not self.exit_body:
                raise Halt("missing_exit_estimate")
            plan = rg.check_revision_budget(rg.TokenBudget(available), model, body, self.exit_body,
                                            write_cap=cap, prompt_reservation="calibrated")
            self.units[unit]["revision"] = plan
            self.checkpoint()
            if not plan["can_finish_round"]:
                raise tx.UnitLimit(plan["status"])
        wire, prompt, output = allocation(body, cap, review, available)
        path = RUN / "calls" / (name + ".json")
        digest = tx.sha(wire)
        if path.exists() or any(r["request_sha256"] == digest for r in self.rows.values()):
            raise Halt("duplicate_request")
        if until is None or time.time() >= until:
            raise Halt("timeout")
        row = dict(id=name, model=model, unit=unit, pool="author", protocol=BASE, request_sha256=digest,
                   input_reserved=prompt, output_limit=output, reserved=prompt + output, started=time.time(),
                   tokens=None, billing="unknown_billing", error="interrupted")
        self.persist(path, row)
        self.rows[name] = row
        self.checkpoint()
        print(name, "reserved", row["reserved"], flush=True)
        result = track.TrackBook.dispatch(row, wire, until, review)
        # Check reported components even when the total is missing or inconsistent.
        actual_in, actual_out, _ = rg.counts(result.get("usage") or {})
        if (actual_in is not None and actual_in > prompt) or (actual_out is not None and actual_out > output):
            result["error"] = "reservation_exceeded"
        self.persist(path, result)
        self.rows[name] = result
        if review:
            self.units[unit]["reviews"].append(verdict(result))
        reason = track.fatal_error(result) or result["error"]
        if result["billing"] != "known" and not reason:
            reason = "unknown_billing"
        if not reason and result.get("actual_model") != model:
            reason = "model_mismatch"
        self.stop = reason
        self.checkpoint()
        print(name, reason or "settled", tx.charge(result), flush=True)
        if reason:
            raise Halt(reason)
        return result

    def run(self, cases):
        self.checkpoint()
        for unit, (model, index) in SCHEDULE.items():
            if self.stop or (unit not in CORE and not self.core_passed()):
                raise Halt("core_gate")
            self.active, self.exit_body = unit, None
            case, packet = cases[index]
            item = dict(model=model, case=METRIC if unit in CORE else RETAIL, delivered=False,
                        APS=None, shadow_APS=None, mix=None, mechanical_fatal=None,
                        preflight=[], revision=None, reviews=[])
            self.units[unit] = item
            result = release.author(self, unit, model, "V4", case, packet, writer(), unit in CORE)
            self.persist(RUN / "records" / (unit + ".json"), result)
            item.update(delivered=result["delivered"], APS=result["APS"], shadow_APS=track.shadow(case, result),
                        mechanical_fatal=len(result["fatal"]) if unit in CORE else None,
                        mix=result.get("anchors", {}).get("mix"), seconds=round(result["seconds"] or 0, 3))
            error = result["error"]
            if error and not re.fullmatch("[a-z_]{1,48}", error):
                raise Halt("invalid_workflow_error")
            item["error"] = error
            self.checkpoint()
            print(unit, "delivered", item["delivered"], "shadow", item["shadow_APS"], error or "ok", flush=True)
            if self.stop:
                raise Halt(self.stop)
            if unit in CORE:
                if not item["delivered"] or item["mechanical_fatal"]:
                    raise Halt("core_delivery_or_fatal")
                best_total = sum(u["shadow_APS"] for u in self.units.values()) + 3 - len(self.units)
                if best_total / 3 < .958 or (len(self.units) == 3 and not self.core_passed()):
                    raise Halt("core_shadow_APS")
            elif error and error not in ("write_shortfall", "exit_shortfall", "preflight_blocked", "exit_not_passed"):
                raise Halt("retail_incomplete")

    def core_passed(self):
        if not all(u in self.units and self.units[u]["delivered"] and self.units[u]["mechanical_fatal"] == 0
                   and self.units[u]["preflight"] and all(not p["blocked"] or p["confirmed"]
                       for p in self.units[u]["preflight"]) for u in CORE):
            return False
        mean = sum(self.units[u]["shadow_APS"] for u in CORE) / 3
        return mean > .875 and mean >= .958

    def summary(self):
        budget = self.budget()
        new = budget["new_author"]
        if (new["remaining"] < 0 or budget["author"]["remaining"] < 177889 or
                budget["judge"]["remaining"] != 29012 or new["reservation_exceeded"] or
                new["unknown_billing"] or any(r["pool"] != "author" for r in self.rows.values())):
            self.stop = self.stop or "budget_or_usage"
        units = {}
        for name, row in self.units.items():
            calls = self.unit(name)
            usage = release.p2.unit_usage(calls)
            units[name] = dict(row, usage={k: usage[k] for k in (
                "attempts", "known_tokens", "prompt_tokens", "completion_tokens", "reasoning_tokens",
                "reasoning_reporting_calls", "reserved_or_used", "unknown_billing")},
                reservation_exceeded=sum(r["error"] == "reservation_exceeded" for r in calls))
        scores = [units[k]["shadow_APS"] for k in CORE if k in units and units[k]["shadow_APS"] is not None]
        return dict(toolkit_sha=BASE, rule_version="p2-v2", standard_review=3,
                    limits=dict(author=AUTHOR_CAP, judge=JUDGE_CAP, unit=UNIT_LIMIT), budget=budget,
                    track_b=self.previous, units=units, halt=self.stop,
                    core_shadow_APS=sum(scores) / 3 if len(scores) == 3 else None,
                    passed=not self.stop and self.core_passed() and len(units) == 4)


def execute(live):
    if (not supports_v42() or verify_draft.RULE_VERSION != release.RULE_VERSION or
            standard_review.CURRENT_INSTRUCTION_VERSION != 3):
        raise Halt("runtime_drift")
    if release.p0.git("ls-files", "evals/runs").strip():
        raise Halt("tracked_runs")
    release.p0.git("check-ignore", "-q", "evals/runs/v4-2-0-surgical/status.json")
    prior, cases, previous = inputs()
    plans = {}
    for unit, (model, index) in SCHEDULE.items():
        body = dict(model=model, messages=release.p0.chat(writer(), cases[index][1]))
        _, prompt, output = allocation(body, release.p0.CAPS["author"], False, UNIT_LIMIT)
        plans[unit] = prompt + output
    if not live:
        return dict(prior=prior, track_b=previous, first_reservations=plans)
    if (release.p2.source_commit() != BASE or track.KEYFILE != probe.KEYFILE or
            track.KEYFILE.resolve() != track.KEYFILE or RUN.resolve() != RUN or SUMMARY.exists()
            or SUMMARY.is_symlink()):
        raise Halt("unsafe_workspace")
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    with task_lock(RUN):
        if any(p.name != ".research-toolkit.lock" for p in RUN.iterdir()):
            raise Halt("already_attempted")
        book = Book(prior, previous)
        previous_tmp = tempfile.tempdir
        try:
            tempfile.tempdir = str(RUN)
            with track.credentials():
                book.run(cases)
        except Halt as exc:
            code = str(exc)
            book.stop = code if re.fullmatch(r"[A-Za-z_]{1,48}", code) else "halted"
        except (Exception, KeyboardInterrupt):
            book.stop = "interrupted"
        finally:
            tempfile.tempdir = previous_tmp
        report = book.summary()
        book.checkpoint()
        tx.save(SUMMARY, report)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    try:
        report = execute(args.live)
    except (Exception, KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc, Halt) and re.fullmatch("[a-z_]+", str(exc)) else "validation_failed"
        print("HALT", code)
        return 1
    if not args.live:
        print(tx.canonical(report))
        return 0
    print(tx.canonical(dict(halt=report["halt"], passed=report["passed"], budget=report["budget"])))
    return int(not report["passed"])


if __name__ == "__main__":
    sys.exit(main())
