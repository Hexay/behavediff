"""untested.py NAME VERSION HEADER [NAME VERSION HEADER...]: why functions in $UPGRADES libraries get no test."""

import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from behavediff.generate import exported, generate  # noqa: E402
from behavediff.header import parse  # noqa: E402

ROOT = pathlib.Path(os.environ["UPGRADES"])

for name, version, path in zip(*[iter(sys.argv[1:])] * 3):
    source = ROOT / f"{name}-{version}" / path
    header = parse(str(source), [str(source.parent)])
    names = sorted(exported(str(ROOT / "lib" / f"{name}-{version}.so")) & header.functions.keys())
    _, tests, refused, _ = generate([str(source)], header, names)
    covered = {n for used in tests.values() for n in used}
    print(f"{name} {version}: {len(covered)} of {len(names)} tested")
    for function in names:
        if function not in covered:
            print(f"  {function}: {refused.get(function, 'no reason recorded')}")
