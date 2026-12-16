"""Resolve untrusted dispatch input and attest both checkouts before offline evaluation."""
import argparse
import os
from pathlib import Path
import re
import subprocess

PINNED_REF = "403962b9141730a612d2356bd2010a56e8b33aff"
SHA = re.compile(r"[0-9a-f]{40}")
TAG = re.compile(r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
ROOT = Path(__file__).resolve().parents[1]


def resolve_target_ref(raw: str, pinned: str = PINNED_REF) -> str:
    value = raw if raw.strip() else pinned
    if not (SHA.fullmatch(value) or TAG.fullmatch(value)):
        raise ValueError("Expected a full lowercase commit SHA or stable vX.Y.Z tag.")
    return value


def commit(repo, ref):
    value = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "--verify", ref],
                                    text=True).strip()
    if not SHA.fullmatch(value):
        raise ValueError("Expected one full commit SHA.")
    return value


def verify_checkout(toolkit_dir, expected):
    expected = resolve_target_ref(expected)
    head = commit(toolkit_dir, "HEAD")
    version = (toolkit_dir / "VERSION").read_text(encoding="utf-8").strip()
    if not TAG.fullmatch("v" + version):
        raise ValueError("Invalid toolkit VERSION.")
    if TAG.fullmatch(expected):
        if version != expected[1:] or head != commit(toolkit_dir, f"refs/tags/{expected}^{{commit}}"):
            raise ValueError("Toolkit tag, HEAD and VERSION disagree.")
    elif head != expected:
        raise ValueError("Toolkit checkout does not match requested commit.")
    return {"TOOLKIT_REF": expected, "TOOLKIT_SHA": head, "TOOLKIT_VERSION": version,
            "EVALS_SHA": commit(ROOT, "HEAD")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--resolve", action="store_true")
    mode.add_argument("--verify-checkout", type=Path)
    parser.add_argument("--expected")
    parser.add_argument("--github-output", type=Path)
    parser.add_argument("--step-summary", type=Path)
    args = parser.parse_args()
    try:
        if args.resolve:
            ref = resolve_target_ref(os.environ.get("INPUT_REF", ""))
            if args.github_output:
                with args.github_output.open("a", encoding="utf-8") as out:
                    print(f"ref={ref}", file=out)
            print(ref)
        else:
            if not args.expected:
                parser.error("--verify-checkout requires --expected")
            values = verify_checkout(args.verify_checkout, args.expected)
            for name, value in values.items():
                print(f"VERIFIED_{name}={value}")
            if args.step_summary:
                with args.step_summary.open("a", encoding="utf-8") as out:
                    print("## Verified checkouts\n", file=out)
                    for name, value in values.items():
                        print(f"- {name} `{value}`", file=out)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
