# Research Toolkit Evals

[English](README.md) · [简体中文](README.zh-CN.md)

This independent suite tests [Research Toolkit](https://github.com/rrrrrredy/research-toolkit) against fixed tasks and sources. It owns the inputs, blinded comparisons, judge calibration, scoring and sanitized historical results. The implementation under test stays in a separate checkout.

## Run offline

Use Python 3.10+ and Git with full history. CI tests v4.1.1. The offline checks use synthetic responses and local fixtures. No API key, paid request or source download is required.

```sh
git clone --branch v4.1.1 https://github.com/rrrrrredy/research-toolkit.git
git clone https://github.com/rrrrrredy/research-toolkit-evals.git
cd research-toolkit-evals
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/check_evals.py
```

Set `RESEARCH_TOOLKIT_ROOT=/path/to/checkout` to test another checkout. The default is `../research-toolkit`. Select a tag in that checkout before running the suite. Historical comparisons read pinned Git objects. A changed protocol or runtime can block replay. In particular the experimental v4b probe requires a matching v4 assignment. The shipping v3 reviewer is used only for offline transport simulations on v4.1.1.

[Inputs and reproduction notes](evals/README.md) cover the frozen evidence and [judge rubric](evals/rubrics/blinded-pairwise.v2.json). Keep local receipts in `evals/runs/` and originals in `evals/cache/`. When receipts are present, additional checks replay them read-only. Live runners are separate from this command.

## Check a release candidate

Push and pull request checks use the [pinned v4.1.1 commit](https://github.com/rrrrrredy/research-toolkit/commit/838867368c054a02cdcb1e3ed108725a850a6e5d). For a candidate, run `eval-checks.yml` on this repository’s `main` branch with the optional `toolkit_ref` input. It accepts a full 40-character lowercase commit SHA or a stable `vX.Y.Z` tag. A blank input uses the pin. Use the exact candidate SHA for the pre-tag gate.

```sh
gh workflow run eval-checks.yml --repo rrrrrredy/research-toolkit-evals --ref main -f toolkit_ref="$(git -C ../research-toolkit rev-parse HEAD)"
```

Check `VERIFIED_TOOLKIT_SHA` and `VERIFIED_EVALS_SHA` in the successful run. For local release verification, run `python3 -B scripts/check_evals.py --require-local-replays` here. This also replays the historical Track B calibration and fails on missing replay inputs or skipped tests. Public CI uses the default offline checks. Keep private receipts on the local machine.

## What the historical runs show

[Track B](evals/v4_1_track_b_summary.json) covered 30 of 50 planned pairs before the budget cutoff. V4 delivered 21/30 and Track B 23/30. Both delivered 19/20 on the core tasks, but the delivered sets differed and core APS fell from 0.8885 to 0.8823. Neither the [v4](evals/v4_1_exit_v4_probe_summary.json) nor the [v4b](evals/v4_1_exit_v4b_probe_summary.json) review probe passed every gate. These are development observations on fixed inputs. They do not establish a production improvement.
