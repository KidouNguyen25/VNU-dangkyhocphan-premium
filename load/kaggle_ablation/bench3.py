# Vòng 3: tinh chỉnh JVM, luồng, log và pool trên Kaggle 4 vCPU, full_scenario.js (cách đo pha 1), 1000 VU.
# Gốc vòng 3 = cấu hình tốt nhất vòng 2 (V+B trên Q+C+S): LOGIN_VERIFY_CACHE_TTL_MS=600000, hash cost 8, BCRYPT_COST=8,
# TOMCAT_THREADS_MAX=100, DB_CONNECTION_TIMEOUT_MS=2000, CACHE_TTL_MS=3000.
#   J  JVM ParallelGC, heap cố định     -XX:+UseParallelGC -Xms2g                    (tắt: G1 mặc định, -Xmx2g)
#   T  virtual threads (Java 21)        SPRING_THREADS_VIRTUAL_ENABLED=true          (tắt: luồng thường)
#   G  bỏ log mỗi request               LOGGING_LEVEL_VN_EDU_VNU_REGISTRATION_API=WARN (tắt: INFO, một dòng mỗi request)
#   P  pool DB nhỏ hơn                  DB_POOL_SIZE=10                              (tắt: 20)
import os, sys, json, time, random, shutil, secrets, pathlib, subprocess, platform, re, statistics
import urllib.request

REPO_URL = "https://github.com/tohuy2710/VNU-dangkyhocphan-premium.git"
BRANCH = "feature/duckysayhello"
OLD_SQL_COMMIT = "383a270"     # EnrollmentRepositoryImpl trước khi gộp truy vấn
K6_VERSION = "0.54.0"
VUS = 1000
STUDENTS = 1000
REPS = int(os.environ.get("REPS", "3"))
SEED = 20261217

WORK = pathlib.Path("/tmp/dkhp"); SRC = WORK / "src"; OUT = pathlib.Path("/kaggle/working/ablation3")
OUT.mkdir(parents=True, exist_ok=True); WORK.mkdir(parents=True, exist_ok=True)
STUDENT_PASSWORD = "LoadTest2026"
OWNER_PASSWORD = secrets.token_hex(12); API_DB_PASSWORD = secrets.token_hex(12); JWT_SECRET = secrets.token_urlsafe(48)
BASE_URL = "http://127.0.0.1:8080/api/v1"
PG_ENV = {**os.environ, "PGHOST": "127.0.0.1", "PGPASSWORD": OWNER_PASSWORD}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def sh(cmd, check=True, env=None, cwd=None):
    r = subprocess.run(cmd, shell=True, executable="/bin/bash", text=True, capture_output=True, env=env, cwd=cwd)
    if check and r.returncode:
        raise RuntimeError(f"Lệnh lỗi ({r.returncode}): {cmd}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    return r


# 1. Mã nguồn, công cụ, DB
log("Máy:", platform.platform(), "CPU:", os.cpu_count())
sh(f"git clone -q -b {BRANCH} {REPO_URL} {SRC}")
sh(r"sed -i 's/\r$//' mvnw docker/initdb/*.sh; sed -i '1s/^\xef\xbb\xbf//' load/k6/accounts.json", cwd=SRC)
GIT_HASH = sh("git rev-parse --short HEAD", cwd=SRC).stdout.strip()
log("Commit", GIT_HASH)
sh("apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "
   "openjdk-17-jdk-headless postgresql postgresql-contrib curl > /dev/null")
if not shutil.which("k6"):
    url = f"https://github.com/grafana/k6/releases/download/v{K6_VERSION}/k6-v{K6_VERSION}-linux-amd64.tar.gz"
    sh(f"curl -sL {url} | tar xz -C /tmp && mv /tmp/k6-v{K6_VERSION}-linux-amd64/k6 /usr/local/bin/k6")
sh("pip install -q psutil")
import psutil

sh("service postgresql start && sleep 3")
pathlib.Path("/tmp/role.sql").write_text(f"CREATE ROLE dkhp_app LOGIN SUPERUSER PASSWORD '{OWNER_PASSWORD}';\n")
os.chmod("/tmp/role.sql", 0o644)
sh("su postgres -c 'psql -f /tmp/role.sql' && su postgres -c 'createdb -O dkhp_app dkhp'")
INITDB = SRC / "docker" / "initdb"
for f in sorted(INITDB.glob("*.sql")):
    sh(f"psql -U dkhp_app -d dkhp -v ON_ERROR_STOP=1 -q -f {f.relative_to(SRC)}", env=PG_ENV, cwd=SRC)
role_env = {**PG_ENV, "POSTGRES_USER": "dkhp_app", "POSTGRES_DB": "dkhp", "DB_USER": "dkhp_api", "DB_PASSWORD": API_DB_PASSWORD}
for f in sorted(INITDB.glob("*.sh")):
    sh(f"sh {f.relative_to(SRC)}", env=role_env, cwd=SRC)
sh(f"psql -U dkhp_app -d dkhp -v ON_ERROR_STOP=1 -q -v pw='{STUDENT_PASSWORD}' "
   f"-v students={STUDENTS} -v period_status=OPEN -f docker/seed/seed_dev.sql", env=PG_ENV, cwd=SRC)
sh("psql -U dkhp_app -d dkhp -v ON_ERROR_STOP=1 -q -c \"CREATE EXTENSION IF NOT EXISTS pgcrypto; "
   f"CREATE TABLE acct_hash AS SELECT id, crypt('{STUDENT_PASSWORD}', gen_salt('bf', 10)) AS h10, "
   f"crypt('{STUDENT_PASSWORD}', gen_salt('bf', 8)) AS h8 FROM account WHERE role = 'STUDENT'\"", env=PG_ENV)
log("DB sẵn sàng, hash riêng cho", sh('psql -U dkhp_app -d dkhp -Atc "SELECT count(*) FROM acct_hash"', env=PG_ENV).stdout.strip(), "tài khoản")

# 2. Jar
sh("sh ./mvnw -B -ntp -q -DskipTests package", cwd=SRC)
JAR_NEW = next((SRC / "target").glob("course-registration-*.jar"))
log("Build xong;", sh("java -version 2>&1 | head -1").stdout.strip())

# 3. k6: bọc full_scenario.js để có số 201, 503 và tỷ lệ đăng nhập thành công
(SRC / "load/k6/bench_full.js").write_text("""
import fn, { options as base } from './full_scenario.js';
export const options = Object.assign({}, base, {
  thresholds: Object.assign({}, base.thresholds, {
    'http_reqs{status:201}': ['count>=0'],
    'http_reqs{status:503}': ['count>=0'],
    'checks{check:login status is 200}': ['rate>=0'],
  }),
});
export default fn;
""")

FACTORS = ["J", "T", "G", "P"]
def env_for(on):
    env = {
        "TOMCAT_THREADS_MAX": "100", "DB_CONNECTION_TIMEOUT_MS": "2000", "CACHE_TTL_MS": "3000",
        "LOGIN_GATE_ENABLED": "false", "AUTH_BCRYPT_ENABLED": "false", "LOGIN_BCRYPT_MAX_CONCURRENT": "0", "LOGIN_VERIFY_CACHE_TTL_MS": "600000", "BCRYPT_COST": "8",
        "DB_POOL_SIZE": "10" if "P" in on else "20",
        "SPRING_THREADS_VIRTUAL_ENABLED": "true" if "T" in on else "false",
    }
    if "G" in on:
        env["LOGGING_LEVEL_VN_EDU_VNU_REGISTRATION_API"] = "WARN"
    return env

def jvm_opts(on):
    return ["-XX:+UseParallelGC", "-Xms2g", "-Xmx2g"] if "J" in on else ["-Xmx2g"]

CONFIGS = {"base": set()}
for f in FACTORS: CONFIGS["+" + f] = {f}
CONFIGS["all"] = set(FACTORS)
for f in FACTORS: CONFIGS["all-" + f] = set(FACTORS) - {f}


def raise_nofile():
    import resource
    hard = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
    resource.setrlimit(resource.RLIMIT_NOFILE, (hard, hard))


def start_backend(on):
    jar = JAR_NEW
    env = {**os.environ, "DB_URL": "jdbc:postgresql://127.0.0.1:5432/dkhp", "DB_USER": "dkhp_api", "DB_PASSWORD": API_DB_PASSWORD,
           "JWT_SECRET": JWT_SECRET, "SERVER_ADDRESS": "127.0.0.1", "HEALTH_ALLOWED_IPS": "127.0.0.1,::1",            "TOMCAT_MAX_CONNECTIONS": "20000", "TOMCAT_ACCEPT_COUNT": "2048",
           "RATE_LIMIT_IP": "100000000", "RATE_LIMIT_ACCOUNT": "100000000", "RATE_LIMIT_LOGIN": "100000000", **env_for(on)}
    logf = open(WORK / "app.log", "a")
    p = subprocess.Popen(["java", *jvm_opts(on), "-jar", str(jar)], env=env, stdout=logf, stderr=subprocess.STDOUT, preexec_fn=raise_nofile)
    for _ in range(120):
        try:
            if urllib.request.urlopen(BASE_URL + "/health", timeout=2).status == 200:
                return p
        except Exception:
            time.sleep(1)
    raise RuntimeError("Backend không lên")


def stop_backend(p):
    p.terminate()
    try: p.wait(timeout=30)
    except subprocess.TimeoutExpired: p.kill(); p.wait()


def psql(q):
    return sh(f'psql -U dkhp_app -d dkhp -Atc "{q}"', env=PG_ENV).stdout.strip()


def run_one(name, rep):
    on = CONFIGS[name]
    col = "h8"
    sh('psql -U dkhp_app -d dkhp -q -c "TRUNCATE enrollment, idempotency_record RESTART IDENTITY; UPDATE section SET enrolled_count = 0; '
       f'UPDATE account a SET password_hash = h.{col} FROM acct_hash h WHERE a.id = h.id"', env=PG_ENV)
    p = start_backend(on)
    out = OUT / f"{name}_r{rep}.json"
    cpu = []
    psutil.cpu_percent(None)
    t0 = time.time()
    k6 = subprocess.Popen(
        f"ulimit -n 1048576 2>/dev/null || ulimit -n 65536; k6 run -q -e BASE_URL={BASE_URL} -e STUDENT_PASSWORD='{STUDENT_PASSWORD}' "
        f"-e VUS={VUS} --summary-trend-stats 'avg,med,p(95),p(99),max' --summary-export={out} load/k6/bench_full.js",
        shell=True, executable="/bin/bash", cwd=SRC, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    while k6.poll() is None:
        time.sleep(1); cpu.append(psutil.cpu_percent(None))
    stop_backend(p)
    m = json.loads(out.read_text())["metrics"]
    inv = sh("psql -U dkhp_app -d dkhp -f docker/verify/invariants.sql", env=PG_ENV, cwd=SRC, check=False).stdout
    rows = [int(x) for x in re.findall(r"\((\d+) rows?\)", inv)]
    reqs = m["http_reqs"]; dur = reqs["count"] / reqs["rate"]
    ok201 = m.get("http_reqs{status:201}", {}).get("count", 0)
    db201 = int(psql("SELECT count(*) FROM idempotency_record WHERE response_status = 201"))
    login = m.get("checks{check:login status is 200}", {})
    err = m.get("error_rate", {}).get("passes", 0)
    r = {"config": name, "rep": rep, "on": sorted(on), "duration_s": round(dur, 1), "http_reqs": int(reqs["count"]), "rps": round(reqs["rate"], 1),
         "enroll_ok": int(ok201), "enroll_ok_db": db201, "enroll_ok_per_s": round(ok201 / dur, 2),
         "p50_ms": round(m["http_req_duration"]["med"]), "p95_ms": round(m["http_req_duration"]["p(95)"]), "p99_ms": round(m["http_req_duration"]["p(99)"]),
         "login_p95_ms": round(m["login_duration_ms"]["p(95)"]), "enroll_p95_ms": round(m["enroll_duration_ms"]["p(95)"]),
         "login_ok_pct": round(100 * login.get("value", 0), 2), "login_ok_per_s": round(login.get("passes", 0) / dur, 2), "login_attempts": int(login.get("passes", 0) + login.get("fails", 0)),
         "error_pct": round(100 * err / reqs["count"], 2), "http_503": int(m.get("http_reqs{status:503}", {}).get("count", 0)),
         "cpu_mean": round(statistics.mean(cpu), 1) if cpu else None,
         "invariants": "PASS" if len(rows) == 7 and sum(rows) == 0 else "FAIL",
         "processing_left": int(psql("SELECT count(*) FROM idempotency_record WHERE state = 'PROCESSING'")),
         "k6_exit": k6.returncode, "wall_s": round(time.time() - t0)}
    return r


# 4. Chạy xen kẽ
rng = random.Random(SEED)
results = []
plan = []
for rep in range(1, REPS + 1):
    order = list(CONFIGS); rng.shuffle(order); plan += [(rep, n) for n in order]
log("Tổng", len(plan), "lần chạy")
for i, (rep, name) in enumerate(plan, 1):
    r = run_one(name, rep); results.append(r)
    (OUT / "results.json").write_text(json.dumps({"git_hash": GIT_HASH, "vus": VUS, "cpu": os.cpu_count(), "results": results}, indent=1))
    log(f"[{i}/{len(plan)}] r{rep} {name:7s} đăng ký OK/s={r['enroll_ok_per_s']:7.2f} p95={r['p95_ms']:6d} "
        f"login OK={r['login_ok_pct']:6.2f}% 503={r['http_503']:6d} bất biến={r['invariants']} ({r['wall_s']}s)")

# 5. Tổng hợp: Δ so với gốc (bật riêng) và Δ của bản đủ so với bản thiếu (giữ trong bản ghép), ghép cặp theo lượt lặp
by = {(r["config"], r["rep"]): r for r in results}
def deltas(a, b, key="enroll_ok_per_s"):
    return [by[(a, k)][key] - by[(b, k)][key] for k in range(1, REPS + 1)]
def fmt(ds):
    return f"{statistics.median(ds):+.2f} [{min(ds):+.2f} đến {max(ds):+.2f}]"
lines = ["| Thay đổi | Bật riêng (Δ đăng ký OK/s) | Giữ trong bản đủ (Δ đăng ký OK/s) |", "|---|---|---|"]
for f in FACTORS:
    lines.append(f"| {f} | {fmt(deltas('+' + f, 'base'))} | {fmt(deltas('all', 'all-' + f))} |")
summary = "\n".join(lines)
med = {c: statistics.median([by[(c, k)]["enroll_ok_per_s"] for k in range(1, REPS + 1)]) for c in CONFIGS}
log("\n" + summary)
log("Trung vị đăng ký OK/s:", json.dumps(med))
(OUT / "summary.md").write_text(summary + "\n\nTrung vị: " + json.dumps(med) + "\n")
shutil.copy(WORK / "app.log", OUT / "app.log") if (WORK / "app.log").stat().st_size < 50e6 else None
log("Xong")
