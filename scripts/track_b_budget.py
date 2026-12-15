"""Inputs and empirical reservations for the fixed Track B slice only."""
from __future__ import annotations

import toolkit_loader  # Resolve the tested checkout before any runtime imports.
from dataclasses import dataclass
from math import ceil
import re

import benchmark_transport as tx
from benchmark_transport import Halt, UnitLimit, canonical, read, sha, totals
import reasoning_guard as guard
import research_guidance
from review_runner import build_review_messages
import run_release_slice as release

V3_SHA256 = "1631d058b7c1f8d6c31a5867d2c847bb63c04274c9f4bd55cea93fa53e468085"
AUTHOR_CAP = 1_450_000
BATCH3_MIN = 450_000
# Historical maximum completed standard exit, plus >=10%, rounded up
# to a Ki-token, with a 4096 minimum. The default ceiling still applies.
EXIT_MIN = {"deepseek-v4-pro": 19456, "kimi-k3.1-pro": 10240, "glm-5.4": 16384,
            "LongCat-2.5": 22528, "gpt-6.3-astra": 4096}
BOUNDARY = {
    "en": (
        "Write one complete report for the stated reader. For every key conclusion identify the supporting "
        "original and location, the strength and limits of the inference, and what evidence or condition would "
        "change the recommendation. Separate a source's claims from measured results. Convenience, self-selected "
        "or local inspection samples cannot establish population rates or causation. Preserve counterevidence. "
        "Check figures, units, signs, denominators and thresholds across tables and prose. Meet every explicit "
        "length, depth and format requirement. Plan briefly, then give the decisive evidence and calculations "
        "once. Leave room for independent verification within the shared allowance. Omit process narration."
    ),
    "zh": (
        "按题面为指定读者一次交付完整报告。每项关键结论都交代哪条原件的何处支持、证据允许多强的判断、"
        "什么新证据或条件会改变建议。区分来源自述与实测结果，保留反证。便利样本、自招样本、局部抽检"
        "不能单独证明总体比例或因果关系。逐项核对表格与正文的数值、单位、方向、分母和等号边界。"
        "满足题面全部篇幅、深度与格式要求。简短规划，关键论据与计算讲透一次，删去重复背景和过程叙述，"
        "让同一预算足以完成独立核查。"
    ),
}


def writer_prompt(language):
    lang = research_guidance.normalize_language(language)
    guide, = research_guidance.guidance("draft", lang, ["write"])["guidance"]
    # Retain the two maintained writing blocks, omitting navigation and
    # workstation-only commands. The standard workflow runs the actual checks.
    sections = re.split(r"(?m)^## ", guide["content"])[1:]
    skip = {"Before Independent Review", "独立审阅前核对"}
    if sum(s.splitlines()[0] in skip for s in sections) != 1:
        raise Halt("writer_method_drift")
    writing = "\n\n".join("## " + s.strip() for s in sections if s.splitlines()[0] not in skip)
    writing = re.sub(r" For cross-topic synthesis see \[assembly\].*|跨主题综合可参考\[组稿\].*", "", writing)
    return "\n\n".join([release.p0.COMMON, BOUNDARY[lang], writing])


def weight(wire):
    ascii_bytes = len(wire.encode("ascii", errors="ignore"))
    non_ascii = len(wire) - ascii_bytes
    return ascii_bytes + 3 * non_ascii


def prompt_bound(wire):
    # 0.375 vs observed max 0.30991, over 20% headroom plus 512 for
    # framing. This empirical bound is specific to the frozen task mix.
    return (3 * weight(wire) + 7) // 8 + 512


def serialize(model, messages, cap):
    field = guard.PROVIDERS[model].output_field
    return tx.guard(canonical({"model": model, "messages": messages, field: cap}))


@dataclass(frozen=True)
class Allocation:
    wire: str
    prompt: int
    cap: int

    @property
    def reserved(self):
        return self.prompt + self.cap


def allocate(model, messages, cap, review, unit_left, pool_left):
    """A single synchronous dispatch holds the process lock until settlement."""
    limit = min(unit_left, pool_left, guard.PROVIDERS[model].context_limit)
    floor = EXIT_MIN[model] if review else cap
    ceiling = release.p0.CAPS["exit" if review else "author"]
    if cap != ceiling:
        raise Halt("cap_drift")
    initial = serialize(model, messages, cap)
    prompt = prompt_bound(initial)
    try:
        ticket = guard.TokenBudget(limit).reserve(prompt, cap, min_output=floor)
    except guard.BudgetError:
        if pool_left < min(unit_left, guard.PROVIDERS[model].context_limit):
            raise Halt("author_budget") from None
        raise UnitLimit("unit_budget") from None
    wire = serialize(model, messages, ticket.max_output)
    result = Allocation(wire, prompt_bound(wire), ticket.max_output)
    if (len(wire.encode()) > len(initial.encode()) or result.reserved > ticket.tokens
            or result.reserved > limit or not floor <= result.cap <= ceiling):
        raise Halt("reservation_drift")
    return result


def inherited():
    """Verify all three generations without opening their locks or writing receipts."""
    baseline, cases = release.inputs()
    prior = release.history(baseline)
    previous, _ = release.verified_v2(read(release.V2 / "protocol.json"), prior)
    if release.snapshot_digest(release.RUN) != V3_SHA256:
        raise Halt("v3_snapshot_drift")
    state = read(release.RUN / "status.json")
    fingerprint = sha(canonical(read(release.RUN / "protocol.json")))
    book = tx.Ledger(release.RUN, fingerprint)
    if state["protocol_sha256"] != fingerprint or previous.rows.keys() & book.rows.keys():
        raise Halt("v3_protocol_drift")
    book.rows.update(previous.rows)
    if (len(book.rows) != 340 or state["calls"] != {k: v["record_sha256"] for k, v in book.rows.items()}
            or state["budget"] != {p: release.authorized(p, totals(book.pool(p)), prior[p]) for p in release.CAPS}):
        raise Halt("v3_budget_drift")
    records = {}
    for root in (release.V1, release.V2, release.RUN):
        for path in (root / "records").glob("*.json"):
            data, checksum = release.p2.checked(path)
            if path.stem in records or state["records"].get(path.stem) != checksum:
                raise Halt("historical_record_drift")
            records[path.stem] = data
    if records.keys() != state["records"].keys():
        raise Halt("missing_history")
    pools = {}
    for pool in ("author", "judge"):
        latest = state["budget"][pool]
        pools[pool] = {k: prior[pool][k] + latest[k] for k in ("known_tokens", "reserved_unknown", "reserved_or_used")}
        pools[pool]["remaining"] = tx.LIMITS[pool] - pools[pool]["reserved_or_used"]
    if pools["author"]["remaining"] != 1652789 or pools["judge"]["remaining"] != 29012:
        raise Halt("unexpected_prior_balance")
    return cases, book.rows, records, pools


def calibration(rows):
    systems = [*release.systems().values(), release.p0.JUDGE, build_review_messages({})[0]["content"]]
    lookup = {sha(text): text for text in systems}
    maxima, unknown, exits = {}, [], {}
    actual = reserved = byte_bound = 0
    for row in rows.values():
        first, *rest = row["messages"]
        messages = [dict(role="system", content=lookup[first["sha256"]]), *rest]
        model = row["model"]
        wire = serialize(model, messages, row["output_limit"])
        old = len(wire.encode()) + 512
        if sha(wire) != row["request_sha256"] or old + row["output_limit"] != row["reserved"]:
            raise Halt("historical_wire_drift")
        usage = row.get("usage") or {}
        prompt = usage.get("prompt_tokens")
        if prompt is None:
            if row["billing"] != "unknown_billing" or tx.charge(row) != row["reserved"]:
                raise Halt("unverified_billing")
            unknown.append(row["reserved"])
            continue
        if type(prompt) is not int or prompt <= 0 or row["billing"] != "known":
            raise Halt("invalid_history_usage")
        bound = prompt_bound(wire)
        ratio = prompt / weight(wire)
        if 5 * bound < 6 * prompt or 16 * prompt > 5 * weight(wire):
            raise Halt("insufficient_calibration_margin")
        maxima[model] = max(maxima.get(model, 0), ratio)
        actual += prompt
        reserved += bound
        byte_bound += old
        if "_exit" in row["id"] and row.get("finish") in ("stop", "end_turn"):
            exits[model] = max(exits.get(model, 0), usage["completion_tokens"])
    if (len(rows) != 340 or exits.keys() != EXIT_MIN.keys()
            or any(ceil(n * 1.1) > EXIT_MIN[m] for m, n in exits.items())):
        raise Halt("calibration_scope_drift")
    return dict(reconstructed=len(rows), measured=len(rows)-len(unknown), measured_underestimates=0,
                missing_usage=len(unknown), unknown_reservations=sum(unknown), max_ratios=maxima,
                observed_prompt=actual, previous_prompt_bound=byte_bound, calibrated_prompt_bound=reserved,
                exit_maxima=exits, exit_floors=EXIT_MIN)


def require_measured(result):
    """Only the eight byte-for-byte verified, fully charged historical gaps are allowed."""
    expected = dict(reconstructed=340, measured=332, measured_underestimates=0,
                    missing_usage=8, unknown_reservations=396823)
    if (any(type(result.get(k)) is not int or result[k] != v for k, v in expected.items())
            or result["measured"] + result["missing_usage"] != result["reconstructed"]):
        raise Halt("incomplete_prompt_usage")
