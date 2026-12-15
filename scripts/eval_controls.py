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


def supports_v42():
    import verify_draft
    import reasoning_guard as guard
    import research_guidance
    version = tuple(map(int, (toolkit_loader.TOOLKIT_ROOT / "VERSION").read_text().strip().split(".")))
    features = (hasattr(guard, "calibrated_prompt_tokens"), hasattr(guard, "check_revision_budget"),
                hasattr(research_guidance, "writer_guidance"), verify_draft.RULE_VERSION == "p2-v2")
    if version < (4, 2, 0) and not any(features) and verify_draft.RULE_VERSION == "p2-v1":
        return False
    if not all(features):
        raise AssertionError("Incomplete v4.2 runtime")
    return True


def offline():
    os.environ.update(RESEARCH_TOOLKIT_REVIEW_CONFIG="",
                      RESEARCH_TOOLKIT_REVIEW_BACKEND="", PYTHONDONTWRITEBYTECODE="1")


@contextmanager
def frozen_p2_inputs():
    """Read the release ledger's original prompt sources while replaying historical receipts."""
    import run_release_slice as release
    import verify_draft

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for name in ("SKILL.md", "references/writing-style.md", "references/quality-gates.md"):
            path = root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(release.p0.git("show", f"{release.BASE}:{name}"))
        with ExitStack() as stack:
            stack.enter_context(patch.object(release.p0, "ROOT", root))
            # p2-v1 had no inline arithmetic. The new check would divert a
            # historical exit into a rewrite, changing both request and budget.
            if verify_draft.RULE_VERSION == "p2-v2":
                stack.enter_context(patch.object(verify_draft, "inline_arithmetic_checks", lambda *_: None))
            for module in (release, release.p2, verify_draft):
                stack.enter_context(patch.object(module, "RULE_VERSION", "p2-v1"))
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
