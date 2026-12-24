#!/usr/bin/env python3
"""score.py HARNESS INPUTS C_LIB MUTANT_DIR SECONDS TEST

Runs a finished behavediff harness against each planted bug from mutants.py. A bug counts as caught when some kind of
difference shows up clearly more often than it does for control.so, the unchanged code.
"""

import pathlib
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

JOBS = 5


def kinds(library: pathlib.Path) -> dict[str, int]:
    harness, inputs, c_lib, _, seconds, test = sys.argv[1:]
    out = subprocess.run([harness, c_lib, library, "1", inputs, "run", seconds, "/dev/null", test],
                         capture_output=True, text=True, errors="replace").stdout
    rows = [line.split("\t") for line in out.splitlines()]
    found = {r[8]: int(r[4]) for r in rows if r[0] == "D"}
    return found if any(r[0] == "T" for r in rows) else {"died": 1000}


def main() -> None:
    folder = pathlib.Path(sys.argv[4])
    libraries = sorted((p for p in folder.glob("*.so") if p.stem != "control"), key=lambda p: int(p.stem))
    with ThreadPoolExecutor(JOBS) as pool:
        control, *results = pool.map(kinds, [folder / "control.so", *libraries])
    caught = 0
    for library, found in zip(libraries, results):
        clear = {k: n for k, n in found.items() if n > 5 * control.get(k, 0) + 3}
        caught += bool(clear)
        best = max(clear, key=clear.get) if clear else "missed"
        print(f"{library.stem}\t{clear.get(best, 0)}\t{best}")
    print(f"caught {caught} of {len(libraries)}")


if __name__ == "__main__":
    main()
