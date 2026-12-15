"""Offline checks for the cross-repository release gate."""
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import check_evals as suite
import validate_toolkit_ref as target


class GateControls(unittest.TestCase):
    def test_ref_allowlist(self):
        for value in ("", "  \n", "\t"):
            self.assertEqual(target.resolve_target_ref(value), target.PINNED_REF)
        for value in ("a1" * 20, "v4.1.0", "v0.0.0", "v12.30.405"):
            self.assertEqual(target.resolve_target_ref(value), value)
        for value in ("main", "a" * 39, "A" * 40, "v4.1.0-dev", "../x", "-c", "v4.1.0;id",
                      "v4.1.0\n", "v4.1.0 ", " v4.1.0", "v04.1.0", "v1.2.03", "v4x1x0", "123\nref=x"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                target.resolve_target_ref(value)

    def test_checkout(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                return subprocess.check_output(["git", "-C", folder, *args], text=True).strip()
            git("init", "-q")
            (root / "VERSION").write_text("4.1.0\n", encoding="utf-8")
            git("add", "VERSION")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Fixture")
            sha = git("rev-parse", "HEAD")
            git("tag", "v4.1.0")
            script = [sys.executable, "-B", target.__file__]
            out = root / "output"
            subprocess.run(script + ["--resolve", "--github-output", str(out)],
                           env=dict(os.environ, INPUT_REF=sha), check=True, stdout=subprocess.PIPE)
            self.assertEqual(out.read_text(), f"ref={sha}\n")
            for ref in (sha, "v4.1.0"):
                lines = subprocess.check_output(script + ["--verify-checkout", folder, "--expected", ref,
                                                           "--step-summary", str(root / "summary")], text=True)
                self.assertEqual(lines.splitlines(), [f"VERIFIED_TOOLKIT_REF={ref}", f"VERIFIED_TOOLKIT_SHA={sha}",
                                                       "VERIFIED_TOOLKIT_VERSION=4.1.0",
                                                       "VERIFIED_EVALS_SHA=" + target.commit(target.ROOT, "HEAD")])
            self.assertIn(sha, (root / "summary").read_text())
            with self.assertRaises(ValueError):
                target.verify_checkout(root, "0" * 40)
            (root / "VERSION").write_text("4.1.1\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                target.verify_checkout(root, "v4.1.0")

    def test_workflow(self):
        text = (target.ROOT / ".github/workflows/eval-checks.yml").read_text(encoding="utf-8")
        refs = re.findall(r"uses:\s*(\S+)", text)
        self.assertTrue(refs)
        for ref in refs:
            self.assertRegex(ref, r"^[^@]+@[a-f0-9]{40}$")
        self.assertIn("INPUT_REF: ${{ inputs.toolkit_ref }}", text)
        for line in text.splitlines():
            if "toolkit_ref" in line:
                self.assertTrue(line.lstrip().startswith(("run-name:", "toolkit_ref:", "INPUT_REF:"))
                                or "validate_toolkit_ref.py" in line and "inputs" not in line, line)

    def test_missing_receipts(self):
        # Run the real public replay tests in an isolated copy, without copying private inputs.
        with tempfile.TemporaryDirectory() as folder, patch.object(suite, "EVALS_ROOT", Path(folder)), \
                patch.object(suite, "CHECKS", ("check_benchmark_replays.py",)):
            for name in ("scripts", "evals/cases"):
                shutil.copytree(target.ROOT / name, Path(folder) / name, ignore=shutil.ignore_patterns("__pycache__"))
            for args, code in (([], 0), (["--require-local-replays"], 1)):
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(suite.main(args), code, output.getvalue())
                if code:
                    self.assertIn("FAIL check_benchmark_replays.py", output.getvalue())
                    self.assertIn("Missing P2 replay", output.getvalue())
                    self.assertIn("Private Track B replay unavailable", output.getvalue())
                    self.assertIn("FAIL check_track_b_eval.py --historical", output.getvalue())

    def test_skips_are_fatal_only_in_strict_mode(self):
        for text in (b"OK (skipped=1)", b"test_control ... skipped 'no receipt'"):
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, text)):
                self.assertEqual(suite.check("example.py")[0], 0)
                self.assertEqual(suite.check("example.py", strict=True)[0], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
