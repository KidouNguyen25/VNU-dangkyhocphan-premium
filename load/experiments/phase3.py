"""Build paired, isolated CPU trials with the repository Kaggle runner."""
import hashlib
import json
import re
import sys
from statistics import median
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".agents/skills/kaggle-load-test/scripts"))
import notebook
import pipeline


def make(repo, revision, replay, smoke):
    snapshot, bundle = notebook.snapshot, notebook.bundle
    archive = repo / 'load/results/phase3/B1.zip'
    baseline = json.loads((repo / 'load/results/phase3/baseline.json').read_text())
    if hashlib.sha256(archive.read_bytes()).hexdigest() != baseline['sha256']:
        raise ValueError('Incorrect B1 archive')

    def sources(root, commit=None):
        if commit != notebook.PHASE1:
            return snapshot(root, commit)
        with zipfile.ZipFile(archive) as z:
            return {name: z.read(name) for name in z.namelist() if notebook.app_file(name)}

    def fixtures(files):
        key = 'load/k6/full_scenario.js'
        if key in files:
            files = dict(files)
            for f in (key, 'load/scripts/phase3_fixture.sql'):
                files[f] = (repo / f).read_bytes()
        return bundle(files)

    notebook.snapshot, notebook.bundle = sources, fixtures
    try:
        nb, manifest = notebook.make_notebook(repo, revision, True, smoke)
    finally:
        notebook.snapshot, notebook.bundle = snapshot, bundle
    driver = Path(__file__).with_name('phase3_trials.py').read_text()
    manifest['profile'] = 'phase3-smoke' if smoke else 'phase3'
    manifest['variants']['phase1']['commit'] = '626916c+B1-worktree'
    manifest['trial_sha256'] = hashlib.sha256(driver.encode()).hexdigest()
    cells = []
    for cell in nb['cells']:
        code = ''.join(cell['source'])
        if 'VARIANT = ' in code:
            break
        code = code.replace('STUDENTS = 1000 ', 'STUDENTS = 10000 ')
        code = re.sub('^MANIFEST = .*', 'MANIFEST = ' + repr(manifest), code, flags=re.M)
        cells.append(dict(cell, source=code.splitlines(True)))
    blocks = [''.join(c['source']) for c in nb['cells']]
    def first(prefix):
        return next(b for b in blocks if b.lstrip().startswith(prefix))
    db, launch = first('# 4.'), first('# 6.')
    cleanup = first('app.terminate()').split('app_log.close()')[-1]
    code = f'SMOKE={smoke!r}\nINIT={db!r}\nSTART={launch!r}\nCLEAN={cleanup!r}\n' + driver
    compile(code, '<phase3>', 'exec')
    cells.append(dict(cell, source=code.splitlines(True)))
    nb['cells'] = cells
    return nb, manifest


def report(results):
    rows = json.loads((results / 'trials.json').read_text())
    smoke = json.loads((results / 'manifest.json').read_text())['profile'] == 'phase3-smoke'
    rounds = range(1, 2 if smoke else 4)
    expected = {(f'{build}-{i}', 'full', vus, i) for i in rounds
                for build in ('B0', 'B1', 'B2') for vus in ([5] if smoke else [500, 1000])}
    modes = ['preauth', 'mixed', 'hot-storm', 'spread-storm'] + ([] if smoke else ['d6'])
    expected.update((build+'-stress', mode, 5 if smoke else 10000, i)
                    for build in ('B0', 'B2') for mode in modes for i in rounds)
    actual = {(r['build'], r['mode'], r['vus'], r['trial']) for r in rows}
    if actual != expected or len(rows) != len(expected):
        raise ValueError(f'Incomplete or duplicate trials: {actual ^ expected}')
    if any(r['invariants'] != 7 or not r['requests'] for r in rows):
        raise ValueError('Missing database checks or HTTP traffic')
    print(f'{len(rows)} trials, all database checks passed')
    print('build mode VUs req/s p95_ms p99_ms errors_pct attempts success k6_passed')
    for key in sorted({(r['build'][:2], r['mode'], r['vus']) for r in rows}):
        group = [r for r in rows if (r['build'][:2], r['mode'], r['vus']) == key]
        def mid(field):
            return median(r[field] for r in group)
        print(*key, round(mid('rps')), round(mid('p95')), round(mid('p99')),
              round(100 * mid('errors'), 4), mid('attempts'), mid('success'),
              f"{sum(r['exit'] == 0 for r in group)}/{len(group)}")


if __name__ == '__main__':
    pipeline.make_notebook, pipeline.report = make, report
    raise SystemExit(pipeline.main())
