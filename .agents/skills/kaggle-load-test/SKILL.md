---
name: kaggle-load-test
description: Run VNU course-registration load benchmarks on Kaggle from a local checkout. Use to package a benchmark, compare the worktree with a Git revision, or collect a private Kaggle run.
---

# Kaggle load test

Use Python 3.11+, Git, and the Kaggle CLI. If the CLI is missing, install it with
`uv tool install 'kaggle==2.2.5' --with six`. Use an existing locally configured token in
`~/.kaggle/access_token`, an injected `KAGGLE_API_TOKEN` environment variable, or
`kaggle auth login`. Keep credentials outside the repository, generated notebook,
and logs. Pass your Kaggle username as `--owner`. [Kaggle CLI authentication](https://github.com/Kaggle/kaggle-cli/blob/main/skills/references/auth.md)

From the repository root, choose a fresh output path outside the checkout:

```bash
python3 -B .agents/skills/kaggle-load-test/scripts/pipeline.py prepare \
  --owner YOUR_KAGGLE_USERNAME --output /tmp/dkhp-preview
python3 -B .agents/skills/kaggle-load-test/scripts/pipeline.py run \
  --owner YOUR_KAGGLE_USERNAME --output /tmp/dkhp-run
```

`prepare` writes the package locally for inspection. `run` submits a private CPU
notebook and waits for its output. Add `--smoke` for a short 5 VU check. Pass
`--cli /path/to/kaggle` if the CLI is outside PATH. For a submitted run, use the
exact version recorded in `submission.json`:

```bash
python3 -B .agents/skills/kaggle-load-test/scripts/pipeline.py collect \
  owner/notebook/2 --output /tmp/dkhp-run
```

The candidate is the current worktree and the control defaults to `HEAD`. Set
`--control-ref` to compare against an earlier revision. The snapshot allowlist in
[scripts/notebook.py](scripts/notebook.py) includes Java backend files, application
configuration, and Maven build files. The benchmark uses phase 1 fixtures and load
scenarios from `8ae5d7e`. The full profile runs 1,000 VU and a 50–500 VU sweep.
Add `--replay-phase1` to measure that revision in the same run.

Report latency, throughput, error rate, and SQL invariant results from the
collected output. If submission is interrupted, check the Kaggle notebook and
`submission.json` for its version before retrying.
