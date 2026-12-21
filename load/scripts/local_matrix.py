"""Run short, isolated k6 trials against disposable PostgreSQL. Requires JDK 21, Maven and k6."""
import argparse
import csv
import json
from pathlib import Path
import subprocess

CASES = {
    "control": ("batch", ["-Dapp.enrollment.batch=false"]),
    "batch": ("batch", []),
    "single": ("hot", []),
    "queue": ("queue", ["-Pqueue-bench", "-Dapp.experimental.queue=true"]),
    "atomic": ("hot", ["-Dapp.enrollment.atomic-single=true"]),
    "platform": ("distributed", []),
    "virtual": ("distributed", ["-Dspring.threads.virtual.enabled=true"]),
    "read": ("read", []),
    "cache": ("read", ["-Dapp.cache.sections=true"]),
    **{f"pool{size}": ("distributed", [f"-Dspring.datasource.hikari.maximum-pool-size={size}"])
       for size in (8, 16, 20, 32, 48)},
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("cases", nargs="*", default=list(CASES))
    parser.add_argument("--vus", type=int, default=32)
    parser.add_argument("--ramp", default="1s")
    parser.add_argument("--hold", default="4s")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.vus <= 1000 or args.trials < 1 or set(args.cases) - CASES.keys():
        parser.error("Check cases, VUs (1..1000) and trials")
    args.output.mkdir(parents=True, exist_ok=False)
    with (args.output / "measurements.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["case", "trial", "vus", "ramp", "hold", "req_s", "enroll_s", "http_p95", "http_p99", "enroll_p95", "error_rate"])
        for name in args.cases:
            mode, flags = CASES[name]
            print(name, flush=True)
            with (args.output / f"{name}.log").open("w") as log:
                subprocess.run(["mvn", "-B", "-ntp", "-Dtest=HttpLoadTest", "-Dk6=true", f"-Dmodes={mode}",
                                f"-Dvus={args.vus}", f"-Dramp={args.ramp}", f"-Dhold={args.hold}", f"-Drepeats={args.trials}",
                                *flags, "test"], stdout=log, stderr=subprocess.STDOUT, check=True)
            for trial in range(1, args.trials + 1):
                raw = Path(f"target/k6-{mode}-{trial}.json").read_bytes()
                (args.output / f"{name}-{trial}.json").write_bytes(raw)
                m = json.loads(raw)["metrics"]
                latency = m["http_req_duration"]
                writer.writerow([name, trial, args.vus, args.ramp, args.hold, m["http_reqs"]["rate"],
                                 m.get("registrations_completed", {}).get("rate", 0),
                                 latency["p(95)"], latency["p(99)"], m.get("enroll_duration_ms", {}).get("p(95)"),
                                 m["error_rate"]["value"]])
                stream.flush()


if __name__ == "__main__":
    main()
