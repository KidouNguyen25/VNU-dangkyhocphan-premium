#!/usr/bin/env python3
"""Generate isolated paired Kaggle experiments using the load-test skill."""
import argparse
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "skills/kaggle-load-test/scripts"))
import notebook
import pipeline

BASE_SNAPSHOT = notebook.snapshot
BASE_BUNDLE = notebook.bundle
BASE_MAKE_NOTEBOOK = notebook.make_notebook
EXPERIMENT = None

def scenario(files):
    if EXPERIMENT == 1:
        key = "load/k6/full_scenario.js"
        old = files[key].decode("utf-8-sig")
        a = old.index("  // 1. Đăng nhập")
        b = old.index("  const authHeaders", a)
        old = old[:a] + '  const token = __ENV.PRELOGIN ? preissued[accountIndex] : login(account);\n  if (!token) return;\n\n' + old[b:]
        original = files[key].decode("utf-8-sig")
        login = original[a:b].replace("    return;", "    return null;")
        old += '\nfunction login(account) {\n' + login + '\n  return token;\n}\n'
        old += '\nconst preissued = __ENV.PRELOGIN ? new SharedArray("preissued", () => JSON.parse(open("./preissued.json"))) : [];\n'
        files[key] = old.encode()
    if EXPERIMENT == 4:
        key = "load/k6/full_scenario.js"
        old = files[key].decode("utf-8-sig")
        a = old.index("  let sectionId = 1;")
        b = old.index("  // 4.", a)
        old = old[:a] + "  const sectionId = 1;\n\n" + old[b:]
        old = old.replace("  const enrollPayload = JSON.stringify({ sectionIds: [sectionId] });\n", "")
        old = old.replace("const enrollRes = http.post("+chr(96)+"${BASE_URL}/enrollments"+chr(96)+", enrollPayload, enrollParams);",
                          """enrollAttempts.add(1);
  const enrollRes = submitEnrollment(sectionId, enrollParams);
  if (enrollRes.status === 201) enrollOk.add(1);
  if (enrollRes.status === 429) enrollBusy.add(1);
  if (![201, 409, 422].includes(enrollRes.status)) enrollErrors.add(1);
  if (enrollRes.status === 409 && JSON.parse(enrollRes.body).code === 'SECTION_FULL') enrollFull.add(1);""")
        assert "enrollAttempts.add(1)" in old
        files[key] = (old + "\n" + (HERE / "queue.js").read_text()).encode()
    return files

def bundle(files):
    if "load/k6/full_scenario.js" in files:
        files = scenario(dict(files))
    return BASE_BUNDLE(files)

def snapshot(repo, commit=None):
    files = BASE_SNAPSHOT(repo)
    if commit is None and EXPERIMENT == 3:
        config = "src/main/resources/application.yml"
        files[config] += b"\napp.enrollment.facts: true\n"
    if commit is None and EXPERIMENT == 4:
        changes = HERE / f"variant{EXPERIMENT}"
        for file in changes.rglob("*.java"):
            files[file.relative_to(changes).as_posix()] = file.read_bytes()
    return files

def make(repo, revision, replay, smoke):
    notebook.snapshot = snapshot
    notebook.bundle = bundle
    nb, manifest = BASE_MAKE_NOTEBOOK(repo, revision, replay, smoke)
    manifest["experiment"] = EXPERIMENT
    if EXPERIMENT == 1:
        for cell in nb["cells"]:
            s = "".join(cell["source"])
            if "MANIFEST = {" in s:
                s = re.sub(r"^MANIFEST = .*", "MANIFEST = " + repr(manifest), s, flags=re.M)
            if s.startswith("# 7."):
                s = "import numpy as np\n" + (HERE / "prelogin.py").read_text() + "\nprelogin(VUS)\n" + s
                s = s.replace('f"k6 run -e', 'f"k6 run {prelogin_arg()} -e')
                s = "def prelogin_arg():\n    return '-e PRELOGIN=1' if VARIANT == 'candidate' else ''\n\n" + s
            if s.startswith("# 9."):
                s = s.replace('"login_ms": r1(pct(login.ms))', '"login_ms": r1(pct(login.ms)) if len(login) else {"p95": json.loads((RESULTS / f"prelogin_{VUS}.json").read_text())["p95_ms"]}')
            if s.startswith("# 13."):
                s = s.replace("    reset_db()", "    reset_db()\n    prelogin(vus)")
                s = s.replace('f"k6 run -q', 'f"k6 run {prelogin_arg()} -q')
                s = s.replace('m["login_duration_ms"]', 'm.get("login_duration_ms", {})')
                s = s.replace('round(lg["p(95)"])', 'round(lg["p(95)"]) if lg else round(json.loads((RESULTS / f"prelogin_{vus}.json").read_text())["p95_ms"])')
            compile(s, "<experiment>", "exec")
            cell["source"] = s.splitlines(keepends=True)
    else:
        # Variant-specific execution changes are applied before submission.
        apply_experiment(nb, manifest)
    for cell in nb["cells"]:
        source = "".join(cell["source"])
        source = source.replace("print(json.dumps(comparison, ensure_ascii=False))\n", "")
        cell["source"] = source.splitlines(keepends=True)
    return nb, manifest

def apply_experiment(nb, manifest):
    for cell in nb["cells"]:
        s = "".join(cell["source"])
        if "MANIFEST = {" in s:
            s = re.sub(r"^MANIFEST = .*", "MANIFEST = " + repr(manifest), s, flags=re.M)
        if EXPERIMENT == 2:
            if s.startswith("# 3."):
                s += "\n" + (HERE / "split.py").read_text()
            if s.startswith("# 6."):
                a = s.index("app_log =")
                b = s.index("ok = False", a)
                s = s[:a] + (HERE / "split_start.py").read_text() + "\n" + s[b:]
                s = s.replace('str(RESULTS / "app.log")', 'str(RESULTS)')
                s += """
for proc in processes:
    assert proc.poll() is None, proc.args
routing = {"login": login_port, "enrollments": 8081, "cores": cpus}
(RESULTS / "routing.json").write_text(json.dumps(routing))
"""
            if s.startswith(("# 7.", "# 13.")):
                s = s.replace("psutil.Process(app.pid)", "java_sampler()")
            if s.startswith("# 7."):
                s = (HERE / "split_sample.py").read_text() + "\n" + s
            if s.lstrip().startswith("app.terminate()"):
                a = s.index("app.terminate()")
                b = s.index("sh(", a)
                s = s[:a] + "for proc in reversed(processes):\n    proc.terminate()\n    proc.wait(timeout=30)\n" + s[b:]
        if EXPERIMENT == 3:
            if s.startswith("# 4."):
                s += "\n" + (HERE / "history.py").read_text() + "\nhistorical_data(explain=True)\n"
            if s.startswith("# 13."):
                s = s.replace("    reset_db()", "    reset_db()\n    historical_data()")
        if EXPERIMENT == 4:
            s = queue_metrics(s)
        compile(s, "<experiment>", "exec")
        cell["source"] = s.splitlines(keepends=True)

def queue_metrics(s):
    if s.startswith("# 6."):
        s = s.replace('app_log =', 'app_env["APP_EXPERIMENTAL_QUEUE"] = str(VARIANT == "candidate").lower()\napp_log =')
    if s.startswith("# 7."):
        s = s.replace('f"k6 run -e', 'f"k6 run {queue_arg()} -e')
        s = "def queue_arg():\n    return '-e ENROLLMENT_QUEUE=1' if VARIANT == 'candidate' else ''\n\n" + s
        s = s.replace('--summary-export=', "--summary-trend-stats 'avg,med,p(95),p(99),max' --summary-export=")
    if s.startswith("# 9."):
        s += """
m = summ["metrics"]
stats["logical_registration"] = {"p95_ms": m["enroll_duration_ms"]["p(95)"], "p99_ms": m["enroll_duration_ms"]["p(99)"]}
for key in ("enrollment_attempts", "enrollment_committed", "enrollment_section_full", "enrollment_queue_full", "enrollment_logical_errors"):
    stats["logical_registration"][key] = m.get(key, {}).get("count", 0)
stats["per_endpoint_ms"]["POST /enrollments"] = {"p95": stats["logical_registration"]["p95_ms"]}
(RESULTS / "stats.json").write_text(json.dumps(stats, indent=2, ensure_ascii=False))
"""
    if s.startswith("# 13."):
        s = s.replace('f"k6 run -q', 'f"k6 run {queue_arg()} -q')
        s = s.replace('    ok = d["p(95)"]', '    ok = en["p(95)"]').replace('and d["p(99)"]', 'and en["p(99)"]')
        s = s.replace('    ok = en["p(95)"]', '    attempts = m["enrollment_attempts"]["count"]\n    err = 100 * m.get("enrollment_logical_errors", {}).get("count", 0) / attempts\n    ok = en["p(95)"]')
        s = s.replace('"Đăng ký p95 (ms)": round(en["p(95)"]),', '"Đăng ký p95 (ms)": round(en["p(95)"]), "Đăng ký p99 (ms)": round(en["p(99)"]), "Đăng ký thành công/s": round(m.get("enrollment_committed", {}).get("rate", 0), 2), "Từ chối 429": int(m.get("enrollment_queue_full", {}).get("count", 0)),')
    return s

def verify_outputs(results):
    comparison = json.loads((results / "comparison.json").read_text())
    if any(row["invariant_1000"] != "PASS" or row["invariant_sweep"] is False
           or row.get("processing", 0) for row in comparison):
        raise RuntimeError("A completed experiment failed data invariants.")

if __name__ == "__main__":
    selection = argparse.ArgumentParser(add_help=False)
    selection.add_argument("--experiment", type=int, choices=range(1, 5), required=True)
    selected, rest = selection.parse_known_args()
    EXPERIMENT = selected.experiment
    sys.argv = [sys.argv[0], *rest]
    pipeline.make_notebook = make
    pipeline.report = verify_outputs
    raise SystemExit(pipeline.main())
