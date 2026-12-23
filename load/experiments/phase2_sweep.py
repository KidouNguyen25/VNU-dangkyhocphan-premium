# Runs only inside a disposable Kaggle notebook. The API URL is fixed to the local process.
import csv
import re
import subprocess

assert BASE_URL == "http://127.0.0.1:8080/api/v1"
levels = [50, 100, 300, 500, 1000, 2000, 5000, 10000]
rows = []
for level in levels:
    for trial in range(1, 4):
        sh('psql -U dkhp_app -d dkhp -v ON_ERROR_STOP=1 -q -c "TRUNCATE enrollment, idempotency_record RESTART IDENTITY; '
           'UPDATE section SET enrolled_count = 0"', env=PG_ENV, show=False)
        mode = "d6" if level == 10000 else "full"
        summary = RESULTS / f"phase2-{level}-{trial}.json"
        command = ["k6", "run", "--quiet", "--no-usage-report", "-e", f"VUS={level}", "-e", f"MODE={mode}",
                   "-e", f"BASE_URL={BASE_URL}", "-e", f"STUDENT_PASSWORD={STUDENT_PASSWORD}",
                   "--summary-export", str(summary), "load/k6/full_scenario.js"]
        with (RESULTS / f"phase2-{level}-{trial}.log").open("w") as log:
            runner = subprocess.Popen(command, cwd=SRC, stdout=log, stderr=subprocess.STDOUT)
            api_process = psutil.Process(app.pid)
            api_process.cpu_percent()
            cpu, rss = [], []
            while runner.poll() is None:
                time.sleep(1)
                cpu.append(api_process.cpu_percent())
                rss.append(api_process.memory_info().rss / 2**20)
        assert runner.returncode in (0, 99), (level, trial, runner.returncode)
        metrics = json.loads(summary.read_text())["metrics"]
        output = sh("psql -U dkhp_app -d dkhp -v ON_ERROR_STOP=1 -f docker/verify/invariants.sql",
                    env=PG_ENV, cwd=SRC, show=False).stdout
        checks = [int(v) for v in re.findall(r"\((\d+) rows?\)", output)]
        assert checks == [0] * 7, (level, trial, checks)
        duration = metrics["http_req_duration"]
        count = int(metrics["http_reqs"]["count"])
        errors = metrics["error_rate"]["value"]
        valid = mode != "d6" or (count == 50000 and metrics["iterations"]["count"] == 10000)
        passed = valid and errors < .01 and duration["p(95)"] < 3000 and duration["p(99)"] < 5000
        rows.append({"VU": level, "trial": trial, "requests": count, "req/s": metrics["http_reqs"]["rate"],
                     "p50": duration["med"], "p95": duration["p(95)"], "p99": duration["p(99)"],
                     "enroll_p95": metrics.get("enroll_duration_ms", {}).get("p(95)"),
                     "registrations/s": metrics.get("registrations_completed", {}).get("rate", 0),
                     "error_rate": errors, "java_cpu_avg": sum(cpu) / max(len(cpu), 1),
                     "java_rss_peak_mb": max(rss, default=0), "Bất biến": "PASS",
                     "Đạt QC": "ĐẠT" if passed else "KHÔNG ĐẠT"})
        with (RESULTS / "sweep.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print(rows[-1], flush=True)
