"""Groups functions around the object they share and writes tests that call them in random order."""

import re
from dataclasses import dataclass

from .header import Function, Header
from .patterns import INTEGER, pointee
from .roles import Role, Unsupported, classify

STREAM_FIELDS = {"next_in", "avail_in", "next_out", "avail_out"}
ENDS = re.compile(r"Close|[a-z_]close(?=_|$)|[Dd]estroy|[Dd]elete|End$|Free$|_free[A-Z_]|^free")
INITIALISES = re.compile(r"Init|_init(?=_|$)")
CREATES = re.compile(r"[Cc]reate|[Nn]ew|[Aa]lloc")


@dataclass
class Family:
    """One way of creating an object plus everything that may be called on it."""

    stem: str
    struct: str
    makers: dict[str, list[Role]]
    enders: dict[str, list[Role]]
    users: dict[str, list[Role]]
    is_stream: bool

    def members(self) -> dict[str, list[Role]]:
        return {**self.makers, **self.users, **self.enders}


def _freed(header: Header) -> set[str]:
    """Structs that some function takes on its own in order to free."""
    return {pointee(f.params[0].canonical) for f in header.functions.values() if len(f.params) == 1 and ENDS.search(f.name)}


def _maker_stem(header: Header, fn: Function) -> tuple[str, str] | None:
    """(stem, struct) when `fn` makes an object: `xInit(T *, ...)` fills one, the others return one."""
    returned = pointee(fn.ret_canonical)
    if returned and "Open" in fn.name:
        return fn.name.split("Open")[0], returned
    if returned and not fn.ret_canonical.startswith("const") and not any(pointee(p.canonical) == returned for p in fn.params) and (
            CREATES.search(fn.name) or returned in _freed(header)):
        return f"object_{returned}", returned
    first = pointee(fn.params[0].canonical) if fn.params else None
    if first in header.structs and INITIALISES.search(fn.name) and not fn.params[0].canonical.startswith("const"):
        return INITIALISES.split(fn.name)[0], first
    return None


def _home(header: Header, fn: Function, structs: set[str], helpers: dict) -> str | None:
    """The one object a function is tested on: preferably one that takes arguments to create."""
    taken = [s for s in (pointee(p.canonical) for p in fn.params) if s in structs]
    return next((s for s in taken if s not in helpers), taken[0] if taken else None)


def find_helpers(header: Header, names: list[str]) -> dict[str, tuple[str, str | None]]:
    """struct -> (creator that needs nothing but room for the object, function that frees it)."""
    found = {}
    for name in names:
        fn = header.functions[name]
        made = _maker_stem(header, fn)
        if made and len(fn.params) == (0 if pointee(fn.ret_canonical) else 1):
            frees = (n for n in names if ENDS.search(n) and [pointee(p.canonical) for p in header.functions[n].params] == [made[1]])
            found.setdefault(made[1], (name, next(frees, None)))
    return found


def _returning(header: Header, makers: list[str]) -> list[str]:
    return [m for m in makers if pointee(header.functions[m].ret_canonical)]


def find_families(header: Header, names: list[str]) -> tuple[list[Family], dict[str, str]]:
    stems = dict(filter(None, (_maker_stem(header, header.functions[n]) for n in names)))
    helpers = find_helpers(header, names)
    structs = set(stems.values())
    creators = _returning(header, [n for n in names if _maker_stem(header, header.functions[n])])
    peers = {pointee(header.functions[n].ret_canonical) for n in creators}
    families, refused = [], {}
    for stem, struct in stems.items():
        fields = {f for f, _ in header.structs.get(struct, [])}
        fam = Family(stem, struct, {}, {}, {}, STREAM_FIELDS <= fields)
        for name in names:
            fn = header.functions[name]
            owner = max((s for s in stems if stems[s] == struct and name.startswith(s)), key=len, default=None)
            takes = _home(header, fn, structs, helpers) == struct
            makes = _maker_stem(header, fn) == (stem, struct)
            if owner not in (stem, None) or not (takes or makes):
                continue
            try:
                roles = classify(header, fn, struct, helpers, struct in peers)
            except Unsupported as why:
                refused[name] = str(why)
                continue
            group = fam.makers if makes else fam.enders if ENDS.search(name) else fam.users
            group[name] = roles
        if fam.makers:
            families.append(fam)
    return families, refused


def _compare_fields(header: Header, struct: str, path: str = "") -> list[str]:
    lines = []
    for field, ctype in header.structs.get(struct, []):
        kind, where = header.canonical(ctype), f"{path}{field}"
        nested = re.match(r"^struct (\w+)$", kind)
        if nested and nested[1] in header.structs:
            lines += _compare_fields(header, nested[1], f"{where}.")
        elif INTEGER.match(kind):
            lines.append(f'if (a->{where} != b->{where}) {{ differ(joined(op, " leaves field {where}")); '
                         f'note(" old=%lld new=%lld", (long long)a->{where}, (long long)b->{where}); return; }}')
        elif "*" in kind and field not in STREAM_FIELDS:
            lines.append(f'if (!a->{where} != !b->{where}) {{ differ(joined(op, " leaves field {where}")); '
                         f'note(" old=%s new=%s", a->{where} ? "set" : "NULL", b->{where} ? "set" : "NULL"); return; }}')
    return lines


def _stream_code(struct: str) -> tuple[str, str]:
    refill = f"""
        if (!h_{struct}[0]->avail_in || rnd() % 8 == 0) {{
            size_t n = fill(IN_SLOT, rnd_len());
            cost += n * 16; note_bytes("; input", master[IN_SLOT], n);
            for (int s = 0; s < 2; s++) {{ h_{struct}[s]->next_in = place(s, IN_SLOT, n); h_{struct}[s]->avail_in = n; }}
        }}
        size_t room = rnd_len();
        fill_random(OUT_SLOT, room); note("; room=%zu", room);
        for (int s = 0; s < 2; s++) {{ h_{struct}[s]->next_out = out[s] = place(s, OUT_SLOT, room); h_{struct}[s]->avail_out = room; }}"""
    check = f"""
        size_t made = h_{struct}[0]->avail_out <= room ? room - h_{struct}[0]->avail_out : 0;
        if (!sig[0] && memcmp(out[0], out[1], made)) {{
            differ(joined(op, " writes output")); note_bytes("old", out[0], made); note_bytes("new", out[1], made);
        }}
        if (!sig[0]) emit_bytes(0, out[0], made);"""
    return refill, check


def test_family(header: Header, fam: Family) -> str:
    t = fam.struct
    compare = "\n    ".join(_compare_fields(header, t))
    refill, check = _stream_code(t) if fam.is_stream else ("", "")
    owned = any(not pointee(header.functions[m].ret_canonical) for m in fam.makers)
    prepare = f"static TYPE_{t} own[2]; memset(own, 0, sizeof own); h_{t}[0] = &own[0]; h_{t}[1] = &own[1];" if owned else ""

    setters = {n: r for n, r in fam.users.items() if any(x.kind == "callback" for x in r)}

    def table(group: dict) -> str:
        return ", ".join(f'{{"{n}", x_{n}}}' for n in group) or "{0, 0}"

    return f"""
static void fields_{fam.stem}(const char *op) {{
    TYPE_{t} *a = h_{t}[0], *b = h_{t}[1];
    {compare}
}}

static int seq_{fam.stem}(void) {{
    static const struct op makers[] = {{{table(fam.makers)}}}, users[] = {{{table(fam.users)}}}, setters[] = {{{table(setters)}}}, enders[] = {{{table(fam.enders)}}};
    void *out[2] = {{0, 0}};
    int result, steps = 1 + rnd() % MAX_STEPS;
    sink_len[0] = sink_len[1] = 0;
    source_len = fill(SOURCE_SLOT, rnd_len()); source_at[0] = source_at[1] = 0;
    if ({int(any(r.kind == "reader" for rs in fam.makers.values() for r in rs))}) {{
        note_bytes("source", master[SOURCE_SLOT], source_len); cost += source_len * 16;
    }}
    {prepare}
    if ((result = PICK(makers).run()) != SAME) return result;
    if (!h_{t}[0]) return SAME;
    fields_{fam.stem}("creation");
    int prepared = setters[0].name && rnd() % 4 ? rnd() % 6 : 0;
    for (int i = 0; i < steps && !sig[0] && users[0].name; i++) {{
        if (skip_mask >> i & 1) continue;
        step(i + 1);
        const char *op;{refill}
        const struct op *next = i < prepared ? &PICK(setters) : &PICK(users);
        op = next->name; cost += 50;
        if ((result = next->run()) == INVALID) return result;
        if (result == DIFF && strstr(sig, "stops the new library")) return result;
        if (!sig[0]) fields_{fam.stem}(op);{check}
        if (!sig[0]) compare_sinks(op);
    }}
    if (!records_events) remember(sink[0], sink_len[0]);
    if (enders[0].name) {{
        int differed = sig[0], was[3] = {{failed_before, c_failed, port_failed}};
        size_t shown = text_len;
        step(MAX_STEPS + 1);
        result = PICK(enders).run();
        if (!differed && result != SAME) return result;
        if (!sig[0]) compare_sinks("closing");
        compare_files("closing");
        if (differed) {{ failed_before = was[0]; c_failed = was[1]; port_failed = was[2]; text[text_len = shown] = 0; }}
    }}
    return sig[0] ? DIFF : SAME;
}}"""


def peer_makers(header: Header, families: list[Family]) -> str:
    """For each struct that some function takes two of, a function that replaces the current object with a new one."""
    code = []
    for t in sorted({r.struct for f in families for rs in f.members().values() for r in rs if r.kind == "peer"}):
        makers = [m for f in families if f.struct == t for m in _returning(header, list(f.makers))]
        table = ", ".join(f'{{"{m}", x_{m}}}' for m in makers)
        code.append(f"static int peer_{t}(void) {{\n    static const struct op makers[] = {{{table}}};\n    return PICK(makers).run();\n}}")
    return "\n".join(code)


def declarations(header: Header, families: list[Family], structs: set[str]) -> str:
    held = {f.struct for f in families}
    types = [f"typedef {header.c_name(s)} TYPE_{s};" for s in sorted(held | structs)]
    return "\n".join(types + [f"static TYPE_{s} *h_{s}[2];" for s in sorted(held)]
                     + [f"static int peer_{s}(void);" for s in sorted(held)])
