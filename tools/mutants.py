#!/usr/bin/env python3
"""mutants.py C_FILE COUNT SEED OUT_DIR "COMPILE COMMAND with {src} and {out}"

Makes COUNT copies of a C source file, each with one small random bug, and builds each into OUT_DIR/N.so.
control.so is the unchanged code: a bug only counts as noticed if it scores well above it.
"""

import pathlib
import random
import re
import shlex
import subprocess
import sys

SWAPS = [("==", "!="), ("!=", "=="), ("<=", "<"), (">=", ">"), (" < ", " <= "), (" > ", " >= "), ("&&", "||"),
         ("||", "&&"), (" + 1", ""), (" - 1", ""), ("++", "--"), ("XML_TRUE", "XML_FALSE"), ("XML_FALSE", "XML_TRUE")]


def candidates(lines: list[str]) -> list[tuple[int, int, str, str]]:
    found, comment, in_body = [], False, False
    for number, line in enumerate(lines):
        in_body = (in_body or bool(re.match(r"[^\s#].*\{$|\{", line))) and not line.startswith("}")
        comment = comment or "/*" in line
        if in_body and not comment and not re.match(r"\s*(#|//|assert)", line):
            for old, new in SWAPS:
                found += [(number, m.start(), old, new) for m in re.finditer(re.escape(old), line)]
        comment = comment and "*/" not in line
    return found


def main() -> None:
    path, count, out, command = pathlib.Path(sys.argv[1]), int(sys.argv[2]), pathlib.Path(sys.argv[4]), sys.argv[5]
    out.mkdir(parents=True, exist_ok=True)
    lines = path.read_text().splitlines(keepends=True)
    places = candidates(lines)
    random.Random(int(sys.argv[3])).shuffle(places)
    made, original = 0, None
    for number, at, old, new in [(0, 0, "", "")] + places:
        if made == count:
            break
        changed = lines.copy()
        changed[number] = lines[number][:at] + new + lines[number][at + len(old):]
        source = path.with_name(f"mutant_{path.name}")
        source.write_text("".join(changed))
        built = subprocess.run(shlex.split(command.format(src=source, out=out / f"{made}.so")), capture_output=True)
        source.unlink()
        binary = (out / f"{made}.so").read_bytes() if built.returncode == 0 else None
        if original is None:
            original = binary
            (out / "control.so").write_bytes(binary)
        elif binary and binary != original:
            print(f"{made}\t{number + 1}\t{old} -> {new or 'removed'}\t{lines[number].strip()}")
            made += 1


if __name__ == "__main__":
    main()
