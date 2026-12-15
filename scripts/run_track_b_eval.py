"""Paired Track B evaluation. No judge, discovery, automatic retry or baseline dispatch."""
from __future__ import annotations

import toolkit_loader  # Resolve the tested checkout before any runtime imports.
import argparse
from contextlib import contextmanager
import http.client
import os
from pathlib import Path
import re
import sys
import tempfile
import time

import benchmark_transport as tx
from benchmark_transport import Halt, UnitLimit, canonical, read, save, sha, totals
from benchmark_shadow import assess_shadow, SHADOW_SCORER_VERSION
import run_release_slice as release
from task_lock import task_lock
from track_b_budget import (AUTHOR_CAP, BATCH3_MIN, EXIT_MIN, V3_SHA256, allocate,
                            calibration, inherited, require_measured, serialize, writer_prompt)

RUN = release.p0.EVAL / "runs/v4-1-track-b"
SUMMARY = release.p0.EVAL / "v4_1_track_b_summary.json"
KEYFILE = release.p0.ROOT.parent / ".research-toolkit-eval.env"
# Preserve the release model indices, including Astra=3 and LongCat=4.
BATCHES = {1: (8, 9), 2: (0, 1, 2, 3), 3: (4, 5, 6, 7)}
SCHEDULE = {f"trackb_{m}_{i}": (batch, m, i) for batch, cases in BATCHES.items()
            for m in range(len(release.MODELS)) for i in cases}
UNIT_LIMIT = tx.LIMITS["unit_tokens"]


def protocol():
    return dict(version="v4.1-track-b", prior=V3_SHA256, packets=release.PACKETS, models=release.MODELS,
                schedule=SCHEDULE, limits=dict(unit=UNIT_LIMIT, author=AUTHOR_CAP, judge=0, last_batch=BATCH3_MIN),
                prompts={lang: sha(writer_prompt(lang)) for lang in ("en", "zh")}, floors=EXIT_MIN,
                shadow=SHADOW_SCORER_VERSION, implementation={name: sha(Path(__file__).with_name(name).read_text(
                    encoding="utf-8")) for name in ("track_b_budget.py", "run_track_b_eval.py", "benchmark_shadow.py")})


@contextmanager
def credentials():
    """Parse only the named variables. Never execute the file or use inherited credentials."""
    names = {prefix + suffix for prefix, _, _ in tx.PROVIDERS.values() for suffix in ("_API_KEY", "_BASE_URL")}
    values = {}
    for raw in KEYFILE.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = raw.strip().removeprefix("export ").partition("=")
        key, value = key.strip(), value.strip()
        if sep and key in names:
            if key in values:
                raise Halt("duplicate_configuration")
            if value[:1] in ('"', "'") and value.endswith(value[0]):
                value = value[1:-1]
            if not value or any(c.isspace() for c in value):
                raise Halt("invalid_configuration")
            values[key] = value
    if values.keys() != names:
        raise Halt("incomplete_configuration")
    previous = {k: os.environ.get(k) for k in names}
    try:
        os.environ.update(values)
        for model in release.MODELS:
            release.p2.route(model)
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def balance(prior, rows):
    rows = list(rows)
    spent = totals(rows)
    author = dict(spent, remaining=AUTHOR_CAP - spent["reserved_or_used"],
                  reservation_exceeded=sum(row.get("error") == "reservation_exceeded" for row in rows),
                  reserved_unknown=spent["reserved_or_used"] - spent["known_tokens"])
    cumulative = {k: prior["author"][k] + author[k] for k in ("known_tokens", "reserved_unknown", "reserved_or_used")}
    cumulative["remaining"] = tx.LIMITS["author"] - cumulative["reserved_or_used"]
    return dict(new_author=author, new_judge=dict(attempts=0, tokens=0), author=cumulative, judge=prior["judge"])


def fatal_error(row):
    if row.get("http") == 400:
        return "bad_request"
    if row.get("error") in ("model_mismatch", "unsafe_response", "reservation_exceeded",
                            "authentication", "forbidden", "not_found"):
        return row["error"]
    return None


class TrackBook(tx.Ledger):
    """One local writer. A persisted interrupted attempt is permanently charged, never retried."""

    # The baseline's unfinished release unit is not a candidate unit.
    carried = False

    def __init__(self, root, prior, historical, spec):
        super().__init__(root, sha(canonical(spec)))
        self.prior = prior
        self.seen = {r["request_sha256"] for r in historical.values()}
        self.status = root / "status.json"
        self.records = {}
        self.stop_reason = None
        if self.status.exists():
            state, _ = release.p2.checked(self.status)
            if state["protocol"] != self.fingerprint:
                raise Halt("protocol_drift")
            if state.get("halt"):
                raise Halt(state["halt"])
            self.stop_reason = state.get("stop")
            for name, marker in state["calls"].items():
                row = self.rows.get(name)
                if not row or marker not in (row["record_sha256"], "pending:" + row["request_sha256"]):
                    raise Halt("lost_call")
            for unit, checksum in state["records"].items():
                if unit not in SCHEDULE:
                    raise Halt("record_binding")
                data, actual = release.p2.checked(root / "records" / (unit + ".json"))
                if checksum != actual:
                    raise Halt("record_drift")
                self.records[unit] = data
            # An atomic record write may precede its status update by one crash.
            for path in (root / "records").glob("*.json"):
                if path.stem not in self.records:
                    if path.stem not in SCHEDULE or not self.unit(path.stem):
                        raise Halt("orphan_record")
                    self.records[path.stem] = release.p2.checked(path)[0]
        elif self.rows or (root / "records").exists():
            raise Halt("missing_checkpoint")
        for row in self.rows.values():
            unit = row["unit"]
            if (unit not in SCHEDULE or row["model"] != release.MODELS[SCHEDULE[unit][1]]
                    or row["pool"] != "author" or not row["id"].startswith(unit + "_")
                    or row["request_sha256"] in self.seen):
                raise Halt("call_binding")
            self.seen.add(row["request_sha256"])
            if fatal_error(row):
                raise Halt(fatal_error(row))
        for unit, data in self.records.items():
            if (data["model"] != release.MODELS[SCHEDULE[unit][1]] or data["method"] != "V4-TrackB"
                    or any(data[k] != v for k, v in totals(self.unit(unit)).items())):
                raise Halt("unit_ledger_drift")
        if any(totals(self.unit(key))["reserved_or_used"] > UNIT_LIMIT for key in SCHEDULE):
            raise Halt("unit_overspend")
        if self.remaining < 0 or prior["author"]["remaining"] - AUTHOR_CAP < 200000:
            raise Halt("author_overspend")

    @property
    def remaining(self):
        return AUTHOR_CAP - totals(self.rows.values())["reserved_or_used"]

    def checkpoint(self, halt=None):
        calls = {k: ("pending:" + v["request_sha256"] if v["error"] == "interrupted" else v["record_sha256"])
                 for k, v in self.rows.items()}
        self.persist(self.status, dict(protocol=self.fingerprint, calls=calls, halt=halt, stop=self.stop_reason,
                                      records={k: sha(canonical(v)) for k, v in self.records.items()},
                                      budget=balance(self.prior, self.rows.values())))

    def record(self, unit, data):
        path = self.root / "records" / (unit + ".json")
        if path.exists():
            if release.p2.checked(path)[0] != data:
                raise Halt("record_drift")
        else:
            self.persist(path, dict(data))
        self.records[unit] = data
        self.checkpoint()

    def call(self, name, model, messages, cap, *, unit=None, until=None, review=False, slot=None):
        if (unit not in SCHEDULE or model != release.MODELS[SCHEDULE[unit][1]]
                or not re.fullmatch(unit + (r"_[01]_exit(?:_step1)?" if review else r"_[01]_write"), name)
                or messages[0].get("content") == release.p0.JUDGE):
            raise Halt("unauthorized_request")
        if name in self.rows:
            row = self.rows[name]
            if (row["unit"] != unit or row["slot"] != slot or row["output_limit"] > cap
                    or sha(serialize(model, messages, row["output_limit"])) != row["request_sha256"]):
                raise Halt("request_drift")
            return row
        if self.stop_reason or unit in self.records:
            raise Halt("closed_dispatch")
        used = totals(self.unit(unit))
        if used["unknown_billing"] or used["attempts"] >= tx.LIMITS["unit_steps"]:
            raise UnitLimit("unit_unavailable")
        try:
            plan = allocate(model, messages, cap, review, UNIT_LIMIT - used["reserved_or_used"], self.remaining)
        except Halt as exc:
            if str(exc) != "author_budget":
                raise
            self.stop_reason = "author_budget"
            raise UnitLimit(self.stop_reason) from None
        request_id = sha(plan.wire)
        if request_id in self.seen:
            raise Halt("duplicate_request")
        if until is None or time.time() >= until:
            raise UnitLimit("timeout")
        url, _ = release.p2.route(model)
        path = self.root / "calls" / (name + ".json")
        if path.exists():
            raise Halt("unexpected_call")
        row = dict(id=name, unit=unit, model=model, slot=slot, pool="author", protocol=self.fingerprint,
                   request_sha256=request_id, endpoint=url[8:], output_limit=plan.cap, input_reserved=plan.prompt,
                   wire_bytes=len(plan.wire.encode()), reserved=plan.reserved, started=time.time(),
                   tokens=None, billing="unknown_billing", error="interrupted")
        self.persist(path, row)
        self.seen.add(request_id)
        self.rows[name] = row
        self.checkpoint()
        result = self.dispatch(row, plan.wire, until, review)
        self.persist(path, result)
        self.rows[name] = result
        failure = fatal_error(result)
        self.checkpoint(halt=failure)
        if failure:
            raise Halt(failure)
        return result

    @staticmethod
    def dispatch(row, wire, until, review):
        model = row["model"]
        profile = release.p2.OPENAI_PROFILE if model == release.ASTRA else model
        result = dict(row)
        start = time.monotonic()
        try:
            timeout = until - time.time()
            with tx.deadline(timeout):
                status, raw = tx.post(profile, wire.encode(), timeout)
            result.update(http=status, error=None if status == 200 else tx.HTTP_ERRORS.get(status, "http_error"))
            result.update(tx.parse_reply(status, raw, model, review))
            if status in (408, 503) or status >= 500:
                result["billing"] = "unknown_billing"
            if result.get("actual_model") not in (None, model):
                result["error"] = "model_mismatch"
        except Halt:
            result.update(error="unsafe_response")
        except TimeoutError:
            result.update(error="timeout")
        except (OSError, http.client.HTTPException):
            result.update(error="disconnected")
        except (TypeError, ValueError, OverflowError, RecursionError):
            result["error"] = result.get("error") or "invalid_response"
        result["seconds"] = round(time.monotonic() - start, 6)
        if result.get("tokens") is not None:
            prompt, output, _ = release.reasoning_guard.counts(result["usage"])
            if (prompt is None or prompt > row["input_reserved"] or output > row["output_limit"]
                    or result["tokens"] > row["reserved"]):
                result["error"] = "reservation_exceeded"
        return result


def batch_allowed(book, batch):
    if batch not in BATCHES or any(index < batch and name not in book.records
                                   for name, (index, _, _) in SCHEDULE.items()):
        raise Halt("batch_order")
    if batch == 3:
        used = totals(r for r in book.rows.values() if SCHEDULE[r["unit"]][0] < 3)
        if AUTHOR_CAP - used["reserved_or_used"] < BATCH3_MIN:
            book.stop_reason = "below_batch3_minimum"
    return not book.stop_reason


def run_batch(book, cases, batch, maximum):
    if not 1 <= maximum <= 10:
        raise Halt("invalid_batch")
    new = 0
    if batch_allowed(book, batch):
        book.checkpoint()
        for unit, (index, m, i) in SCHEDULE.items():
            if index != batch or unit in book.records:
                continue
            case, packet = cases[i]
            model = release.MODELS[m]
            # Keep the exact release author, preflight, exit, correction,
            # sealing and assessment paths. Only the prompt and ledger differ.
            data = release.author(book, unit, model, "V4", case, packet, writer_prompt(case["language"]), i < 4)
            if book.stop_reason and not book.unit(unit):
                break
            data["method"] = "V4-TrackB"
            data["shadow_APS"] = shadow(case, data)
            book.record(unit, data)
            new += 1
            print(canonical(dict(unit=unit, delivered=data["delivered"], error=data["error"],
                                 used=data["reserved_or_used"], remaining=book.remaining)), flush=True)
            if new >= maximum or book.stop_reason or not book.remaining:
                break
    if not book.remaining:
        book.stop_reason = "author_budget"
    elif batch == 2 and not book.stop_reason and all(
            k in book.records for k, (b, _, _) in SCHEDULE.items() if b < 3):
        # Persist the decision at settlement so a below-threshold run can
        # be summarized without opening another live session.
        batch_allowed(book, 3)
    book.checkpoint()
    return dict(batch=batch, new=new, completed=len(book.records), remaining=book.remaining, stop=book.stop_reason)


def shadow(case, data):
    if not data["core"]:
        return None
    return assess_shadow(case, data["report"], data["delivered"])["APS"]


def metrics(units, calls):
    from collections import Counter
    from math import ceil
    from statistics import mean, median
    attempted = sorted(u["seconds"] for u in units if u["seconds"] is not None)
    core = [u for u in units if u["core"]]
    errors = Counter(u["error"] for u in units if not u["delivered"])
    if any(not isinstance(k, str) or not re.fullmatch("[a-z_]{1,48}", k) for k in errors):
        raise Halt("unrecognized_error_category")
    reviews = [row for row in calls if row["slot"] is not None]

    def usage(rows):
        stats = release.p2.unit_usage(rows)
        return {k: stats[k] for k in ("attempts", "known_tokens", "reserved_or_used", "unknown_billing",
                                      "prompt_tokens", "reasoning_tokens", "reasoning_reporting_calls")}

    def score(field):
        return mean(mean(u[field] for u in core if u["case"] == case)
                    for case in sorted({u["case"] for u in core})) if core else None

    return dict(planned=len(units), delivered=sum(u["delivered"] for u in units), failures=dict(errors),
                core=len(core), APS=score("APS"), shadow_APS=score("shadow_APS"),
                mechanical_fatal=sum(bool(u["fatal"]) for u in core if u["delivered"]) if core else None,
                P50_sec=median(attempted) if attempted else None,
                P95_sec=attempted[ceil(.95 * len(attempted)) - 1] if attempted else None,
                usage=usage(calls), review_usage=usage(reviews))


def summary(book, history, cases, calibration_result):
    """Allow-list aggregates only. Full reports and raw responses stay in private storage."""
    old_calls, old_units = history
    groups = {}
    for label, batch in (("long", 1), ("core", 2), ("other", 3), ("all", None)):
        ids = [key for key, (b, _, _) in SCHEDULE.items() if key in book.records and batch in (b, None)]
        if not ids:
            continue
        group = groups[label] = {}
        now = [book.records[key] for key in ids]
        current_calls = [r for r in book.rows.values() if r["unit"] in ids]
        group["V4-TrackB"] = metrics(now, current_calls)
        for method_index, method in enumerate(release.METHODS):
            paired, selected = [], set()
            for key in ids:
                _, m, i = SCHEDULE[key]
                source_id = f"unit_{m}_{i}_{method_index}"
                row = old_units[source_id]
                case = cases[i][0]
                if (row["model"], row["case"], row["method"]) != (release.MODELS[m], case["case_id"], method):
                    raise Halt("paired_identity")
                selected.add(source_id)
                paired.append({**row, "shadow_APS": shadow(case, row)})
            previous_calls = [r for r in old_calls.values() if r["unit"] in selected]
            group[method] = metrics(paired, previous_calls)
            if method == "V4":
                group["by_model"] = {
                    model: {label: metrics([u for u in units if u["model"] == model],
                                           [r for r in calls if r["model"] == model])
                            for label, units, calls in (("V4", paired, previous_calls), ("V4-TrackB", now, current_calls))}
                    for model in release.MODELS if any(u["model"] == model for u in now)}
                group["lost_deliveries"] = sum(old["delivered"] and not new["delivered"]
                                               for old, new in zip(paired, now))
                group["new_deliveries"] = sum(new["delivered"] and not old["delivered"]
                                              for old, new in zip(paired, now))
    core = groups.get("core", {})
    gates = None
    if core and core["V4"]["planned"] == 20:
        a, b = core["V4"], core["V4-TrackB"]
        gates = dict(retained=core["lost_deliveries"] == 0, APS=b["APS"] >= a["APS"],
                     shadow_APS=b["shadow_APS"] >= a["shadow_APS"], mechanical_fatal=b["mechanical_fatal"] == 0)
    if book.stop_reason not in (None, "author_budget", "below_batch3_minimum"):
        raise Halt("invalid_stop")
    return dict(version="v4.1-track-b", baseline="91a617eb14a34e9d838753f30cdcf7e4c3e7e205",
                models=release.MODELS, scorer=SHADOW_SCORER_VERSION, unit_limit=UNIT_LIMIT,
                author_cap=AUTHOR_CAP, judge_cap=0, calibration=calibration_result,
                completed=len(book.records), stop=book.stop_reason, groups=groups, core_checks=gates,
                budget=balance(book.prior, book.rows.values()))


@contextmanager
def workspace():
    if RUN.resolve() != RUN or any(p.is_symlink() for p in RUN.rglob("*")):
        raise Halt("unsafe_run_path")
    RUN.mkdir(parents=True, exist_ok=True)
    with task_lock(RUN):
        previous = tempfile.tempdir
        try:
            tempfile.tempdir = str(RUN)
            yield
        finally:
            tempfile.tempdir = previous


def execute(args):
    if args.live:
        if args.batch not in BATCHES or not 1 <= args.max_new_units <= 10:
            raise Halt("invalid_batch")
        release.p2.source_commit()
    if release.p0.git("ls-files", "evals/runs").strip():
        raise Halt("tracked_run_files")
    release.p0.git("check-ignore", "-q", "evals/runs/v4-1-track-b/status.json")
    cases, old_calls, old_units, prior = inherited()
    result = calibration(old_calls)
    if args.live:
        require_measured(result)
    with workspace():
        book = TrackBook(RUN, prior, old_calls, protocol())
        if args.live:
            if batch_allowed(book, args.batch) and any(
                    key not in book.records and entry[0] == args.batch for key, entry in SCHEDULE.items()):
                with credentials():
                    return run_batch(book, cases, args.batch, args.max_new_units)
            return run_batch(book, cases, args.batch, args.max_new_units)
        report = summary(book, (old_calls, old_units), cases, result)
        if args.summarize:
            if (len(book.records) != len(SCHEDULE) and not book.stop_reason) or SUMMARY.is_symlink():
                raise Halt("incomplete_run")
            if SUMMARY.exists() and canonical(read(SUMMARY)) != canonical(report):
                raise Halt("summary_exists")
            save(SUMMARY, report)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--summarize", action="store_true")
    parser.add_argument("--batch", type=int, choices=tuple(BATCHES))
    parser.add_argument("--max-new-units", type=int, default=10)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(canonical(execute(args)), flush=True)
    except Halt as exc:
        reason = str(exc)
        print("HALT", reason if re.fullmatch("[a-z0-9_]{1,48}", reason) else "invalid_state", file=sys.stderr)
        return 1
    except Exception as exc:
        # Never echo exceptions from credential parsing, transport or private receipts.
        print("HALT", type(exc).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
