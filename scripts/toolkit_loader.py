"""Resolve a separate Research Toolkit source checkout, never its installed packages."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys

EVALS_ROOT = Path(__file__).resolve().parents[1]
TOOLKIT_ROOT = Path(os.environ.get("RESEARCH_TOOLKIT_ROOT", EVALS_ROOT.parent / "research-toolkit")).expanduser().resolve()
RUNTIME = TOOLKIT_ROOT / "scripts"
if not (RUNTIME / "research_workflow.py").is_file() or TOOLKIT_ROOT == EVALS_ROOT:
    raise RuntimeError("Set RESEARCH_TOOLKIT_ROOT to a separate Research Toolkit checkout.")
# Evaluators always come from this suite, even when a historical toolkit tag still contains old copies.
sys.path[:0] = [str(EVALS_ROOT / "scripts"), str(RUNTIME)]


def frozen_source(name):
    """Keep the P0 receipt bound to the original bytes and pin its separate path adapter."""
    data = (EVALS_ROOT / "scripts" / name).read_bytes()
    if name != "run_benchmark.py":
        return data
    if hashlib.sha256(data).hexdigest() != "1739d317dc45fec5d25ac15a9f4760fbfdec470b3457e955ece8ab3756560911":
        raise ValueError("The migrated P0 runner changed. Review its protocol before repinning.")
    return subprocess.check_output(
        ["git", "show", "3aada856fd9a9931683bc00b533b5ce84cbaf217:scripts/run_benchmark.py"],
        cwd=TOOLKIT_ROOT, env=dict(os.environ, GIT_NO_LAZY_FETCH="1"))
