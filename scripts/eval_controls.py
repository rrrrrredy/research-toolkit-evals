"""Offline test inputs shared by saved-contract replay and budget measurements."""
import toolkit_loader  # Resolve the tested checkout before any runtime imports.
from contextlib import contextmanager, ExitStack
from datetime import datetime, timedelta, timezone
from itertools import count
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
import uuid


def missing_replay(test, message):
    if os.environ.get("EVALS_REQUIRE_LOCAL_REPLAYS") == "1":
        test.fail(message)
    test.skipTest(message)


PREFLIGHT_RULES = ("p2-v1", "p2-v2", "p2-v3", "p2-v4", "p2-v5", "p2-v6")


def supports_v42():
    import verify_draft
    import reasoning_guard as guard
    import research_guidance
    version = tuple(map(int, (toolkit_loader.TOOLKIT_ROOT / "VERSION").read_text().strip().split(".")))
    rule = verify_draft.RULE_VERSION
    features = (callable(getattr(guard, "calibrated_prompt_tokens", None)),
                callable(getattr(guard, "check_revision_budget", None)),
                callable(getattr(research_guidance, "writer_guidance", None)), rule in PREFLIGHT_RULES[1:])
    if version < (4, 2, 0) and not any(features) and verify_draft.RULE_VERSION == "p2-v1":
        return False
    if version < (4, 2, 0) or not all(features):
        raise AssertionError("Incomplete v4.2 runtime")
    if rule in PREFLIGHT_RULES[2:]:
        expected = PREFLIGHT_RULES[:PREFLIGHT_RULES.index(rule) + 1]
        if getattr(verify_draft, "SUPPORTED_RULE_VERSIONS", ()) != expected:
            raise AssertionError("Incomplete preflight history")
        probes = ("14+28=72", "**14+28=72**", "20×5=0.1千元", "20×5 = $300", "20×5 = **$300**",
                  "1000 × 1500 = 1.5 million rows", "3 × 5 = 15 million rows")
        semantics = {
            "p2-v1": (False, False, False, False, False, False, False),
            "p2-v2": (True, False, True, False, False, True, False),
            "p2-v3": (True, True, False, False, False, True, False),
            "p2-v4": (True, True, False, True, False, True, False),
            "p2-v5": (True, True, False, True, True, True, False),
            "p2-v6": (True, True, False, True, True, False, True),
        }
        for legacy in expected:
            for text, block in zip(probes, semantics[legacy], strict=True):
                result = verify_draft.verify_draft(text, rule_version=legacy)
                if result["rule_version"] != legacy or result["would_block"] != block:
                    raise AssertionError(f"Historical preflight semantics changed: {legacy} {text}")
    return True


def offline():
    os.environ.update(RESEARCH_TOOLKIT_REVIEW_CONFIG="",
                      RESEARCH_TOOLKIT_REVIEW_BACKEND="", PYTHONDONTWRITEBYTECODE="1")


@contextmanager
def frozen_rule(rule):
    """Select the original default for imported constants and workflow-local imports."""
    import run_release_slice as release
    import verify_draft
    current = verify_draft.RULE_VERSION
    if (current not in PREFLIGHT_RULES or rule not in PREFLIGHT_RULES
            or PREFLIGHT_RULES.index(rule) > PREFLIGHT_RULES.index(current)
            or (current != rule and not supports_v42())):
        raise AssertionError("Unavailable preflight version")
    with ExitStack() as stack:
        if current == "p2-v2" and rule == "p2-v1":
            # Before v3 the checker had no dispatcher. Only inline arithmetic differed.
            stack.enter_context(patch.object(verify_draft, "inline_arithmetic_checks", lambda *_: None))
        for module in (release, release.p2, verify_draft):
            stack.enter_context(patch.object(module, "RULE_VERSION", rule))
        yield


@contextmanager
def frozen_p2_inputs(*, source=None):
    """Read the release ledger's original prompt sources while replaying historical receipts."""
    import run_release_slice as release

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for name in ("SKILL.md", "references/writing-style.md", "references/quality-gates.md"):
            path = root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(release.p0.git("show", f"{source or release.BASE}:{name}"))
        with patch.object(release.p0, "ROOT", root), frozen_rule("p2-v1"):
            yield


def fixed_inputs(sequence=0):
    """Run only in a dedicated test process, before importing the chosen engine."""
    import run_observation
    offline()
    ticks, ids = count(sequence * 1000), count(sequence * 1000)
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    run_observation.now = lambda: (start + timedelta(microseconds=next(ticks))).isoformat(timespec="microseconds")
    uuid.uuid4 = lambda: uuid.uuid5(uuid.NAMESPACE_URL, f"offline-control/{next(ids)}")


def submit(root, job, **options):
    """Send a synthetic host reply through the engine's unmodified import path."""
    import research_workflow as workflow
    import check_research_workflow as controls
    request = job["assignment"]
    if request.get("route") == "standard":
        response = controls.standard_response(request)
    elif request.get("purpose") == "review_only":
        response = {key: request[key] for key in ("assignment_version", "input_version")}
        response.update(report_verdict="needs_revision", opinion="收入无依据。\r\nCheck the source.\r\n")
    else:
        response = controls.SyntheticRunner().current_contract(request)
    host = "synthetic-" + job["slot_id"]
    execution = {"host_task": host, "status": "completed", "synthetic": True,
                 "assignment_version": request["assignment_version"]}
    for name, data in (("response.json", response), ("execution.json", execution)):
        (root / name).write_bytes(json.dumps(data, ensure_ascii=False).encode())
    return workflow.review(root.parent, root.name, [], include_assignment=True, **options,
                           host_result={"slot_id": job["slot_id"], "host_task": host,
                                        "response_path": "response.json", "execution_path": "execution.json"})


def complete(root, result, **options):
    from host_review import expand_assignment, load_assignment
    for _ in range(16):
        if not result["assignments"]:
            if not (result.get("delivery_ready") or result.get("completed") or result.get("unit_ready")):
                raise ValueError(result.get("open_issues", result.get("completion_check")))
            return result
        job = result["assignments"][0]
        request = expand_assignment(result, job)
        stored = load_assignment(root, job["assignment_ref"]["path"])
        if json.dumps(request, sort_keys=True) != json.dumps(stored, sort_keys=True):
            raise ValueError("Expanded assignment differs from the frozen job.")
        result = submit(root, {**job, "assignment": request}, **options)
    raise ValueError("Synthetic review did not converge.")
