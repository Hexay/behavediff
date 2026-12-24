"""Turns a header and a list of functions into the C source of a test program."""

import pathlib
import re
import subprocess

from . import callbacks, emit, files, objects, roundtrip, structs
from . import header as hdr
from .patterns import STRING
from .roles import Unsupported, classify, is_guess
from .status import Status


def exported(path: str) -> set[str]:
    out = subprocess.run(["nm", "-D", "--defined-only", path], check=True, capture_output=True, text=True).stdout
    return {line.split()[2].split("@")[0] for line in out.splitlines() if line.split()[1] in "TW"}


def header_constants(text: str) -> list[str]:
    found = re.findall(r"^#\s*define\s+\w+\s+\(?(-?(?:0x[0-9a-fA-F]+|\d+))\)?\s*(?:/|$)", text, re.M)
    return sorted(set(found), key=lambda t: int(t, 0)) or ["0"]


def generate(paths: list[str], header: hdr.Header, names: list[str]) -> tuple[str, dict, dict, set[str]]:
    """Returns the C source, the functions behind each test, why the rest were refused, and which are partly guesses."""
    text = "\n".join(pathlib.Path(p).read_text() for p in paths)
    helpers = objects.find_helpers(header, names)
    status = Status(header, text, names)
    families, refused = objects.find_families(header, names)
    members = {n: (r, f.struct) for f in families for n, r in f.members().items()}
    makers = {n for f in families for n in f.makers}
    tests = {f"seq_{f.stem}": list(f.members()) for f in families}
    for name in names:
        if name in members:
            continue
        try:
            members[name] = classify(header, header.functions[name]), None
            tests[f"x_{name}"] = [name]
        except Unsupported as why:
            refused.setdefault(name, str(why))
    pairs = roundtrip.find_pairs(members)
    tests.update({f"round_{encoder}": [encoder, decoder] for encoder, decoder in pairs})
    version = next((n for n in names if n.lower().endswith("version") and not header.functions[n].params
                    and STRING.match(header.functions[n].ret_canonical)), None)
    roles = [r for rs, _ in members.values() for r in rs]
    of_kind = {k: {r.struct for r in roles if r.kind == k} for k in ("struct", "value", "table", "cursor", "helper")}
    plain = of_kind["struct"] | of_kind["value"]
    pointers = [f"static __typeof__({n}) *f_{n}[2];" for n in members]
    loads = [f'f_{n}[s] = dlsym(lib[s], "{n}");' for n in members]
    if version:
        loads.append(f'f_version[s] = dlsym(lib[s], "{version}");')
    if status.checker:
        pointers.append(f"static __typeof__({status.checker}) *f_iserror;")
        loads.append(f'if (!s) f_iserror = dlsym(lib[0], "{status.checker}");')
    source = "\n\n".join([
        f"static const long long constants[] = {{{', '.join(header_constants(text))}}};",
        f"static const int writes_through_callback = {int(any(r.kind == 'writer' for r in roles))};",
        f"static const int records_events = {int(any(r.kind in ('callback', 'table') for r in roles))};",
        f"static const int uses_files = {int(any(r.kind in files.KINDS for r in roles))};",
        '#include "runtime.h"', *(f'#include "{p}"' for p in paths),
        "static const char *(*f_version[2])(void);", "\n".join(pointers),
        objects.declarations(header, families, set().union(*of_kind.values())),
        objects.lent_storage(header, families)[0],
        *callbacks.recorders(members, header.functions),
        *(structs.random_plain(header, s, emit.random_value) for s in sorted(plain)),
        *(structs.table(header, s) for s in sorted(of_kind["table"])),
        *(emit.call(header, status, header.functions[n], rs, helpers, obj, n in makers) for n, (rs, obj) in members.items()),
        objects.peer_makers(header, families),
        *(objects.test_family(header, f) for f in families),
        *(roundtrip.test_pair(header, status, members, *pair) for pair in pairs),
        _main("\n        ".join(loads), tests),
    ])
    return source, tests, refused, {n for n, (rs, _) in members.items() if is_guess(rs)}


def _main(loads: str, tests: dict[str, list[str]]) -> str:
    # An object with many functions needs more time than a single function does.
    table = ", ".join(f'{{"{t}", {t}, {min(5, max(1, len(used) / 10))}}}' for t, used in tests.items())
    return f"""
/* C_LIB PORT_LIB SEED INPUT_PREFIX run|explore SECONDS POOL_OUT TEST... | ... replay TEST CASE MASK */
int main(int argc, char **argv) {{
    static const struct op tests[] = {{{table}}};
    setup(argv + 1);
    base_seed = strtoull(argv[3], 0, 10);
    for (int s = 0; s < 2; s++) {{
        {loads}
    }}
    int replay = !strcmp(argv[5], "replay"), exploring = !strcmp(argv[5], "explore");
    if (!replay) pool_out = fopen(argv[7], "wb");
    for (int i = replay ? 6 : 8; i < (replay ? 7 : argc); i++)
        for (size_t t = 0; t < sizeof tests / sizeof *tests; t++)
            if (!strcmp(argv[i], tests[t].name)) {{
                if (!replay) {{ isolated(argv[i], tests[t].run, atof(argv[6]) * (exploring ? 1 : tests[t].share), argv[4], exploring); continue; }}
                load_inputs(argv[4], argv[i]);
                start_ticking();
                int result = run_case(tests[t].run, strtoul(argv[7], 0, 10), strtoul(argv[8], 0, 10));
                printf("%d\\t%s\\n", result, text);
                fflush(stdout);
                _exit(0);
            }}
    return 0;
}}
"""
