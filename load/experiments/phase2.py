"""Use identical worktree k6 scenarios for both revisions in the private Kaggle pipeline."""
from pathlib import Path
import sys
import re

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".agents/skills/kaggle-load-test/scripts"))
import notebook
import pipeline

extended = "--extended" in sys.argv
if extended:
    sys.argv.remove("--extended")
    if "--smoke" in sys.argv:
        raise SystemExit("Use either --smoke or --extended")
    notebook.LEVELS = [level for level in (50, 100, 300, 500, 1000, 2000, 5000, 10000) for _ in range(3)]

original_bundle = notebook.bundle
original_make = notebook.make_notebook


def make(repo, revision, replay, smoke):
    def bundle(files):
        script = "load/k6/full_scenario.js"
        if script in files:
            files = dict(files)
            data = (repo / script).read_bytes()
            if smoke:
                data = data.replace(b"'30s'", b"'2s'").replace(b"'60s'", b"'4s'")
            files[script] = data
        return original_bundle(files)

    notebook.bundle = bundle
    try:
        nb, manifest = original_make(repo, revision, replay, smoke)
        if extended:
            manifest["profile"] = "phase2-extended"
            for cell in nb["cells"]:
                code = "".join(cell["source"])
                if code.startswith("# 1."):
                    code = code.replace("STUDENTS = 1000 ", "STUDENTS = 10000 ")
                elif code.startswith("# 13."):
                    code = Path(__file__).with_name("phase2_sweep.py").read_text()
                elif "MANIFEST = {" in code:
                    code = re.sub(r"^MANIFEST = .*", "MANIFEST = " + repr(manifest), code, flags=re.M)
                compile(code, "<phase2>", "exec")
                cell["source"] = code.splitlines(keepends=True)
        return nb, manifest
    finally:
        notebook.bundle = original_bundle


if __name__ == "__main__":
    pipeline.make_notebook = make
    raise SystemExit(pipeline.main())
