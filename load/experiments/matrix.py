#!/usr/bin/env python3
"""Package, run and compare the Huy–Khang benchmark on a private Kaggle CPU notebook."""
import argparse
import hashlib
import itertools
import json
import random
import runpy
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / ".agents/skills/kaggle-load-test/scripts"))
import notebook
import pipeline

FACTORS = ("early_read", "returning", "projection", "split", "bcrypt", "jwt")
BASE = "000000"
FULL = "111111"
BASE_REF = "11bbb13"
JAVA = "src/main/java/vn/edu/vnu/registration/"
ENROLLMENT = JAVA + "domain/enrollment/EnrollmentService.java"


def changed(bits, index, value):
    return bits[:index] + value + bits[index + 1:]


def matrix():
    paired = {BASE, FULL}
    for index in range(len(FACTORS)):
        paired.add(changed(BASE, index, "1"))
        paired.add(changed(FULL, index, "0"))
    paired.update("111" + "".join(bits) for bits in itertools.product("01", repeat=3))
    assert len(paired) == 18
    return sorted(paired)


def schedule(stage, block, winner):
    if stage == "smoke":
        jobs = [(bits, 5, "smoke") for bits in matrix()]
        jobs += [(FULL, 5, "prelogin"), (FULL, 5, "queue"), ("phase1", 5, "smoke")]
    elif stage == "main":
        jobs = [(bits, 1000, "main") for bits in matrix()] + [("phase1", 1000, "main")]
    else:
        if winner not in matrix():
            raise ValueError("Follow-up needs a winner from the main report.")
        jobs = [(bits, vus, "sweep") for bits in sorted({BASE, winner}) for vus in (100, 250, 500)]
        jwt = changed(winner, 5, "1")
        jobs += [(jwt, 1000, mode) for mode in ("prelogin_control", "prelogin")]
        jobs += [(winner, 1000, mode) for mode in ("queue_control", "queue")]
    random.Random(6287 + block).shuffle(jobs)
    return jobs


def build_key(bits):
    return bits if bits == "phase1" else bits[:3]


def backend(bits, merged):
    if bits == "phase1":
        return notebook.snapshot(REPO, notebook.PHASE1)
    files = dict(merged)
    early, returning, projection = bits
    if projection == "1":
        overlay = HERE / "variant3"
        for path in overlay.rglob("*.java"):
            files[path.relative_to(overlay).as_posix()] = path.read_bytes()
    if early == "0":
        source = files[ENROLLMENT].decode()
        line = next(line for line in source.splitlines(keepends=True)
                    if "var existing = enrollmentRepository." in line)
        position = "            checkEnrollment"  # accepts both full and projected rows
        assert source.count(position) == 1
        files[ENROLLMENT] = source.replace(line, "").replace(position, line + position).encode()
    if returning == "0":
        for name in ("data/IdempotencyRepositoryImpl.java",
                     "domain/idempotency/IdempotencyService.java",
                     "domain/port/IdempotencyRepository.java"):
            files[JAVA + name] = notebook.git(REPO, "show", f"{BASE_REF}:{JAVA}{name}")
    overlay = HERE / "variant4"
    for path in overlay.rglob("*.java"):
        files[path.relative_to(overlay).as_posix()] = path.read_bytes()
    return files


def package(stage, block, winner):
    jobs = schedule(stage, block, winner)
    merged_sha = notebook.git(REPO, "rev-parse", "HEAD").decode().strip()
    # Package committed source. The fixture and generator hashes also cover the harness.
    merged = notebook.snapshot(REPO, merged_sha)
    builds = {bits: notebook.bundle(backend(bits, merged))
              for bits in sorted({build_key(bits) for bits, _, _ in jobs})}
    fixtures = {name: notebook.git(REPO, "show", f"{notebook.PHASE1}:{name}")
                for name in sorted(notebook.paths(notebook.git(
                    REPO, "ls-tree", "-r", "--name-only", "-z", notebook.PHASE1, "--", *notebook.FIXTURES)))}
    for name, path in {"load/k6/matrix.js": HERE / "matrix.js",
                       "load/k6/auth-session.js": REPO / "load/k6/auth-session.js"}.items():
        fixtures[name] = path.read_bytes()
    auth = fixtures["load/k6/auth-session.js"].decode()
    start = "  tokenFor(baseUrl, account, password, forceLogin = false) {"
    assert auth.count(start) == auth.count("    const elapsed = Date.now() - started;") == 1
    auth = auth.replace(start, start + "\n    this.lastResponse = null;")
    auth = auth.replace("    const elapsed = Date.now() - started;",
                        "    this.lastResponse = res;\n    const elapsed = Date.now() - started;")
    fixtures["load/k6/auth-session.js"] = auth.encode()
    queue = (HERE / "queue.js").read_text().split("function submitEnrollment", 1)[1]
    fixtures["load/k6/matrix-queue.js"] = (
        "import http from 'k6/http';\nimport { sleep } from 'k6';\n"
        "const queueEnabled = __ENV.ENROLLMENT_QUEUE === '1';\n"
        "const BASE_URL = __ENV.BASE_URL;\nexport function submitEnrollment" + queue
    ).encode()
    fixtures["history.sql"] = runpy.run_path(str(HERE / "history.py"))["history"].encode()
    data = notebook.bundle(fixtures)
    fixture_hash = notebook.bundle({name: body for name, body in fixtures.items()
                                   if not name.startswith("load/k6/") or name.endswith("accounts.json")})["sha256"]
    runtime = (HERE / "matrix_runtime.py").read_text()
    manifest = {
        "profile": stage, "block": block, "winner": winner, "commit": merged_sha,
        "phase1": notebook.PHASE1, "fixture_sha256": fixture_hash, "harness_sha256": data["sha256"],
        "runtime_sha256": hashlib.sha256(runtime.encode()).hexdigest(), "factors": list(FACTORS),
        "builds": {key: archive["sha256"] for key, archive in builds.items()},
        "jobs": [list(job) for job in jobs],
    }
    nb, _ = notebook.make_notebook(REPO, merged_sha)
    nb["cells"] = nb["cells"][:2]  # pinned setup from the existing Kaggle skill
    source = (
        f"MANIFEST = {manifest!r}\nBUILDS = {builds!r}\nBENCH_FIXTURES = {data!r}\n"
        + runtime
    )
    compile(source, "<matrix notebook>", "exec")
    nb["cells"].append({"cell_type": "code", "metadata": {}, "execution_count": None,
                        "outputs": [], "source": source.splitlines(keepends=True)})
    return nb, manifest


def load_stage(root, stage, expected_winner=None):
    blocks = []
    for block in (1, 2, 3):
        folder = root / f"{stage}-{block}" / "results"
        manifest = json.loads((folder / "manifest.json").read_text())
        rows = json.loads((folder / "matrix.json").read_text())
        expected = schedule(stage, block, expected_winner)
        if manifest["jobs"] != [list(job) for job in expected] or manifest["block"] != block:
            raise ValueError(f"Schedule mismatch for {folder}")
        actual = {(r["config"], r["vus"], r["mode"]): r for r in rows}
        if len(rows) != len(expected) or set(actual) != set(expected):
            raise ValueError(f"Incomplete results for {folder}")
        blocks.append((manifest, actual))
    for key in ("commit", "fixture_sha256", "harness_sha256", "runtime_sha256", "builds"):
        if len({json.dumps(m[key], sort_keys=True) for m, _ in blocks}) != 1:
            raise ValueError(f"Inconsistent {key} across {stage} blocks")
    return [rows for _, rows in blocks]


def select_winner(blocks):
    def rows(bits):
        return [block[bits, 1000, "main"] for block in blocks]

    eligible = [bits for bits in matrix() if all(row["qc"] for row in rows(bits))]
    if not eligible:
        return None
    return min(eligible, key=lambda bits: (
        -statistics.median(row["committed_s"] for row in rows(bits)),
        statistics.median(row["enroll_p95_ms"] for row in rows(bits)), bits
    ))


def describe(values):
    center = statistics.median(values)
    evidence = " · chưa đủ bằng chứng" if min(values) < 0 < max(values) else ""
    return f"{center:+.2f} [{min(values):+.2f}, {max(values):+.2f}]{evidence}"


def effects(blocks, metric):
    def value(block, bits):
        return block[bits, 1000, "main"][metric]

    for index, name in enumerate(FACTORS):
        solo = [value(b, changed(BASE, index, "1")) - value(b, BASE) for b in blocks]
        ablation = [value(b, FULL) - value(b, changed(FULL, index, "0")) for b in blocks]
        interactions = []
        if index >= 3:
            for other in range(3, 6):
                if index == other:
                    continue
                fixed = next(i for i in range(3, 6) if i not in (index, other))
                for level in ("0", "1"):
                    anchor = changed("111000", fixed, level)
                    left, right = changed(anchor, index, "1"), changed(anchor, other, "1")
                    both = changed(left, other, "1")
                    values = [value(b, both) - value(b, left) - value(b, right) + value(b, anchor)
                              for b in blocks]
                    interactions.append(f"{FACTORS[other]} ({FACTORS[fixed]}={level}) {describe(values)}")
        yield [name, describe(solo), describe(ablation), "; ".join(interactions) or "—"]


def report(root, include_followup):
    blocks = load_stage(root, "main")
    winner = select_winner(blocks)
    print(f"Winner: {winner or 'none (no configuration met provisional QC at 1000 VU)'}")
    print("\n| Thay đổi | Bật riêng Δ đăng ký/s | Giữ trong bản ghép Δ đăng ký/s | Tương tác Δ đăng ký/s |")
    print("|---|---:|---:|---|")
    for row in effects(blocks, "committed_s"):
        print("| " + " | ".join(row) + " |")
    for bits in ("phase1", BASE, FULL, *([winner] if winner not in (None, BASE, FULL) else [])):
        rows = [block[bits, 1000, "main"] for block in blocks]
        values = {key: [row[key] for row in rows] for key in
                  ("committed_s", "p95_ms", "p99_ms", "enroll_p95_ms", "auth_vu_pct", "error_pct")}
        print(bits, {key: statistics.median(v) if None not in v else None for key, v in values.items()},
              f"QC {sum(row['qc'] for row in rows)}/3")
    if include_followup:
        followup = load_stage(root, "followup", winner or BASE)
        selected = winner or BASE
        jwt = changed(selected, 5, "1")
        for before, after in (((jwt, 1000, "prelogin_control"), (jwt, 1000, "prelogin")),
                              ((selected, 1000, "queue_control"), (selected, 1000, "queue"))):
            values = [b[after]["committed_s"] - b[before]["committed_s"] for b in followup]
            print(f"{after[2]} Δ đăng ký/s {describe(values)}")
            print("  Δ đăng ký/s tính cả cấp token:", describe([
                b[after]["committed"] / b[after]["total_seconds"]
                - b[before]["committed"] / b[before]["total_seconds"] for b in followup]))
            if after[2] == "prelogin":
                print("  Thời gian cấp token (s):", [b[after]["prelogin"]["seconds"] for b in followup])
            else:
                print("  Queue 429:", [b[after]["queue_429"] for b in followup],
                      "timeout:", [b[after]["timeout"] for b in followup])
        for vus in (100, 250, 500):
            pairs = [(b[BASE, vus, "sweep"], b[selected, vus, "sweep"]) for b in followup]
            print(vus, describe([right["committed_s"] - left["committed_s"] for left, right in pairs]))


def run_stage(root, owner, cli, stage, winner=None):
    for block in ((1,) if stage == "smoke" else (1, 2, 3)):
        folder = root / f"{stage}-{block}"
        runtime = 10800
        args = argparse.Namespace(repo=REPO, control_ref="HEAD", replay_phase1=False, smoke=False,
                                  owner=owner, output=folder, cli=cli, runtime=runtime,
                                  wait_seconds=runtime + 1800, submit_only=False)
        matrix_path = folder / "results" / "matrix.json"
        if matrix_path.is_file():
            expected = schedule(stage, block, winner)
            rows = json.loads(matrix_path.read_text())
            if len(rows) == len(expected) and (folder / "results" / "manifest.json").is_file():
                continue
        if (folder / "submission.json").exists():
            record = json.loads((folder / "submission.json").read_text())
            ref = record.get("version_ref")
            if not ref:
                raise RuntimeError(f"Kaggle did not confirm {record['kernel']}. Check it before resubmitting.")
            pipeline.collect(args, ref)
            continue
        pipeline.make_notebook = lambda *_: package(stage, block, winner)
        pipeline.submit(args)


def check_smoke(root):
    directory = root / "smoke-1" / "results"
    rows = json.loads((directory / "matrix.json").read_text())
    expected = set(schedule("smoke", 1, None))
    if (len(rows) != len(expected) or {(row["config"], row["vus"], row["mode"]) for row in rows} != expected
            or any(not r["invariants"]["passed"] or r["committed"] == 0 or not r["smoke_probe"] for r in rows)):
        raise RuntimeError("Smoke did not validate every configuration.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("smoke", "main", "followup", "all", "report", "preview"))
    parser.add_argument("--root", type=Path, required=True, help="Run directory outside the checkout")
    parser.add_argument("--owner", default="tohuycsuet")
    parser.add_argument("--cli", default="kaggle")
    args = parser.parse_args()
    pipeline.report = lambda _: None  # the matrix has its own schema and report
    if args.action == "preview":
        params = argparse.Namespace(repo=REPO, control_ref="HEAD", replay_phase1=False, smoke=False,
                                    owner=args.owner, output=args.root)
        pipeline.make_notebook = lambda *_: package("smoke", 1, None)
        pipeline.prepare(params)
        return
    if args.action == "report":
        report(args.root, (args.root / "followup-3/results/matrix.json").exists())
        return
    if args.action in ("smoke", "all"):
        run_stage(args.root, args.owner, args.cli, "smoke")
        check_smoke(args.root)
    if args.action in ("main", "all"):
        check_smoke(args.root)
        run_stage(args.root, args.owner, args.cli, "main")
    if args.action in ("followup", "all"):
        blocks = load_stage(args.root, "main")
        run_stage(args.root, args.owner, args.cli, "followup", select_winner(blocks) or BASE)
        report(args.root, True)


if __name__ == "__main__":
    main()
