#!/usr/bin/env python3
"""Package, submit and collect a VNU DKHP benchmark through the official Kaggle CLI."""
import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from uuid import uuid4

from notebook import make_notebook


def json_file(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def kaggle(cli, *args, timeout=120):
    command = shutil.which(cli)
    if not command:
        raise ValueError("Kaggle CLI chưa có trong PATH. Xem SKILL.md hoặc truyền --cli.")
    result = subprocess.run([command, "kernels", *args], capture_output=True, text=True, timeout=timeout)
    output = result.stdout.strip()
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or output or f"Kaggle CLI exit {result.returncode}")
    return output


def prepare(args):
    repo = Path(subprocess.check_output(
        ["git", "-C", str(args.repo), "rev-parse", "--show-toplevel"], text=True).strip()).resolve()
    if not re.fullmatch(r"[a-z0-9_-]+", args.owner):
        raise ValueError("--owner phải là username Kaggle.")
    notebook, manifest = make_notebook(repo, args.control_ref, args.replay_phase1, args.smoke)
    nonce = uuid4().hex[:8]
    stamp = datetime.now(timezone.utc).strftime("%y%m%d-%H%M")
    slug = f"vnu-dkhp-load-{stamp}-{nonce}"
    title = f"VNU DKHP Load {stamp} {nonce}"
    kernel = f"{args.owner}/{slug}"
    args.output.mkdir(parents=True, exist_ok=False)
    package = args.output / "kernel"
    package.mkdir()
    json_file(package / "benchmark.ipynb", notebook)
    json_file(package / "kernel-metadata.json", {
        "id": kernel, "title": title, "code_file": "benchmark.ipynb", "language": "python",
        "kernel_type": "notebook", "is_private": True, "enable_gpu": False,
        "enable_internet": True, "dataset_sources": [], "competition_sources": [],
        "kernel_sources": [], "model_sources": [],
    })
    record = {"kernel": kernel, "manifest": manifest}
    json_file(args.output / "submission.json", record)
    print(f"Notebook riêng tư: https://www.kaggle.com/code/{kernel}", flush=True)
    return record


def submit(args):
    record = prepare(args)
    output = kaggle(args.cli, "push", "-p", str(args.output / "kernel"), "--timeout", str(args.runtime), timeout=180)
    print(output, flush=True)
    match = re.search(r"Kernel version (\d+) successfully pushed\.", output)
    if not match:
        raise RuntimeError("Kaggle chưa trả version. Kiểm tra kernel trong submission.json trước khi thử gửi lại.")
    ref = f"{record['kernel']}/{match[1]}"
    record["version_ref"] = ref
    json_file(args.output / "submission.json", record)
    print(f"Đã gửi {ref}", flush=True)
    if not args.submit_only:
        collect(args, ref)


def wait_for_kernel(cli, ref, wait_seconds):
    deadline = time.monotonic() + wait_seconds
    previous = None
    while True:
        output = kaggle(cli, "status", ref, timeout=45)
        match = re.search(r'has status "(?:\w+\.)?(\w+)"', output)
        if not match:
            raise RuntimeError(f"Kaggle trả trạng thái không xác định: {output}")
        state = match[1].lower()
        if output != previous:
            print(output, flush=True)
            previous = output
        if state == "complete":
            return
        if state in {"error", "cancel_requested", "cancel_acknowledged", "cancelled", "canceled"}:
            raise RuntimeError(output)
        if state not in {"queued", "running", "new_script"}:
            raise RuntimeError(f"Trạng thái ngoài dự kiến: {state}")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"{ref} vẫn {state}. Dùng collect với cùng version để tiếp tục.")
        time.sleep(min(30, remaining))


def collect(args, ref):
    if not re.fullmatch(r"[a-z0-9_-]+/[a-z0-9_-]+/[1-9]\d*", ref):
        raise ValueError("Cần chỉ rõ owner/notebook/version để tải đúng lượt đo.")
    args.output.mkdir(parents=True, exist_ok=True)
    record_file = args.output / "submission.json"
    expected = json.loads(record_file.read_text()) if record_file.exists() else {}
    if expected.get("version_ref", ref) != ref:
        raise ValueError("Thư mục kết quả thuộc một version khác.")
    try:
        wait_for_kernel(args.cli, ref, args.wait_seconds)
    except RuntimeError:
        try:
            log = kaggle(args.cli, "logs", ref)
            (args.output / "kaggle.log").write_text(log + "\n", encoding="utf-8")
        except (RuntimeError, subprocess.TimeoutExpired):
            pass
        raise
    result_dir = args.output / "results"
    result_dir.mkdir(exist_ok=True)
    print(kaggle(args.cli, "output", ref, "-p", str(result_dir), "--force", timeout=600), flush=True)
    if expected.get("manifest"):
        manifest = json.loads((result_dir / "manifest.json").read_text(encoding="utf-8"))
        if manifest != expected["manifest"]:
            raise RuntimeError("Manifest tải về không khớp mã nguồn đã gửi.")
    report(result_dir)


def report(results):
    rows = json.loads((results / "comparison.json").read_text(encoding="utf-8"))
    indexed = {row["variant"]: row for row in rows}
    control = indexed["control"]
    candidate = indexed.get("candidate") or indexed["optimized"]
    metrics = (
        ("p95 toàn luồng (ms)", "p95_ms"), ("p99 toàn luồng (ms)", "p99_ms"),
        ("p95 đăng ký (ms)", "enroll_p95_ms"), ("p95 đăng nhập (ms)", "login_p95_ms"),
        ("Thông lượng (req/s)", "req_s"), ("Lỗi ngoài 409/422 (%)", "errors_pct"),
    )
    print("\n| Chỉ số | Đối chứng | Bản thử | Thay đổi |")
    print("|---|---:|---:|---:|")
    for label, key in metrics:
        a, b = control[key], candidate[key]
        delta = f"{(b / a - 1) * 100:+.1f}%" if a else "—"
        print(f"| {label} | {a:g} | {b:g} | {delta} |")
    for row in rows:
        sweep_csv = results / row["variant"] / "sweep.csv"
        if sweep_csv.is_file():
            capacity = 0
            with sweep_csv.open(encoding="utf-8", newline="") as file:
                for level in csv.DictReader(file):
                    if level["Đạt QC"] != "ĐẠT":
                        break
                    capacity = int(level["VU"])
            print(f"{row['variant']}: cao nhất đạt QC liên tục từ 50 VU là {capacity or 'dưới 50'} VU.")
        sweep = row["invariant_sweep"]
        print(f"{row['variant']}: {row['requests']} yêu cầu, bất biến lượt chính "
              f"{row['invariant_1000']}, bất biến quét {'PASS' if sweep else 'FAIL' if sweep is not None else '—'}"
              + (f", PROCESSING: {row['processing']}" if "processing" in row else ""))
    past = indexed.get("phase1")
    if past:
        print(f"Chạy lại pha 1: p95 {past['p95_ms']:g} ms, "
              f"p95 đăng ký {past['enroll_p95_ms']:g} ms, {past['req_s']:g} req/s.")
    print(f"Kết quả: {results.resolve()}")
    if any(row["invariant_1000"] != "PASS" or row["invariant_sweep"] is False
           or row.get("processing", 0) for row in rows):
        raise RuntimeError("Có bất biến dữ liệu không đạt. Kiểm tra invariants.json và sweep.csv.")


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    for action in ("prepare", "run"):
        command = commands.add_parser(action)
        command.add_argument("--repo", type=Path, default=Path.cwd())
        command.add_argument("--owner", required=True)
        command.add_argument("--output", type=Path, required=True)
        command.add_argument("--control-ref", default="HEAD")
        command.add_argument("--replay-phase1", action="store_true")
        command.add_argument("--smoke", action="store_true")
        if action == "run":
            command.add_argument("--cli", default="kaggle")
            command.add_argument("--runtime", type=int, default=10800)
            command.add_argument("--wait-seconds", type=int, default=10800)
            command.add_argument("--submit-only", action="store_true")
    command = commands.add_parser("collect")
    command.add_argument("version")
    command.add_argument("--output", type=Path, required=True)
    command.add_argument("--cli", default="kaggle")
    command.add_argument("--wait-seconds", type=int, default=10800)
    command = commands.add_parser("report")
    command.add_argument("results", type=Path)
    return cli


def main():
    args = parser().parse_args()
    try:
        if args.command == "prepare":
            prepare(args)
        elif args.command == "run":
            submit(args)
        elif args.command == "collect":
            collect(args, args.version)
        else:
            report(args.results)
    except (OSError, ValueError, KeyError, RuntimeError, TimeoutError, subprocess.SubprocessError) as error:
        print(f"Lỗi: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
