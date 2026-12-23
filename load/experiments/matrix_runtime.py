# Runs after the Kaggle skill's pinned environment setup.
import base64
import concurrent.futures
from contextlib import ExitStack
import hashlib
import math
import re
import threading
import urllib.error
import urllib.request
import zipfile

import psutil

FIXTURE = WORK / "matrix-fixture"
DB = "matrix_run"
TEMPLATE = "matrix_template"
CORES = sorted(os.sched_getaffinity(0))
assert len(CORES) == 4, CORES


def command(arguments, *, env=None, cwd=None):
    result = subprocess.run(arguments, env=env, cwd=cwd, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{arguments[0]} exited {result.returncode}: {result.stderr[-2500:]}")
    return result.stdout


def psql(db, *options):
    return command(["psql", "-X", "-U", "dkhp_app", "-d", db, "-v", "ON_ERROR_STOP=1", *options],
                   env=PG_ENV)


def extract(archive, directory):
    data = base64.b64decode(archive["zip_b64"], validate=True)
    assert hashlib.sha256(data).hexdigest() == archive["sha256"]
    work = WORK / "matrix.zip"
    work.write_bytes(data)
    with zipfile.ZipFile(work) as zipped:
        zipped.extractall(directory)
    work.unlink()


def prepare():
    extract(BENCH_FIXTURES, FIXTURE)
    accounts = FIXTURE / "load/k6/accounts.json"
    accounts.write_text(accounts.read_text(encoding="utf-8-sig"), encoding="utf-8")
    for script in (FIXTURE / "docker/initdb").glob("*.sh"):
        script.write_text(script.read_text())
    command(["apt-get", "install", "-y", "-qq", "nginx"],
            env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"})
    command(["service", "postgresql", "start"])
    sql = f"CREATE ROLE dkhp_app LOGIN SUPERUSER PASSWORD '{OWNER_PASSWORD}';"
    role_sql = WORK / "matrix-owner.sql"
    role_sql.write_text(sql)
    role_sql.chmod(0o644)
    try:
        command(["runuser", "-u", "postgres", "--", "psql", "-v", "ON_ERROR_STOP=1", "-f", str(role_sql)])
    finally:
        role_sql.unlink(missing_ok=True)
    psql("postgres", "-c", f"CREATE DATABASE {TEMPLATE} OWNER dkhp_app")
    for schema in sorted((FIXTURE / "docker/initdb").glob("*.sql")):
        psql(TEMPLATE, "-q", "-f", str(schema))
    role_env = {**PG_ENV, "POSTGRES_USER": "dkhp_app", "POSTGRES_DB": TEMPLATE,
                "DB_USER": "dkhp_api", "DB_PASSWORD": API_DB_PASSWORD}
    for script in sorted((FIXTURE / "docker/initdb").glob("*.sh")):
        command(["sh", str(script)], env=role_env)
    psql(TEMPLATE, "-q", "-v", f"pw={STUDENT_PASSWORD}", "-v", "students=1000",
         "-v", "period_status=OPEN", "-f", str(FIXTURE / "docker/seed/seed_dev.sql"))
    psql(TEMPLATE, "-q", "-f", str(FIXTURE / "history.sql"))
    accounts_data = json.loads(accounts.read_text())
    assert len(accounts_data) >= 1000 and len({a["code"] for a in accounts_data[:1000]}) == 1000

    jars = {}
    for key, bundle in BUILDS.items():
        src = WORK / "matrix-builds" / key
        extract(bundle, src)
        wrapper = src / "mvnw"
        wrapper.write_text(wrapper.read_text())
        print(f"Building backend {key}", flush=True)
        command(["sh", "mvnw", "-B", "-ntp", "-q", "-DskipTests", "package"], cwd=src)
        jars[key] = next((src / "target").glob("course-registration-*.jar"))
    return jars, accounts_data


def http(method, path, payload=None, token=None, key=None, *, port=8080):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if key:
        headers["Idempotency-Key"] = key
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/v1{path}",
                                 data=json.dumps(payload).encode() if payload is not None else None,
                                 headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, json.loads(response.read() or b"null"), response.headers
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"null"), error.headers


def wait_health(process, port):
    for _ in range(80):
        if process.poll() is not None:
            raise RuntimeError(f"Service on port {port} exited with {process.returncode}.")
        try:
            if http("GET", "/health", port=port)[0] == 200:
                return
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    raise RuntimeError(f"Service on port {port} failed readiness.")


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def start(stack, argv, out, name, env=None):
    log = stack.enter_context((out / f"{name}.log").open("w"))
    process = subprocess.Popen(argv, env=env, stdout=log, stderr=subprocess.STDOUT)
    stack.callback(stop, process)
    return process


def services(stack, jar, bits, mode, folder):
    split, bcrypt = (bits[3] == "1", bits[4] == "1") if bits != "phase1" else (False, False)
    variables = {**os.environ,
                 "DB_URL": f"jdbc:postgresql://127.0.0.1:5432/{DB}",
                 "DB_USER": "dkhp_api", "DB_PASSWORD": API_DB_PASSWORD,
                 "JWT_SECRET": JWT_SECRET, "SERVER_ADDRESS": "127.0.0.1",
                 "HEALTH_ALLOWED_IPS": "127.0.0.1,::1",
                 "RATE_LIMIT_IP": "100000000", "RATE_LIMIT_ACCOUNT": "100000000",
                 "RATE_LIMIT_LOGIN": "100000000",
                 "AUTH_BCRYPT_ENABLED": str(bcrypt).lower(), "AUTH_BCRYPT_MAX_CONCURRENT": "8",
                 "AUTH_BCRYPT_QUEUE_CAPACITY": "16", "AUTH_BCRYPT_MAX_WAIT": "200ms",
                 "APP_EXPERIMENTAL_QUEUE": str(mode == "queue").lower()}
    layout = [("registration", 8081, CORES[2:], 10, "1g"), ("login", 8082, CORES[:2], 10, "1g")] if split else [
        ("combined", 8081, CORES, 20, "2g")]
    started = {}
    for name, port, cores, pool, heap in layout:
        argv = ["taskset", "-c", ",".join(map(str, cores)), "java", f"-Xmx{heap}",
                f"-XX:ActiveProcessorCount={len(cores)}", "-jar", str(jar)]
        config = {**variables, "SERVER_PORT": str(port), "DB_POOL_SIZE": str(pool)}
        started[name] = start(stack, argv, folder, name, config)
        assert os.sched_getaffinity(started[name].pid) <= set(CORES)
    for name, port, cores, _, _ in layout:
        wait_health(started[name], port)
        assert os.sched_getaffinity(started[name].pid) == set(cores)
    conf = folder / "nginx.conf"
    login_port = 8082 if split else 8081
    conf.write_text(f"""
pid {folder / 'nginx.pid'};
error_log {folder / 'nginx-error.log'};
worker_processes 1;
events {{ worker_connections 8192; }}
http {{
    access_log off;
    upstream login {{ server 127.0.0.1:{login_port}; keepalive 128; }}
    upstream registration {{ server 127.0.0.1:8081; keepalive 128; }}
    server {{
        listen 127.0.0.1:8080;
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header Connection "";
        proxy_read_timeout 65s;
        location = /api/v1/auth/login {{ proxy_pass http://login; }}
        location / {{ proxy_pass http://registration; }}
    }}
}}
""")
    proxy = start(stack, ["nginx", "-c", str(conf), "-g", "daemon off;"], folder, "nginx")
    wait_health(proxy, 8080)
    return {name: process.pid for name, process in started.items()}


def login(code):
    start_time = time.monotonic()
    status, body, _ = http("POST", "/auth/login", {"code": code, "password": STUDENT_PASSWORD})
    if status != 200 or not body.get("accessToken"):
        raise RuntimeError(f"Fixture login returned HTTP {status}")
    return body["accessToken"], 1000 * (time.monotonic() - start_time)


def smoke_probe(mode, bcrypt):
    token, _ = login("SV00001")
    assert http("GET", "/me", token=token)[0] == 200
    if bcrypt:
        with concurrent.futures.ThreadPoolExecutor(max_workers=64) as pool:
            attempts = list(pool.map(lambda index: http(
                "POST", "/auth/login",
                {"code": f"SV{index:05d}", "password": STUDENT_PASSWORD}), range(1, 129)))
        busy = [(body, headers) for status, body, headers in attempts if status == 503]
        assert busy and all(body["code"] == "BCRYPT_BUSY" and headers.get("Retry-After") == "1"
                            for body, headers in busy), "Could not observe bounded BCrypt"
        assert all(status in (200, 503) for status, _, _ in attempts)
    payload = {"sectionId": 1} if mode == "queue" else {"sectionIds": [1]}
    endpoint = "/enrollments/queue" if mode == "queue" else "/enrollments"

    def enroll():
        status, body, headers = http("POST", endpoint, payload, token, "matrix-smoke")
        if mode != "queue":
            return status, body, headers.get("X-Idempotent-Replay") == "true"
        assert status == 202, status
        path = body["statusUrl"].removeprefix("/api/v1")
        other, _ = login("SV00002")
        assert http("GET", path, token=other)[0] == 404
        for _ in range(100):
            status, result, _ = http("GET", path, token=token)
            if status != 202:
                assert status == 200, status
                return result["status"], result["body"], result["replayed"]
            time.sleep(0.05)
        raise RuntimeError("Smoke queue did not settle")

    status, body, replayed = enroll()
    assert status == 201 and not replayed, (status, body)
    again, replay_body, replay_flag = enroll()
    assert again == 201 and replay_body == body and replay_flag
    enrollment_id = body["items"][0]["enrollmentId"]
    assert http("DELETE", f"/enrollments/{enrollment_id}", token=token)[0] == 204
    return True


def invariants(folder):
    result = psql(DB, "-f", str(FIXTURE / "docker/verify/invariants.sql"))
    (folder / "invariants.txt").write_text(result)
    pairs = re.findall(r"(?ms)^\[([a-g])\] .*?\((\d+) rows?\)", result)
    counts = {label: int(value) for label, value in pairs}
    assert len(pairs) == 7 and set(counts) == set("abcdefg"), "Missing SQL invariant output"
    processing = int(psql(DB, "-Atc", "SELECT count(*) FROM idempotency_record WHERE state = 'PROCESSING'"))
    return {"passed": not any(counts.values()) and processing == 0,
            "rows": counts, "processing": processing}


def sample_resources(pids, quit_sampling, samples):
    processes = {name: psutil.Process(pid) for name, pid in pids.items()}
    for process in processes.values():
        process.cpu_percent()
    psutil.cpu_percent()
    while not quit_sampling.wait(1):
        samples.setdefault("host", []).append((psutil.cpu_percent(), psutil.virtual_memory().used))
        for name, process in processes.items():
            samples.setdefault(name, []).append((process.cpu_percent(), process.memory_info().rss))


def run_one(index, bits, vus, mode, jars, accounts):
    folder = OUT_DIR / f"{index:02d}-{bits}-{vus}-{mode}"
    folder.mkdir(exist_ok=False)
    psql("postgres", "-c", f"CREATE DATABASE {DB} TEMPLATE {TEMPLATE}")
    key = bits if bits == "phase1" else bits[:3]
    preissued_path = FIXTURE / "load/k6/preissued.json"
    smoke = MANIFEST["profile"] == "smoke"
    boot = None
    samples = {}
    try:
        with ExitStack() as stack:
            pids = services(stack, jars[key], bits, mode, folder)
            probe = smoke_probe(mode, bits != "phase1" and bits[4] == "1") if smoke else None
            if mode == "prelogin":
                started = time.monotonic()
                with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                    issued = list(pool.map(lambda account: login(account["code"]), accounts[:vus]))
                boot = {"seconds": time.monotonic() - started,
                        "p95_ms": sorted(latency for _, latency in issued)[math.ceil(vus * .95) - 1]}
                preissued_path.write_text(json.dumps([token for token, _ in issued]))
                preissued_path.chmod(0o600)
            ramp, hold = (2, 4) if smoke else (30, 60)
            summary_path = folder / "summary.json"
            is_forced = bits == "phase1" or bits[5] == "0"
            env = {**os.environ, "BASE_URL": BASE_URL, "STUDENT_PASSWORD": STUDENT_PASSWORD,
                   "VUS": str(vus), "RAMP": f"{ramp}s", "HOLD": f"{hold}s",
                   "SEED": str(6287 + MANIFEST["block"]),
                   "LOGIN_EVERY_ITERATION": str(is_forced).lower(),
                   "PRELOGIN": str(int(mode == "prelogin")),
                   "ENROLLMENT_QUEUE": str(int(mode == "queue")),
                   "HOT_SECTION": str(int(mode in ("queue", "queue_control")))}
            exit_sampler = threading.Event()
            sampler = threading.Thread(target=sample_resources, args=(pids, exit_sampler, samples))
            sampler.start()
            start_time = time.monotonic()
            try:
                command(["k6", "run", "--quiet", "--summary-export", str(summary_path),
                         "load/k6/matrix.js"], cwd=FIXTURE, env=env)
            finally:
                exit_sampler.set()
                sampler.join()
            measured_seconds = time.monotonic() - start_time
        validation = invariants(folder)
    finally:
        preissued_path.unlink(missing_ok=True)
        psql("postgres", "-c", f"DROP DATABASE {DB} WITH (FORCE)")
    metrics = json.loads(summary_path.read_text())["metrics"]

    def metric(key, item, default=0):
        return metrics.get(key, {}).get(item, default)

    count = metric("enrollment_committed", "count")
    requests = metric("logical_requests", "count")
    errors = metric("logical_errors", "count")
    assert requests > 0 and metric("iteration_duration", "p(95)") > 0
    total_latency = [metric("http_req_duration", f"p({q})", None) for q in (95, 99)]
    enroll_latency = [metric("enrollment_ms", f"p({q})", None) for q in (95, 99)]
    throughput = count / measured_seconds
    row = {"config": bits, "vus": vus, "mode": mode, "invariants": validation, "smoke_probe": probe,
           "committed": count, "committed_s": throughput,
           "attempted": metric("enrollment_attempts", "count"),
           "idempotent_replays": metric("enrollment_replayed", "count"),
           "measured_seconds": measured_seconds, "prelogin": boot,
           "total_seconds": measured_seconds + (boot["seconds"] if boot else 0),
           "p95_ms": total_latency[0], "p99_ms": total_latency[1],
           "enroll_p95_ms": enroll_latency[0], "enroll_p99_ms": enroll_latency[1],
           "login_p95_ms": metric("login_duration_ms", "p(95)", None),
           "auth_vu_pct": 100 * metric("vus_authenticated", "count") / vus,
           "logical_requests": requests, "errors": errors, "error_pct": 100 * errors / requests,
           "status_429": metric("status_429", "count"), "queue_429": metric("queue_429", "count"),
           "bcrypt_busy": metric("bcrypt_busy", "count"), "timeout": metric("timeout", "count"),
           "resources": {name: {"cpu_mean_pct": sum(x[0] for x in values) / len(values),
                                "cpu_peak_pct": max(x[0] for x in values),
                                "memory_peak_bytes": max(x[1] for x in values)}
                         for name, values in samples.items() if values}}
    row["qc"] = bool(validation["passed"] and count > 0 and row["p95_ms"] is not None
                     and row["p99_ms"] is not None and row["p95_ms"] < 3000
                     and row["p99_ms"] < 5000 and row["error_pct"] < 10)
    (folder / "stats.json").write_text(json.dumps(row, indent=2) + "\n")
    return row


jars, accounts = prepare()
(OUT_DIR / "manifest.json").write_text(json.dumps(MANIFEST, indent=2) + "\n")
(OUT_DIR / "environment.json").write_text(json.dumps(
    {"versions": versions, "cpu_model": cpu_model, "cpu_quota": cpu_quota,
     "cores": CORES, "ram_bytes": psutil.virtual_memory().total}, indent=2) + "\n")
results = []
for index, (bits, vus, mode) in enumerate(MANIFEST["jobs"], 1):
    print(f"Running {index}/{len(MANIFEST['jobs'])} {bits} {vus} {mode}", flush=True)
    results.append(run_one(index, bits, vus, mode, jars, accounts))
    (OUT_DIR / "matrix.json").write_text(json.dumps(results, indent=2) + "\n")
