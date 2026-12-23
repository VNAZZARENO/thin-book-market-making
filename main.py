"""CLI: init | fetch | analyze | viz | report. Heavy steps use three processes."""
import subprocess
import sys

import config as C

PY = sys.executable


def run(*mods):
    for m in mods:
        print(">", m, flush=True)
        subprocess.run([PY, "-m", *m.split()], cwd=C.ROOT, check=True)


def init():
    for p in (C.RAW, C.BOOK, C.DB, C.OUT, C.VIZ):
        p.mkdir(parents=True, exist_ok=True)
    run("analysis.universe")


def fetch():
    ps = [subprocess.Popen([PY, "-m", "analysis.book", str(k), "3"], cwd=C.ROOT) for k in range(3)]
    if any(p.wait() for p in ps):
        sys.exit("download failed")


STEPS = dict(init=init, fetch=fetch, analyze=lambda: run("pytest -q tests", "analysis.train", "analysis.market", "analysis.evaluate", "analysis.extend", "analysis.checks"),
             viz=lambda: run("visualization.payload", "visualization.build", f"visualization.render clip {C.DB / 'frames'}"),
             report=lambda: print((C.OUT / "test_results.json").read_text()[-2200:]))

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in STEPS:
        sys.exit("usage: main.py " + " | ".join(STEPS))
    STEPS[sys.argv[1]]()
