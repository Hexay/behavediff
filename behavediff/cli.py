"""Compares how two builds of a C library behave, using nothing but its header.

Exit status: 0 no differences worth a look, 1 differences found, 2 something went wrong.
"""

import argparse
import collections
import os
import pathlib
import shlex
import shutil
import subprocess
import sys
import tempfile

from . import header as hdr
from . import triage, varargs
from .generate import exported, generate
from .runner import MAX_SAMPLE, HarnessError, Runner


def _arguments() -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="behavediff", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("header", help="header of the OLD version; several can be joined with commas")
    ap.add_argument("old", help="old shared library (.so)")
    ap.add_argument("new", help="new shared library (.so)")
    ap.add_argument("-I", dest="include", action="append", default=[], help="extra include folder")
    ap.add_argument("--seconds", type=float, default=2, help="time per generated test (default 2); an object with many functions gets up to 5 times as much")
    ap.add_argument("--samples", nargs="*", default=[], help="example input files, such as small images or documents")
    ap.add_argument("--ignore", help="file of expected differences, one regular expression per line")
    ap.add_argument("--markdown", help="also write the report to this file as Markdown")
    ap.add_argument("--old-asan", help="old library built with -fsanitize=address; removes more false alarms")
    ap.add_argument("--old-coverage", dest="coverage",
                    help="old library built with -fsanitize-coverage=trace-pc-guard; finds deeper inputs")
    ap.add_argument("--explore", type=float, default=10, help="seconds of exploring per object with --old-coverage")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--all", action="store_true", help="show an example for every group, not just the ones worth a look")
    ap.add_argument("--width", type=int, default=200, help="longest line to print")
    ap.add_argument("--out", help="folder for the generated test program (default: a new temporary folder)")
    return ap.parse_args()


def _coverage_notes(rows: list[list[str]], tests: dict, refused: dict, removed: list[str], total: int) -> list[str]:
    covered = {n for names in tests.values() for n in names}
    ran = [r for r in rows if r[0] == "T"]
    notes = [f"Tested {len(covered)} of {total} shared functions with {sum(int(r[2]) for r in ran):,} cases"]
    if removed:
        notes.append(f"Missing from the new library: {' '.join(removed)}")
    weak = sorted(r[1].split("_", 1)[1] for r in ran if int(r[3]) > int(r[2]) / 2 and not r[1].startswith("round_"))
    if weak:
        notes.append(f"Barely tested, since the old library rejected most calls: {' '.join(weak)}")
    reasons = collections.defaultdict(list)
    for name, why in refused.items():
        if name not in covered:
            reasons[why.split(": ")[-1]].append(name)
    for why, names in sorted(reasons.items(), key=lambda kv: -len(kv[1])):
        notes.append(f"Not tested ({why}): {' '.join(names)}")
    return notes


def _decodable(rows: list[list[str]]) -> set[str]:
    """Encoders whose new output the old library decoded every time."""
    rounds = [(r[1].removeprefix("round_"), *map(int, r[2:5])) for r in rows if r[0] == "T" and r[1].startswith("round_")]
    return {name for name, ran, invalid, differing in rounds if ran - invalid >= 500 and not differing}


def _fragile(rows: list[list[str]]) -> set[str]:
    return {r[1].removeprefix("x_") for r in rows if r[0] == "T" and r[1].startswith("x_") and int(r[3]) > int(r[2]) / 200}


def _report(args: argparse.Namespace, findings: list[triage.Finding], notes: list[str], replay: str) -> None:
    title = f"{pathlib.Path(args.old).name} -> {pathlib.Path(args.new).name}"
    summary = triage.summary(findings)
    print("\n".join([title, *notes, triage.render(findings, args.width, markdown=False, everything=args.all), "", summary]))
    if findings:
        print(f"\nTo replay a case: {replay} TEST CASE MASK")
    if args.markdown:
        parts = [f"## {title}", summary, *(f"- {n}" for n in notes), triage.render(findings, args.width, markdown=True, everything=args.all)]
        pathlib.Path(args.markdown).write_text("\n\n".join(parts[:2]) + "\n\n" + "\n".join(parts[2:]) + "\n")


def _write_replay(args: argparse.Namespace, runner: Runner) -> str:
    script = pathlib.Path(args.out) / "replay.sh"
    script.write_text(f'#!/bin/sh\nexec {shlex.join(map(str, runner.command("fast", args.old, args.new)))} replay "$@"\n')
    script.chmod(0o755)
    return shlex.quote(str(script))


def _run(args: argparse.Namespace) -> int:
    paths = [os.path.abspath(p) for p in args.header.split(",")]
    everything = pathlib.Path(args.out) / "all_headers.h"
    everything.write_text("".join(f'#include "{p}"\n' for p in paths))
    header = hdr.parse(str(everything), args.include)
    declared = exported(args.old) & header.functions.keys()
    shared = sorted(declared & exported(args.new))
    if not shared:
        raise HarnessError("no function in the header is exported by both libraries")
    source, tests, refused, guessed = generate(paths, header, shared)
    runner = Runner(args, source)
    samples = [data for s in args.samples if len(data := pathlib.Path(s).read_bytes()) <= MAX_SAMPLE]
    runner.write_pool(samples, [])
    runner.run(list(tests), args.seconds / 4)
    runner.write_pool(samples, runner.produced())
    if args.coverage:
        runner.explore(list(tests))
    rows = runner.run(list(tests), args.seconds)
    notes = _coverage_notes(rows, tests, refused, sorted(declared - exported(args.new)), len(shared))
    useful = sum(int(r[2]) - int(r[3]) for r in rows if r[0] == "T")
    if not useful:
        raise HarnessError("no call could be compared, so nothing is known about this upgrade\n" + "\n".join(notes))
    findings = [triage.parse(r) for r in rows if r[0] == "D"]
    ignored = triage.load_known(args.ignore)
    for f, stable in zip(findings, runner.all_stable(findings)):
        f.level = triage.label(f, _decodable(rows), stable, ignored, guessed, _fragile(rows) | varargs.keyed(header, shared))
    _report(args, findings, notes, _write_replay(args, runner))
    return int(any(f.level in triage.ACTIONABLE for f in findings))


def main() -> None:
    args = _arguments()
    missing = [tool for tool in ("clang", "nm", "bwrap") if not shutil.which(tool)]
    if missing:
        print(f"behavediff: please install {', '.join(missing)}"
              + (" (package bubblewrap; it keeps test calls away from your files)" if "bwrap" in missing else ""), file=sys.stderr)
        sys.exit(2)
    args.out = os.path.abspath(args.out or tempfile.mkdtemp(prefix="behavediff-"))
    os.makedirs(args.out, exist_ok=True)
    try:
        sys.exit(_run(args))
    except HarnessError as failed:
        print(f"behavediff: {failed}", file=sys.stderr)
        sys.exit(2)
    except subprocess.CalledProcessError as failed:
        print((failed.stderr or b"").decode(errors="replace")[-2000:], file=sys.stderr)
        print(f"behavediff: {failed.cmd[0]} failed", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
