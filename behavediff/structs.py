"""Code for structs the test fills in by itself: plain data, and tables of callbacks."""

from . import callbacks
from .header import Header
from .patterns import BYTE_POINTER, FIXED_ARRAY, FUNCTION_POINTER, INTEGER, STRUCT_VALUE, signature


def is_plain(header: Header, name: str) -> bool:
    """Only integers and fixed arrays of them."""
    def simple(canonical: str) -> bool:
        array = FIXED_ARRAY.match(canonical)
        return bool(INTEGER.match(array[1] if array else canonical))

    fields = header.structs.get(name)
    return bool(fields) and all(simple(header.canonical(t)) for _, t in fields)


def plain_value(header: Header, canonical: str) -> str | None:
    """The struct behind a parameter or result that is passed by value."""
    m = STRUCT_VALUE.match(canonical)
    return m[1] if m and is_plain(header, m[1]) else None


def is_table(header: Header, name: str) -> bool:
    """Callbacks that can all be recorded, perhaps with integers and a `void *` for the caller's own use."""
    kinds = [header.canonical(t) for _, t in header.structs.get(name, [])]
    known = all(INTEGER.match(k) or k == "void *" or signature(k) for k in kinds)
    return known and any(FUNCTION_POINTER.search(k) for k in kinds)


def _text(kind: str) -> bool:
    return kind == "char"


def random_plain(header: Header, name: str, random_value) -> str:
    lines = []
    for field, ctype in header.structs[name]:
        kind = header.canonical(ctype)
        array = FIXED_ARRAY.match(kind)
        if array:
            lines.append(f"for (size_t i = 0; i < sizeof s->{field}; i++) ((unsigned char *)s->{field})[i] = rnd();")
            if _text(array[1]):
                lines.append(f"s->{field}[sizeof s->{field} - 1] = 0;")
        else:
            value = "rnd() & 1" if kind in ("_Bool", "bool") else random_value(header, ctype, kind)
            lines.append(f"s->{field} = {value};")
    body = "\n".join(f"    {line}" for line in lines)
    return f"static void random_{name}(TYPE_{name} *s) {{\n    memset(s, 0, sizeof *s);\n{body}\n}}"


def differs(header: Header, name: str, a: str, b: str) -> str:
    """A C expression comparing field by field, since padding may hold anything."""
    tests = []
    for field, ctype in header.structs[name]:
        array = FIXED_ARRAY.match(header.canonical(ctype))
        if array and _text(array[1]):
            tests.append(f"strncmp({a}.{field}, {b}.{field}, sizeof {a}.{field})")
        elif array:
            tests.append(f"memcmp({a}.{field}, {b}.{field}, sizeof {a}.{field})")
        else:
            tests.append(f"{a}.{field} != {b}.{field}")
    return " || ".join(tests)


def _recorder(name: str, field: str) -> str:
    return f"event_{name}_{field}"


def table(header: Header, name: str) -> str:
    """Recorders for every callback in the struct, and a function that fills it in, now and then leaving one out."""
    recorders, lines = [], []
    for field, ctype in header.structs[name]:
        kind = header.canonical(ctype)
        if signature(kind):
            recorders.append(callbacks.recorder(_recorder(name, field), field, kind))
            lines.append(f"if (rnd() % 24) s->{field} = (void *){_recorder(name, field)}; else note(\" {field}=NULL\");")
        elif not BYTE_POINTER.match(kind):
            lines.append(f"if (rnd() % 2) s->{field} = rnd_int(); note(\" {field}=%lld\", (long long)s->{field});")
    body = "\n".join(f"    {line}" for line in lines)
    fill = f"static void random_{name}(TYPE_{name} *s) {{\n    memset(s, 0, sizeof *s);\n{body}\n}}"
    return "\n".join([*recorders, fill])
