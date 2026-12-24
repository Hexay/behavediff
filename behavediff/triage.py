"""Sorts raw differences by how likely they are to matter."""

import re
from collections import defaultdict
from dataclasses import dataclass

from .roundtrip import is_encoder

LEVELS = {
    "crash": "New library crashes or hangs",
    "wrong": "Different result",
    "disagree": "Only one side reports failure",
    "failing": "Both report failure but leave different results",
    "unclear": "Differs, but the header does not say enough to make the call properly, so this may be the test's fault",
    "after": "Differs only after an earlier failed call",
    "known": "On your ignore list",
    "leftover": "Leaves different bytes after the part it says it wrote",
    "encoding": "Compressed output differs but still decodes",
    "memory": "Reports its own memory use",
    "version": "Version text",
    "unstable": "Old library's own answer is not repeatable, or it misuses memory",
}
ACTIONABLE = ("crash", "wrong", "disagree", "failing")


@dataclass
class Finding:
    test: str
    case: str
    mask: str
    hits: int
    before: int
    c_failed: bool
    port_failed: bool
    sig: str
    text: str
    level: str = ""

    @property
    def function(self) -> str:
        """The call that differed; a finding about creation belongs to the call that made the object."""
        first = self.sig.split()[0]
        if first not in ("creation", "closing"):
            return first
        calls = re.findall(r"; (\w+)(?=[ ;]|$)", self.text.split(" <<<")[0])
        return calls[-1] if calls else first


def parse(row: list[str]) -> Finding:
    _, test, case, mask, hits, before, c_failed, port_failed, sig, text = row
    return Finding(test, case, mask, int(hits), int(before), c_failed != "0", port_failed != "0", sig, text)


def load_known(path: str | None) -> list[re.Pattern]:
    """One regular expression per line, matched against the start of a finding; `#` starts a comment."""
    lines = open(path).read().splitlines() if path else []
    return [re.compile(line) for line in lines if line.strip() and not line.startswith("#")]


def label(f: Finding, verified: set[str], stable: bool, known: list[re.Pattern], guessed: set[str],
          fragile: set[str]) -> str:
    """`fragile` holds functions that also crash the old library now and then, so a crash there proves little."""
    if not stable or not f.text.strip():
        return "unstable"
    if any(k.match(f.sig) for k in known):
        return "known"
    if f.function in guessed:
        return "unclear"
    if "ersion" in f.function and f.sig.endswith("returns"):
        return "version"
    if " leaves other bytes in " in f.sig:
        return "leftover"
    if "stops the new library" in f.sig:
        return "unclear" if f.function in fragile else "crash"
    if re.search(r"sizeof|[Mm]emory|estimate", f.function) and f.sig.endswith("returns"):
        return "memory"
    if f.before:
        return "after"
    if f.function in verified and f.port_failed:
        return "encoding"
    if f.c_failed != f.port_failed:
        return "disagree"
    if f.c_failed:
        return "failing"
    if verified and is_encoder(f.function):
        return "encoding"
    return "wrong"


def _spaced(text: str) -> str:
    """One call per line, with the difference last."""
    return text.lstrip("; ").replace("; ", "\n").replace(" <<< ", "\n    => ")


def _group(findings: list[Finding]) -> dict[str, dict[str, list[Finding]]]:
    grouped = {level: defaultdict(list) for level in LEVELS}
    for f in sorted(findings, key=lambda f: len(f.text)):
        grouped[f.level][f.function].append(f)
    return {level: functions for level, functions in grouped.items() if functions}


def render(findings: list[Finding], width: int, markdown: bool, everything: bool = False) -> str:
    lines = []
    for level, functions in _group(findings).items():
        title = f"{LEVELS[level]} ({len(functions)} function{'s' if len(functions) > 1 else ''})"
        lines += ["", f"### {title}" if markdown else title]
        if level not in ACTIONABLE and not everything:
            lines.append(("" if markdown else "  ") + " ".join(sorted(functions)))
            continue
        for name, group in sorted(functions.items()):
            best = group[0]
            also = ", ".join(sorted({f.sig.removeprefix(name).strip() for f in group[1:]}))
            shown = [line[:width] for line in _spaced(best.text).splitlines()]
            lines.append(f"\n**`{name}`**" + (f" (also: {also})" if also else "") if markdown
                         else f"\n  {name}" + (f"  (also: {also})" if also else ""))
            lines += ["```", *shown, "```"] if markdown else ["    " + line for line in shown]
            lines.append(f"{'' if markdown else '    '}seen {best.hits}x, replay: {best.test} {best.case} {best.mask}")
    return "\n".join(lines)


def summary(findings: list[Finding]) -> str:
    functions = {f.function for f in findings if f.level in ACTIONABLE}
    if not functions:
        return "No differences worth a look."
    return f"{len(functions)} function{'s behave' if len(functions) > 1 else ' behaves'} differently."
