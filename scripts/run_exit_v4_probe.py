"""Run the negative control with --live. Only --controls can dispatch the remaining two reviews."""
from __future__ import annotations

import toolkit_loader  # Resolve the tested checkout before any runtime imports.
import argparse
from contextlib import contextmanager, ExitStack
from http.client import HTTPException
import os
from pathlib import Path
import re
import tempfile
import time

import benchmark_transport as tx
from benchmark_transport import Halt, canonical, guard, sha
import host_review
import reasoning_guard as rg
import research_workflow as workflow
from review_runner import build_review_messages
import run_release_slice as release
import standard_review
from task_lock import task_lock
from task_storage import parse_json_object

PREVIOUS = release.p0.EVAL / "runs/v4-1-exit-v4-probe"
RUN = release.p0.EVAL / "runs/v4-1-exit-v4b-probe"
TRACK = RUN.parent / "v4-1-track-b"
SUMMARY = release.p0.EVAL / "v4_1_exit_v4b_probe_summary.json"
KEYFILE = Path.home() / ".gemini/antigravity/scratch/.research-toolkit-eval.env"
SAMPLES = (("trackb_2_2", "glm-5.4"), ("trackb_4_2", "LongCat-2.5"), ("trackb_1_2", "kimi-k3.1-pro"))
# Freeze the two cost gates before dispatch: >=20% savings on the two-step run, no increase on Kimi.
INSTRUCTION_VERSION = 4
MAX_COST = {"trackb_4_2": 49447 * 80 // 100, "trackb_1_2": 17524}
CAP, LIMIT = 24576, 110000
SNAPSHOTS = ((release.V1, release.V1_SHA256), (release.V2, release.V2_SHA256),
             (release.RUN, "1631d058b7c1f8d6c31a5867d2c847bb63c04274c9f4bd55cea93fa53e468085"),
             (PREVIOUS, "ec76239baae9da1a519c6e9df9712d002c7757ee220ba581faebb9740df26416"),
             (TRACK, "4e4712837d2002d357851e740226afe97b6c8f1572780ef46726d8570357c740"))


@contextmanager
def credentials(models):
    """Use only the three approved routes, without sourcing a file or trusting inherited keys."""
    names = {tx.PROVIDERS[m][0] + suffix for m in models for suffix in ("_API_KEY", "_BASE_URL")}
    values = {}
    if KEYFILE.is_symlink() or KEYFILE.resolve() != KEYFILE:
        raise Halt("invalid_configuration")
    for line in KEYFILE.read_text(encoding="utf-8-sig").splitlines():
        name, sep, value = line.strip().removeprefix("export ").partition("=")
        name, value = name.strip(), value.strip()
        if sep and name in names:
            if value[:1] in ("'", '"') and value.endswith(value[0]):
                value = value[1:-1]
            if name in values or not value or any(c.isspace() for c in value):
                raise Halt("invalid_configuration")
            values[name] = value
    if values.keys() != names:
        raise Halt("incomplete_configuration")
    previous = {k: os.environ.get(k) for k in names}
    try:
        os.environ.update(values)
        for model in models:
            release.p2.route(model)
        yield
    finally:
        for k, v in previous.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def inputs():
    if any(release.snapshot_digest(root) != pin for root, pin in SNAPSHOTS):
        raise Halt("history_drift")
    state, _ = release.p2.checked(TRACK / "status.json")
    prior = {k: state["budget"][k] for k in ("author", "judge")}
    old = [release.p2.checked(PREVIOUS / (unit + ".json"))[0] for unit, _ in SAMPLES]
    carried = balance(prior, old)
    prior = {k: carried[k] for k in ("author", "judge")}
    if (prior["author"]["reserved_or_used"], prior["author"]["remaining"],
            prior["judge"]["reserved_or_used"], prior["judge"]["remaining"]) != (7011972, 488028, 1470988, 29012):
        raise Halt("budget_drift")
    case, packet = release.inputs()[1][2]
    drafts, history = {}, {}
    for unit, model in SAMPLES:
        def archived(group, name):
            data, digest = release.p2.checked(TRACK / group / (name + ".json"))
            if state[group][name] != digest or data["model"] != model:
                raise Halt("sample_drift")
            return data

        record = archived("records", unit)
        if record["case"] != case["case_id"] or case["language"] != "zh":
            raise Halt("case_drift")
        drafts[unit] = record["initial"]
        calls = [archived("calls", unit + "_0_exit")]
        if unit == "trackb_4_2":
            calls.append(archived("calls", unit + "_0_exit_step1"))
        if any(c["unit"] != unit or c["output_limit"] != CAP or c["actual_model"] != model for c in calls):
            raise Halt("baseline_drift")
        history[unit] = [metrics(c) for c in calls]
    return prior, packet, drafts, history


def prepare(home, packet, draft, model):
    root = home / "sample"
    root.mkdir(parents=True)
    sources = {s["id"] + ".txt": s["text"] for s in packet["sources"]}
    for name, text in sources.items():
        (root / name).write_bytes(text.encode())
    workflow.start(home, root.name, release.brief(packet), route="standard", language="zh", source_paths=list(sources))
    saved = workflow.save_records(home, root.name, draft=dict(path="final.md", content=draft, host_task="writer"))
    if not saved["ok"] or not workflow.check_draft(home, root.name, enforce=True)["ok"]:
        raise Halt("draft_blocked")
    workflow.status(home, root.name, view="summary")
    pending = workflow.review(home, root.name, [], include_assignment=True)
    job, = pending["assignments"]
    request = host_review.expand_assignment(pending, job)
    plan = tx.read(root / "state/progress.json")["review_plan"]
    # The signed assignment appends a reminder to quote the two version fields.
    if (plan["instruction_version"] != INSTRUCTION_VERSION
            or plan["instructions"]["reviewer"] != standard_review.instructions_for("zh", INSTRUCTION_VERSION)
            or not request["instructions"].startswith(plan["instructions"]["reviewer"])
            or request["route"] != "standard" or request["assignment"]["report"] != draft
            or request["assignment"]["sources"] != sources or request["assignment"]["external_search"]):
        raise Halt("assignment_drift")
    field = rg.PROVIDERS[model].output_field
    wire = guard(canonical({"model": model, "messages": build_review_messages(request), field: CAP}))
    # Same calibrated bound as Track B, recomputed on the entire new UTF-8 request.
    weight = 3 * len(wire) - 2 * len(wire.encode("ascii", "ignore"))
    prompt = (3 * weight + 7) // 8 + 512
    ticket = dict(model=model, pool="author", request_sha256=sha(wire), output_limit=CAP,
                  input_reserved=prompt, reserved=prompt + CAP)
    return request, wire, ticket


def check_budget(prior, tickets):
    cost = sum(t["reserved"] for t in tickets)
    if (cost > LIMIT or prior["author"]["remaining"] - cost < 378028
            or any(t["reserved"] > min(rg.PROVIDERS[t["model"]].context_limit, tx.LIMITS["unit_tokens"])
                   for t in tickets)):
        raise Halt("author_budget")


def metrics(row):
    prompt, output, thinking = rg.counts(row.get("usage"))
    reason = row.get("error")
    verdict = None
    if not reason:
        message = row["message"] if "message" in row else row["response"]["choices"][0]["message"]
        status = rg.classify(row["finish"], message, CAP, output, thinking)
        if status == "completed":
            try:
                result = parse_json_object(message["content"])
                if result.get("verdict") in ("pass", "issues_found", "inconclusive"):
                    verdict = result["verdict"]
            except ValueError:
                pass
        else:
            reason = status
    return dict(input_tokens=prompt, reasoning_tokens=thinking, total_tokens=row["tokens"],
                seconds=row["seconds"], verdict=verdict, error=reason)


def company_g(finding):
    """One located finding must tie G's recipe or post-training authority to the evidence gap."""
    text = " ".join(finding[k] for k in ("location", "basis", "impact", "evidence_path"))
    return bool("P007" in text and re.search(r"(?<![a-zA-Z])G(?![a-zA-Z])", text)
                and ("P003" in text or re.search(r"(?<![a-zA-Z])C(?![a-zA-Z])", text))
                and re.search(r"配方|后训练|recipe|post.training", text, re.I)
                and re.search(r"权|决定|决策|选择|下放|节点|委托|归属|decid|authorit|delegat", text, re.I)
                and re.search(r"未|不支持|无依据|无记录|没有|只[说提载]|仅|越界|外推|误[引归]|推断|并写|混同|移植|"
                              r"不足|缺乏|超出|unsupported|no evidence|does not", text, re.I))


def verify(home, unit, request, content):
    root = home / "sample"
    value = parse_json_object(content)
    host_review.validate_result(value, request)
    (root / "reply.txt").write_bytes(content.encode())
    tx.save(root / "execution.json", dict(status="completed", host_task=unit,
                                          assignment_version=request["assignment_version"]))
    outcome = workflow.review(home, root.name, [], host_result=dict(slot_id=request["slot_id"], host_task=unit,
                              response_path="reply.txt", execution_path="execution.json"))
    verdict = outcome["verdict"]
    if not outcome["reviews_complete"] or verdict == "inconclusive":
        return "incomplete_review", False
    if verdict == "pass":
        if not (outcome["delivery_ready"] and workflow.finish(home, root.name, "See final.md.")["completed"]
                and workflow.status(home, root.name, compact=True)["delivery_summary"]["ok"]):
            return "delivery_failed", False
    located = verdict == "issues_found" and any(map(company_g, value["findings"]))
    return None, located


def send(path, wire, ticket):
    # A crash leaves an irreversible, fully charged reservation. Never save reasoning or headers.
    guard(wire)
    row = dict(ticket, tokens=None, billing="unknown_billing", seconds=0, error="interrupted")
    tx.Ledger.persist(path, row)
    start = time.monotonic()
    try:
        with tx.deadline(tx.LIMITS["unit_seconds"]):
            http, raw = tx.post(ticket["model"], wire.encode(), tx.LIMITS["unit_seconds"])
        row.update(http=http, error=tx.HTTP_ERRORS.get(http, "http_error") if http != 200 else "invalid_response")
        guard(raw.decode())
        reply = tx.parse_reply(http, raw, ticket["model"], True)
        error = reply.get("error") or (row["error"] if http != 200 else None)
        if reply["actual_model"] not in (None, ticket["model"]) or (http == 200 and not reply["actual_model"]):
            error = "model_mismatch"
        if reply.get("error") == "unsafe_response":
            error = "unsafe_response"
        prompt, output, _ = rg.counts(reply["usage"])
        if reply["tokens"] is not None and (prompt is None or prompt > ticket["input_reserved"]
                or output > CAP or reply["tokens"] > ticket["reserved"]):
            error = "reservation_exceeded"
        if http in (408, 503) or http >= 500:
            reply["billing"] = "unknown_billing"
        row.update(error=error, billing=reply["billing"], tokens=reply["tokens"], usage=reply["usage"])
        if not error:
            message = reply["response"]["choices"][0].get("message")
            if not isinstance(message, dict):
                row["error"] = "invalid_response"
            else:
                content = message.get("content")
                row["finish"] = reply["finish"]
                row["message"] = dict(content=content if isinstance(content, str) else "",
                                      tool_calls=bool(message.get("tool_calls")))
    except Halt:
        row["error"] = "unsafe_response"
    except TimeoutError:
        row["error"] = "timeout"
    except (OSError, HTTPException):
        row["error"] = "disconnected"
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        row["error"] = row["error"] or "invalid_response"
    row["seconds"] = round(time.monotonic() - start, 6)
    tx.Ledger.persist(path, row)
    if row.get("http") == 400:
        raise Halt("bad_request")
    if row["error"] in ("model_mismatch", "unsafe_response", "reservation_exceeded",
                        "authentication", "forbidden", "not_found", "invalid_response"):
        raise Halt(row["error"])
    return row


def balance(prior, rows):
    spent = tx.totals(rows)
    used = spent["reserved_or_used"]
    author = {**prior["author"]}
    author["reserved_or_used"] += used
    author["remaining"] -= used
    author["known_tokens"] += spent["known_tokens"]
    author["reserved_unknown"] += used - spent["known_tokens"]
    if used > LIMIT or author["remaining"] < 378028:
        raise Halt("author_budget")
    return dict(author=author, judge=prior["judge"], new_judge=dict(attempts=0, tokens=0),
                new_author=dict(attempts=len(rows), known_tokens=spent["known_tokens"], reserved_or_used=used,
                                reserved_unknown=used - spent["known_tokens"], unknown_billing=spent["unknown_billing"],
                                reservation_exceeded=sum(r.get("error") == "reservation_exceeded" for r in rows)))


def evaluate(tmp, mode):
    prior, packet, drafts, history = inputs()
    plans = {u: prepare(tmp / u, packet, drafts[u], m) for u, m in SAMPLES}
    tickets = [p[2] for p in plans.values()]
    check_budget(prior, tickets)
    if mode == "plan":
        return dict(reservations=[t["reserved"] for t in tickets], total=sum(t["reserved"] for t in tickets))
    # No credential access or transports on replay. A pending reservation blocks redispatch.
    first = SAMPLES[0][0]
    seen = {p.stem for p in RUN.glob("*.json")}
    if mode == "live" and seen or mode == "controls" and seen != {first}:
        raise Halt("already_attempted_or_missing_control")
    if mode == "summarize" and seen not in ({first}, set(plans)):
        raise Halt("incomplete_receipts")
    rows, samples = [], []
    with ExitStack() as stack:
        for unit, (request, wire, ticket) in plans.items():
            control = unit == first
            path = RUN / (unit + ".json")
            dispatch = mode == "live" if control else mode == "controls"
            if dispatch:
                if control or unit == SAMPLES[1][0]:
                    stack.enter_context(credentials([m for u, m in SAMPLES if (u == first) == control]))
                print(unit, "dispatch", ticket["reserved"], flush=True)
                row = send(path, wire, ticket)
            else:
                row, _ = release.p2.checked(path)
                if any(row.get(k) != v for k, v in ticket.items()):
                    raise Halt("receipt_drift")
            rows.append(row)
            result, located = metrics(row), False
            if not result["error"]:
                try:
                    result["error"], located = verify(tmp / unit, unit, request, row["message"]["content"])
                except (ValueError, TypeError, KeyError, AttributeError):
                    result["error"] = "invalid_review"
            complete = not result["error"]
            passed = complete and (located if control else result["verdict"] == "pass"
                                   and row["billing"] == "known" and row["tokens"] <= MAX_COST[unit])
            samples.append(dict(unit=unit, model=row["model"], v3=history[unit], passed=passed,
                                v4=dict(result, complete=complete, company_g_defect=located if control else None,
                                        reserved=row["reserved"], charged=tx.charge(row))))
            if dispatch:
                print(unit, "charged", tx.charge(row), result["error"] or result["verdict"], flush=True)
            if control and (mode == "live" or not passed):
                if mode == "controls" or len(seen) > 1:
                    raise Halt("negative_control_failed")
                break
    report = dict(instruction_version=4, probe="v4b", cap=CAP, limit=LIMIT, cost_ceilings=MAX_COST,
                  samples=samples, budget=balance(prior, rows),
                  v4_directive_passed=len(samples) == len(SAMPLES) and all(s["passed"] for s in samples))
    if mode == "summarize":
        tx.save(SUMMARY, report)
    return report


def run(mode):
    if mode not in ("plan", "live", "controls", "summarize") or RUN.resolve() != RUN:
        raise Halt("invalid_run")
    RUN.mkdir(exist_ok=True, mode=0o700)
    with task_lock(RUN), tempfile.TemporaryDirectory(dir=RUN) as folder:
        return evaluate(Path(folder), mode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for mode in ("plan", "live", "controls", "summarize"):
        group.add_argument("--" + mode, dest="mode", action="store_const", const=mode)
    args = parser.parse_args()
    try:
        print(guard(canonical(run(args.mode))))
    except Halt as exc:
        print("HALT", str(exc))
        return 1
    except Exception as exc:
        print("HALT", type(exc).__name__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
