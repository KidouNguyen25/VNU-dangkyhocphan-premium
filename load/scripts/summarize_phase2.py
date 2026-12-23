"""Summarize the collected Kaggle phase2 --extended experiment, retaining failed runs."""
import argparse
import csv
import json
from pathlib import Path
from statistics import median


def summarize(folder):
    levels = [50, 100, 300, 500, 1000, 2000, 5000, 10000]
    with (folder / 'sweep.csv').open(encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    if [(int(row['VU']), int(row['trial'])) for row in rows] != [
            (level, trial) for level in levels for trial in range(1, 4)]:
        raise ValueError(f"Expected three trials at each load level in {folder}")
    for level in levels:
        group = [r for r in rows if int(r['VU']) == level]
        result = {'variant': folder.name, 'vus': level}
        for col in ['requests', 'req/s', 'registrations/s', 'p50', 'p95', 'p99', 'enroll_p95',
                    'error_rate', 'java_cpu_avg', 'java_rss_peak_mb']:
            values = [float(r[col]) for r in group if r[col]]
            result[col] = round(median(values), 6) if len(values) == 3 else None
        result['invariants_passed'] = sum(r['Bất biến'] == 'PASS' for r in group)
        result['passed'] = sum(r['Đạt QC'] == 'ĐẠT' for r in group)
        if level == 10000:
            result['actual_requests'] = [int(r['requests']) for r in group]
        yield result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('results', type=Path)
    args = parser.parse_args()
    print(json.dumps([row for name in ['control', 'candidate']
                      for row in summarize(args.results / name)], indent=2))
