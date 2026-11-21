"""Build a Kaggle notebook from the repo's benchmark and isolated source snapshots."""
import base64
import hashlib
import io
import json
from pathlib import Path
import subprocess
import zipfile

PHASE1 = "8ae5d7ea4e0adc9c9bbb4c0a87f64b7b548d9495"
BUILD_FILES = {"pom.xml", "mvnw", ".mvn/wrapper/maven-wrapper.properties",
               ".mvn/wrapper/maven-wrapper.jar", "src/main/resources/application.yml"}
FIXTURES = ("docker/initdb", "docker/seed/seed_dev.sql", "docker/verify/invariants.sql", "load/k6")
LEVELS = list(range(50, 501, 50))


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def paths(data):
    return set(data.decode().split("\0")) - {""}


def app_file(name):
    return name in BUILD_FILES or (name.startswith("src/main/java/") and name.endswith(".java"))


def snapshot(repo, commit=None):
    if commit:
        names = paths(git(repo, "ls-tree", "-r", "--name-only", "-z", commit))
        return {name: git(repo, "show", f"{commit}:{name}") for name in sorted(names) if app_file(name)}
    names = paths(git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard"))
    files = {}
    for name in sorted(filter(app_file, names)):
        path = repo / name
        if path.is_symlink() or not path.resolve().is_relative_to(repo):
            raise ValueError(f"Unsupported symlink in source snapshot: {name}")
        if path.is_file():
            files[name] = path.read_bytes()
    return files


def bundle(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(files.items()):
            item = zipfile.ZipInfo(name)
            archive.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    data = stream.getvalue()
    return {"zip_b64": base64.b64encode(data).decode(), "sha256": hashlib.sha256(data).hexdigest()}


def make_notebook(repo, revision, include_phase1=False, smoke=False):
    base = git(repo, "rev-parse", "--verify", f"{revision}^{{commit}}").decode().strip()
    head = git(repo, "rev-parse", "HEAD").decode().strip()
    sources = {"control": (base, snapshot(repo, base)), "candidate": (head, snapshot(repo))}
    if include_phase1:
        sources = {"phase1": (PHASE1, snapshot(repo, PHASE1)), **sources}
    fixture_names = paths(git(repo, "ls-tree", "-r", "--name-only", "-z", PHASE1, "--", *FIXTURES))
    fixtures = {name: git(repo, "show", f"{PHASE1}:{name}") for name in fixture_names}
    if smoke:
        script = "load/k6/full_scenario.js"
        original = fixtures[script]
        fixtures[script] = original.replace(b"duration: '30s'", b"duration: '2s'").replace(
            b"duration: '60s'", b"duration: '4s'")
        assert fixtures[script] != original
    for name, (_, files) in sources.items():
        required = BUILD_FILES - {".mvn/wrapper/maven-wrapper.jar"}
        if missing := required - files.keys():
            raise ValueError(f"{name} snapshot missing {sorted(missing)}")

    # Use the maintained repo notebook for JVM setup, metrics and SQL checks.
    repo_notebook = json.loads(git(repo, "show", "HEAD:load/notebooks/loadtest_kaggle.ipynb"))
    originals = {}
    for cell in repo_notebook["cells"]:
        if cell["cell_type"] == "code":
            source = "".join(cell["source"])
            marker, separator, _ = source.splitlines()[0].partition(".")
            if separator and marker.removeprefix("# ").isdigit():
                originals[int(marker.removeprefix("# "))] = source
    cells = []

    def add(source):
        compile(source, "<kaggle notebook cell>", "exec")
        cells.append({"cell_type": "code", "metadata": {}, "source": source.splitlines(keepends=True),
                      "execution_count": None, "outputs": []})

    profile = "smoke" if smoke else "phase1"
    add(originals[1].replace("VUS = 1000", f"VUS = {5 if smoke else 1000}", 1))
    add(originals[3] + '''
def snapshot_packages(packages, version, pool):
    files = []
    for package in packages:
        filename = f"{package}_{version}_amd64.deb"
        target = WORK / filename
        sh(f"curl -fLsS --retry 3 --max-time 180 -o {target} {pool}/{filename}")
        files.append(str(target))
    return files

pg_debs = snapshot_packages(
    ["postgresql-16", "postgresql-client-16", "libpq5"], "16.15-0ubuntu0.24.04.1",
    "https://snapshot.ubuntu.com/ubuntu/20261028T193240Z/pool/main/p/postgresql-16")
java_home = "/usr/lib/jvm/java-21-openjdk-amd64"
java_path = java_home + "/bin/java"
java_line = sh(f"{java_path} -version 2>&1 | head -1", show=False).stdout
java_debs = []
if '"21.0.12"' not in java_line:
    java_packages = ["openjdk-21-jdk-headless", "openjdk-21-jre-headless"]
    for name in ("openjdk-21-jdk", "openjdk-21-jre"):
        installed = sh("dpkg-query -W -f='${db:Status-Status}' " + name, show=False, check=False)
        if installed.stdout.strip() == "installed":
            java_packages.append(name)
    java_debs = snapshot_packages(
        java_packages, "21.0.12+8-1~24.04",
        "https://snapshot.ubuntu.com/ubuntu/20260915T000000Z/pool/main/o/openjdk-21")
sh("service postgresql stop", check=False)
sh("DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --allow-downgrades " + " ".join(pg_debs + java_debs))
os.environ.update(JAVA_HOME=java_home, PATH=java_home + "/bin:" + os.environ["PATH"])
versions = sh("java -version 2>&1 | head -1; k6 version; psql --version; /usr/lib/postgresql/16/bin/postgres --version", show=False).stdout
print(versions)
assert '"21.0.12"' in versions and f"k6 v{K6_VERSION} " in versions, versions
assert "psql (PostgreSQL) 16.15 " in versions and "postgres (PostgreSQL) 16.15 " in versions, versions
assert os.cpu_count() == 4, f"Expected 4 Kaggle vCPUs, got {os.cpu_count()}"
cpu_info = pathlib.Path("/proc/cpuinfo").read_text()
cpu_model = next((line.split(":", 1)[1].strip() for line in cpu_info.splitlines() if line.startswith("model name")), "unknown")
quota_file = pathlib.Path("/sys/fs/cgroup/cpu.max")
cpu_quota = quota_file.read_text().strip() if quota_file.exists() else ""
if cpu_quota:
    quota, period = cpu_quota.split()
    assert quota == "max" or int(quota) == 4 * int(period), cpu_quota
print("CPU:", cpu_model, "quota:", cpu_quota)
''')

    fixture_bundle = bundle(fixtures)
    encoded = {name: {**bundle(files), "commit": commit} for name, (commit, files) in sources.items()}
    payload = {name: {**value, "fixture_sha256": fixture_bundle["sha256"]} for name, value in encoded.items()}
    manifest = {
        "profile": profile,
        "fixture_ref": PHASE1,
        "fixture_sha256": fixture_bundle["sha256"],
        "variants": {name: {k: v for k, v in value.items() if k != "zip_b64"} for name, value in payload.items()},
    }
    add(f'''
import base64, hashlib, io, zipfile
SOURCE = {encoded!r}
FIXTURES = {fixture_bundle!r}
MANIFEST = {manifest!r}

def extract(bundle, directory):
    data = base64.b64decode(bundle["zip_b64"], validate=True)
    assert hashlib.sha256(data).hexdigest() == bundle["sha256"]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(directory)

for name, bundle in SOURCE.items():
    source = WORK / name
    source.mkdir()
    extract(bundle, source)
    extract(FIXTURES, source)
    sh(r"sed -i 's/\\r$//' mvnw docker/initdb/*.sh; sed -i '1s/^\\xef\\xbb\\xbf//' load/k6/accounts.json", cwd=source)
    sh("sh ./mvnw -B -ntp -q -DskipTests package", cwd=source)
print("Build complete", json.dumps(MANIFEST))
(OUT_DIR / "manifest.json").write_text(json.dumps(MANIFEST, indent=2))
''')
    for name in sources:
        add(f'''
VARIANT = {name!r}
SRC = WORK / VARIANT
GIT_HASH = SOURCE[VARIANT]["commit"][:7]
RESULTS = OUT_DIR / VARIANT
CHARTS = RESULTS / "charts"
CHARTS.mkdir(parents=True, exist_ok=True)
JAR = next((SRC / "target").glob("course-registration-*.jar"))
print("Starting", VARIANT, GIT_HASH, SOURCE[VARIANT]["sha256"])
''')
        for step in (4, 6, 7, 8, 9, 11, 13):
            if smoke and step == 13:
                continue
            code = originals[step]
            if step == 7:
                code += '\nassert k6.returncode in (0, 99), (k6.returncode, k6.stderr[-1500:])\n'
            if step == 9:
                code += '''
stats["environment"].update(variant=VARIANT, source_sha256=SOURCE[VARIANT]["sha256"],
                            fixture_sha256=FIXTURES["sha256"], profile=MANIFEST["profile"], cpu_model=cpu_model)
(RESULTS / "stats.json").write_text(json.dumps(stats, indent=2, ensure_ascii=False))
'''
            if step == 11:
                code += '\nassert set(verdict) == set("abcdefg"), verdict\n'
            if step == 13:
                sample_line = '    m = json.loads(out.read_text())["metrics"]'
                assert sample_line in code
                code = code.replace(sample_line, '    assert r.returncode in (0, 99), (r.returncode, r.stderr[-1500:])\n' + sample_line)
            add(code)
        add('''
app.terminate()
app.wait(timeout=30)
app_log.close()
sh("su postgres -c 'dropdb --if-exists dkhp' && su postgres -c \\"psql -v ON_ERROR_STOP=1 -c 'DROP ROLE IF EXISTS dkhp_api; DROP ROLE IF EXISTS dkhp_app;'\\\"")
''')
    add(f'''
import csv
levels = {([] if smoke else LEVELS)!r}
comparison = []
for name in SOURCE:
    folder = OUT_DIR / name
    stats = json.loads((folder / "stats.json").read_text())
    inv = json.loads((folder / "invariants.json").read_text())
    sweep = list(csv.DictReader((folder / "sweep.csv").open())) if levels else []
    assert [int(row["VU"]) for row in sweep] == levels, sweep
    comparison.append({{
        "variant": name, "p95_ms": stats["latency_ms"]["p95"], "p99_ms": stats["latency_ms"]["p99"],
        "enroll_p95_ms": stats["per_endpoint_ms"]["POST /enrollments"]["p95"],
        "login_p95_ms": stats["login_ms"]["p95"], "req_s": stats["throughput_avg_rps"],
        "requests": stats["total_requests"], "errors_pct": stats["error_rate_excl_business_pct"],
        "invariant_1000": inv["result"], "invariant_sweep": all(row["Bất biến"] == "PASS" for row in sweep) if sweep else None,
        "processing": inv["idempotency_processing"],
    }})
print(json.dumps(comparison, ensure_ascii=False))
(OUT_DIR / "comparison.json").write_text(json.dumps(comparison, indent=2, ensure_ascii=False))
''')
    metadata = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                "language_info": {"name": "python"}}
    return {"nbformat": 4, "nbformat_minor": 4, "metadata": metadata, "cells": cells}, manifest
