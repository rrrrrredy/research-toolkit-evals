"""Run the public offline controls, plus optional read-only local replays."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter

from toolkit_loader import EVALS_ROOT, TOOLKIT_ROOT

CHECKS = (
    "check_run_benchmark.py",
    "check_run_phase_gate.py",
    "check_run_release_slice.py",
    "check_track_b_eval.py",
    "check_exit_v4_probe.py",
    "check_blinded_evals.py",
    "check_blinded_protocol_v2.py",
    "check_judge_calibration.py --self-test",
    "check_judge_calibration_v4.py --self-test",
    "check_hydrate_source_packs.py",
    "check_eval_source_integrity.py",
    "check_source_policy_contract.py",
    "check_semantic_diagnostics.py",
    "check_semantic_review_bundle.py --self-test",
    "check_evaluator_contract.py",
    "check_conformance_fixtures.py",
    "check_regression_fixtures.py",
    "check_live_execution.py",
    "run_dsh_evals.py validate",
    "check_benchmark_replays.py",
)


def check(command):
    with tempfile.TemporaryDirectory(prefix="rt-evals-") as folder:
        home = str(Path(folder).resolve())
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "COMSPEC", "PATHEXT", "LANG")
               if k in os.environ}
        env.update(HOME=home, USERPROFILE=home, TMPDIR=home, TEMP=home, TMP=home, GIT_NO_LAZY_FETCH="1",
                   PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", RESEARCH_TOOLKIT_ROOT=str(TOOLKIT_ROOT))
        result = subprocess.run([sys.executable, "-B", "scripts/" + command.split()[0], *command.split()[1:]],
                                env=env, cwd=EVALS_ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return result.returncode, result.stdout.decode("utf-8", "backslashreplace")


def main():
    if not __debug__:
        sys.exit("Offline checks require assertions.")
    start = perf_counter()
    passed = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for command, (code, output) in zip(CHECKS, pool.map(check, CHECKS)):
            passed += code == 0
            print("PASS" if code == 0 else "FAIL", command, flush=True)
            if code or "replays" in command:
                print(output.rstrip(), flush=True)
    print(f"{passed}/{len(CHECKS)} passed, total={perf_counter() - start:.3f}s")
    return int(passed != len(CHECKS))


if __name__ == "__main__":
    sys.exit(main())
