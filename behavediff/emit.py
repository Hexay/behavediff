"""Writes the C code that calls one function on both sides and compares what it did.

Each generated `x_NAME` returns SAME, DIFF or INVALID.
"""

from . import callbacks, files, structs, varargs
from .header import Function, Header
from .patterns import INTEGER, LENGTH_NAME, REAL, pointee, related
from .roles import Role, lookup, returns_bytes, returns_text
from .status import Status

BUFFERS = ("array", "buf", "cstr", "bigbuf", "cursor", "ptrptr", "format")
BIG = 8192


def random_value(header: Header, ctype: str, canonical: str) -> str:
    values = header.enums.get(canonical.replace("const ", "").removeprefix("enum ")) if "enum " in canonical else None
    if values:
        listed = ", ".join(map(str, values.values()))
        return f"({ctype})pick_enum((const long long[]){{{listed}}}, {len(values)})"
    return f"({ctype})rnd_int()"


def _setup(header: Header, fn: Function, i: int, role: Role) -> list[str]:
    """Picks the input once, shared by both sides."""
    p = role.param
    ctype = p.spelled.replace("const ", "")
    if role.kind in ("int", "offset"):
        value = f"({ctype})rnd_offset()" if role.kind == "offset" else random_value(header, ctype, p.canonical)
        return [f"{ctype} a{i} = {value}; "
                f"cost += (uint64_t)a{i} > 4096 ? 4096 : (size_t)a{i};",
                f'note(" {p.name}=%lld", (long long)a{i});']
    if role.kind in ("format", "key"):
        return varargs.setup(header, fn, i, role.kind)
    if role.kind == "mode":
        return [f"const char *a{i} = pick_mode();"]
    if role.kind == "unit":
        return [f'size_t unit = 1 + rnd() % 8; note(" {p.name}=%zu", unit);']
    if role.kind == "items":
        return [f'note(" {p.name}=%zu", n{role.of} / unit);']
    if role.kind in files.KINDS:
        return ["ready_file();"]
    if role.kind == "real":
        return [f'{ctype} a{i} = rnd_real(); note(" {p.name}=%g", (double)a{i});']
    if role.kind in ("buf", "cursor", "ptrptr"):
        return [f"size_t n{i} = fill({i}, rnd_len()); cost += n{i} * 16;",
                f'note_bytes("{p.name}", master[{i}], n{i});']
    if role.kind == "array":
        element = p.canonical.removeprefix("const ").rstrip(" *")
        values = (f"for (size_t j = 0; j < n{i}; j++) (({element} *)master[{i}])[j] = rnd_real();"
                  if REAL.match(element) else f"fill_random({i}, n{i} * w{i});")
        shown = (f'note_reals("{p.name}", ({element} *)master[{i}], n{i});' if REAL.match(element)
                 else f'note_bytes("{p.name}", master[{i}], n{i} * w{i});')
        return [f"size_t n{i} = rnd() % (rnd() % 2 ? 4 : 200), w{i} = sizeof({element}); {values} cost += n{i} * 16;",
                shown]
    if role.kind == "callback":
        return [f'int on{i} = rnd() % 8 != 0; note(on{i} ? " (recorder)" : " (NULL)");']
    if role.kind == "bigbuf":
        return [f"size_t n{i} = {BIG}; fill_random({i}, n{i});", f'note_bytes("{p.name}", master[{i}], n{i});']
    if role.kind == "cstr":
        return [f"size_t n{i} = fill_cstr({i}, rnd_len()); int null{i} = rnd() % 8 == 0; if (null{i}) n{i} = 0; cost += n{i} * 16;",
                f'if (null{i}) note(" {p.name}=NULL"); else note_bytes("{p.name}", master[{i}], n{i});']
    if role.kind in ("intptr", "outlen"):
        base = f"__typeof__(*({p.spelled})0)"
        value = f"({base})n{role.of}" if role.kind == "outlen" else random_value(
            header, base, p.canonical.replace("*", "").strip())
        room = f"rnd() % 4 ? sizeof({base}) : {BIG}" if role.kind == "intptr" else f"sizeof({base})"
        return [f"static {base} *v{i}[2]; size_t n{i} = {room}; fill_random({i}, n{i}); *({base} *)master[{i}] = {value};",
                f"for (int s = 0; s < 2; s++) v{i}[s] = place(s, {i}, n{i});",
                f'note(" *{p.name}=%lld", (long long)*v{i}[0]);']
    if role.kind == "outptr":
        return [f"static __typeof__(*({p.spelled})0) q{i}[2]; q{i}[0] = q{i}[1] = 0;"]
    if role.kind == "table":
        return [f'static TYPE_{role.struct} s{i}[2]; note(" {p.name}={{"); random_{role.struct}(&s{i}[0]); s{i}[1] = s{i}[0]; note(" }}");']
    if role.kind in ("struct", "value"):
        return [f"static TYPE_{role.struct} s{i}[2]; random_{role.struct}(&s{i}[0]); s{i}[1] = s{i}[0];",
                f'note_bytes("*{p.name}", &s{i}[0], sizeof s{i}[0]);']
    return []


def _argument(fn: Function, i: int, role: Role) -> str:
    if role.kind in ("int", "real", "offset", "mode", "key"):
        return f"a{i}"
    if role.kind == "callback":
        return f"(on{i} ? (void *){callbacks.name(fn, i)} : 0)"
    if role.kind == "len":
        return f"n{role.of}"
    fixed = {"unit": "unit", "items": f"n{role.of} / unit", "path": '"file"', "file": "open_stream()", "fd": 'open("file", O_RDWR)', "obj": f"h_{role.struct}[side]", "null": "0", "reader": "(void *)cb_read",
             "writer": "(void *)cb_write", "version": "f_version[side]()", "cursor": f"&d{i}[side]",
             "objsize": f"sizeof(TYPE_{role.struct})", "outptr": f"&q{i}[side]", "struct": f"&s{i}[side]",
             "table": f"&s{i}[side]", "value": f"s{i}[side]",
             "helper": f"k{i}[side]", "peer": f"k{i}[side]", "found": f"found_{role.struct}[side]", "ptrptr": f"(void *)&p{i}[side]"}
    return fixed.get(role.kind) or (f"b{i}[side]" if role.kind in BUFFERS else f"v{i}[side]")


def _place(header: Header, i: int, role: Role) -> str:
    size = f"n{i} * w{i}" if role.kind == "array" else f"n{i}"
    line = f"    b{i}[side] = place(side, {i}, {size});"
    if role.kind == "cstr":
        line += f" if (null{i}) b{i}[side] = 0;"
    if role.kind == "cursor":
        data, size, at = (f for f, _ in header.structs[role.struct])
        line += f" d{i}[side].{data} = b{i}[side]; d{i}[side].{size} = n{i}; d{i}[side].{at} = 0;"
    if role.kind == "ptrptr":
        line += f" p{i}[side] = b{i}[side];"
    return line


def _written(header: Header, fn: Function, roles: list[Role], i: int) -> str:
    """The number of bytes of buffer `i` the function says it filled."""
    if roles[i].kind == "cursor":
        at = header.structs[roles[i].struct][2][0]
        return f"at_most(d{i}[0].{at}, n{i})"
    if roles[i].kind == "array":
        return f"n{i} * w{i}"
    if roles[i].kind == "ptrptr":
        return f"at_most(p{i}[0] - (unsigned char *)b{i}[0], n{i})"
    reported = next((j for j, r in enumerate(roles) if r.kind == "outlen" and r.of == i), None)
    if reported is not None:
        return f"at_most(*v{reported}[0], n{i})"
    if roles[i].param.canonical.startswith("const"):
        return f"n{i}"
    counted = next((j for j, r in enumerate(roles) if r.kind == "intptr" and LENGTH_NAME.search(r.param.name)
                    and related(r.param.name, roles[i].param.name)), None)
    if counted is not None:
        return f"at_most(*v{counted}[0], n{i})"
    outputs = [r for r in roles if r.kind == "buf" and not r.param.canonical.startswith("const")]
    if fn.ret in ("size_t", "ssize_t") and outputs == [roles[i]]:
        return f"at_most(ret[0]{' * unit' if any(r.kind == 'unit' for r in roles) else ''}, n{i})"
    return f"n{i}"


def _compare(header: Header, fn: Function, roles: list[Role], i: int) -> list[str]:
    role, name = roles[i], roles[i].param.name
    lines = []
    if role.kind == "cursor":
        at = header.structs[role.struct][2][0]
        lines.append(f'if (d{i}[0].{at} != d{i}[1].{at}) {{ differ("{fn.name} sets {name}.{at}"); note(" old=%zu new=%zu", '
                     f"(size_t)d{i}[0].{at}, (size_t)d{i}[1].{at}); }}")
    if role.kind == "ptrptr":
        lines.append(f'if (p{i}[0] - (unsigned char *)b{i}[0] != p{i}[1] - (unsigned char *)b{i}[1]) '
                     f'differ("{fn.name} moves *{name}");')
    if role.kind in BUFFERS:
        written = _written(header, fn, roles, i)
        if not role.param.canonical.startswith("const") or role.kind not in ("cursor", "ptrptr"):
            lines.append(f'if (!c_failed && memcmp(b{i}[0], b{i}[1], {written})) {{ differ("{fn.name} writes {name}"); '
                         f'note_bytes("old", b{i}[0], {written}); note_bytes("new", b{i}[1], {written}); }}')
            if role.kind == "buf" and written.startswith("at_most("):
                lines.append(f'if (!c_failed && !sig[0] && memcmp(b{i}[0], b{i}[1], n{i})) differ("{fn.name} leaves other bytes in {name}");')
    elif role.kind in ("intptr", "outlen"):
        lines.append(f'if (*v{i}[0] != *v{i}[1]) {{ differ("{fn.name} sets *{name}"); note(" old=%lld new=%lld", '
                     f"(long long)*v{i}[0], (long long)*v{i}[1]); }}")
        lines.append(f'if (!sig[0] && !c_failed && memcmp(v{i}[0], v{i}[1], n{i})) {{ differ("{fn.name} writes {name}"); '
                     f'note_bytes("old", v{i}[0], n{i}); note_bytes("new", v{i}[1], n{i}); }}')
    elif role.kind == "outptr":
        lines.append(f'if (!q{i}[0] != !q{i}[1]) {{ differ("{fn.name} sets *{name}"); '
                     f'note(" old=%s new=%s", q{i}[0] ? "set" : "NULL", q{i}[1] ? "set" : "NULL"); }}')
    elif role.kind == "struct":
        differs = structs.differs(header, role.struct, f"s{i}[0]", f"s{i}[1]")
        lines.append(f'if ({differs}) {{ differ("{fn.name} writes *{name}"); '
                     f'note_bytes("old", &s{i}[0], sizeof s{i}[0]); note_bytes("new", &s{i}[1], sizeof s{i}[1]); }}')
    return lines


def _compare_return(header: Header, fn: Function, roles: list[Role]) -> list[str]:
    sig = f'differ("{fn.name} returns");'
    if fn.ret_canonical == "void":
        return []
    if INTEGER.match(fn.ret_canonical):
        return [f'if (ret[0] != ret[1]) {{ {sig} note(" old=%lld new=%lld", (long long)ret[0], (long long)ret[1]); }}']
    if REAL.match(fn.ret_canonical):
        return [f'if (ret[0] != ret[1] && (ret[0] == ret[0] || ret[1] == ret[1])) {{ {sig} note(" old=%.17g new=%.17g", (double)ret[0], (double)ret[1]); }}']
    if value := structs.plain_value(header, fn.ret_canonical):
        return [f"if ({structs.differs(header, value, 'ret[0]', 'ret[1]')}) {{ {sig} "
                'note_bytes("old", &ret[0], sizeof ret[0]); note_bytes("new", &ret[1], sizeof ret[1]); }']
    if returns_text(fn):
        return [f"if (!ret[0] != !ret[1] || (ret[0] && strcmp((char *)ret[0], (char *)ret[1]))) {{ {sig} "
                'note(" old=%s new=%s", ret[0] ? ret[0] : "NULL", ret[1] ? ret[1] : "NULL"); }']
    lines = []
    if returns_bytes(fn):
        i = next(i for i, r in enumerate(roles) if r.kind in ("intptr", "outlen"))
        lines = [f"if (ret[0] && ret[1] && *v{i}[0] == *v{i}[1] && memcmp(ret[0], ret[1], *v{i}[0])) {{ {sig} "
                 f'note_bytes("old", ret[0], *v{i}[0]); note_bytes("new", ret[1], *v{i}[0]); }}',
                 f"if (ret[0] && !sig[0]) remember(ret[0], *v{i}[0]);"]
    return lines + [f'if (!ret[0] != !ret[1]) {{ {sig} note(" old=%s new=%s", ret[0] ? "object" : "NULL", ret[1] ? "object" : "NULL"); }}']


def _make_peer(i: int, role: Role) -> list[str]:
    """Creates another object of the kind under test. It is never freed, since the call may take ownership of it."""
    h = f"h_{role.struct}"
    return [f"static TYPE_{role.struct} *k{i}[2]; k{i}[0] = k{i}[1] = 0;",
            f"if (rnd() % 8) {{ TYPE_{role.struct} *first[2] = {{{h}[0], {h}[1]}}; int made = peer_{role.struct}();",
            f"    for (int s = 0; s < 2; s++) {{ k{i}[s] = {h}[s]; {h}[s] = first[s]; }}",
            f'    if (made != SAME) return made; if (!k{i}[0]) return INVALID; note(" -> {role.param.name}"); }}']


def call(header: Header, status: Status, fn: Function, roles: list[Role], helpers: dict, obj: str | None = None,
         creates: bool = False) -> str:
    buffers = [i for i, r in enumerate(roles) if r.kind in BUFFERS]
    peers = [i for i, r in enumerate(roles) if r.kind == "peer"]
    body = [line for i in peers for line in _make_peer(i, roles[i])]
    body += [f'note("; {fn.name}");', "failed_before += c_failed; c_failed = port_failed = 0;"]
    if fn.ret_canonical != "void":
        body.append(f"static {fn.ret} ret[2];")
    body += [f'if (!found_{r.struct}[0] || !found_{r.struct}[1]) return SAME;' for r in roles if r.kind == "found"]
    body += [f'if (!k{i}[0]) note(" {roles[i].param.name}=NULL");' for i in peers]
    for i, role in sorted(enumerate(roles), key=lambda r: r[1].kind not in BUFFERS):
        body += _setup(header, fn, i, role)
        if i in buffers:
            body.append(f"static void *b{i}[2];")
        if role.kind == "cursor":
            body.append(f"static TYPE_{role.struct} d{i}[2];")
        if role.kind == "ptrptr":
            body.append(f"static unsigned char *p{i}[2];")
        if role.kind == "helper":
            body.append(f"static TYPE_{role.struct} *k{i}[2];")
    body += ["for (side = 0; side < 2; side++) {", "    enter_folder();", *(["    place_extra();"] if fn.variadic else [])]
    body += [_place(header, i, roles[i]) for i in buffers]
    borrowed = [(i, *helpers[r.struct]) for i, r in enumerate(roles) if r.kind == "helper"]
    for i, make, _ in borrowed:
        if header.functions[make].params:
            body += [f"    static TYPE_{roles[i].struct} room{i}[2]; k{i}[side] = memset(&room{i}[side], 0, sizeof *room{i});",
                     f"    if (!CALL(f_{make}[side](k{i}[side]))) return INVALID;"]
        else:
            body.append(f"    if (!CALL(k{i}[side] = f_{make}[side]()) || !k{i}[side]) return INVALID;")
    args = ", ".join(_argument(fn, i, r) for i, r in enumerate(roles)) + (f", {varargs.ARGUMENTS}" if fn.variadic else "")
    assign = "" if fn.ret_canonical == "void" else "ret[side] = "
    body += [
        f"    if (!CALL(({assign}f_{fn.name}[side]({args})))) {{",
        "        if (side == 0) return INVALID;",
        f"        {'' if not assign else f'c_failed = {status.failed(fn, 'ret[0]')};'}",
        f'        differ("{fn.name} stops the new library"); note(caught == SIGALRM ? " it hangs, old returned" : " signal %d, old returned", (int)caught); return DIFF;',
        "    }",
        "}",
    ]
    if assign:
        body.append(f"c_failed = {status.failed(fn, 'ret[0]')}; port_failed = {status.failed(fn, 'ret[1]')};")
    if creates and pointee(fn.ret_canonical) == obj:
        body.append(f"h_{obj}[0] = ret[0]; h_{obj}[1] = ret[1];")
    if looked_up := lookup(header, fn):
        body.append(f"found_{looked_up}[0] = ret[0]; found_{looked_up}[1] = ret[1];")
    body += _compare_return(header, fn, roles)
    for i in range(len(roles)):
        body += _compare(header, fn, roles, i)
    if fn.variadic:
        body.append(f'compare_extra("{fn.name}");')
    body += [f"if (!sig[0]) remember(b{i}[0], {_written(header, fn, roles, i)});" for i in buffers
             if not roles[i].param.canonical.startswith("const")]
    body += [f"for (side = 0; side < 2; side++) CALL(f_{free}[side](k{i}[side]));" for i, _, free in borrowed if free]
    if any(r.kind in files.KINDS for r in roles):
        body.append(f'compare_files("{fn.name}");')
    if not obj and any(r.kind == "table" for r in roles):
        body.append(f'compare_events("{fn.name}");')
    body.append("return sig[0] ? DIFF : SAME;")
    return "\n".join([f"static int x_{fn.name}(void) {{", *("    " + line for line in body), "}"])
