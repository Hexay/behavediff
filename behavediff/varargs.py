"""Functions with variable arguments: printf-like ones, and ones where a number says what follows, such as `set(obj, tag, ...)`."""

import re

from .header import Function, Header
from .patterns import INTEGER, STRING

GETS = re.compile(r"[Gg]et(?![a-z])|_get_")
FEWEST_KEYS = 3
KEYED = 4  # KEYED in varargs.h


def style(fn: Function) -> str | None:
    """"format" or "key", after the last named parameter; None when what follows cannot be known."""
    last = fn.params[-1].canonical if fn.params else ""
    if STRING.match(last) and (fn.formatted or "printf" in fn.name) and "scanf" not in fn.name:
        return "format"
    return "key" if INTEGER.match(last) else None


def _key_name(header: Header, fn: Function) -> str:
    """The name of the key; an unnamed one is called what a function with the same parameters calls it."""
    types = [p.canonical for p in fn.params]
    alike = [fn, *(g for g in header.functions.values() if g.variadic and [p.canonical for p in g.params] == types)]
    return next((n for g in alike if not re.match(r"arg\d+$", n := g.params[-1].name)), "")


def keys(header: Header, fn: Function) -> list[int]:
    """Values for the key: its enum, or the macros named after it, such as TIFFTAG_ARTIST for `tag`."""
    last = fn.params[-1]
    if "enum " in last.canonical:
        return sorted(set(header.enums.get(last.canonical.replace("const ", "").removeprefix("enum "), {}).values()))
    name = _key_name(header, fn)
    if len(name) < 3:
        return []
    named = re.compile(rf"{re.escape(name)}_|_{re.escape(name)}$", re.I)
    found = sorted({value for macro, value in header.macros.items() if named.search(macro)})
    return found if len(found) >= FEWEST_KEYS else []


def keyed(header: Header, names: list[str]) -> set[str]:
    """Functions whose arguments are chosen without knowing what the key asks for."""
    return {n for n in names if header.functions[n].variadic and style(header.functions[n]) == "key"}


def setup(header: Header, fn: Function, i: int, kind: str) -> list[str]:
    p = fn.params[i]
    if kind == "format":
        return [f"size_t n{i} = make_format({i}); cost += n{i} * 16;",
                f'note(" {p.name}=\\"%s\\"", (char *)master[{i}]); note_extra();']
    ctype = p.spelled.replace("const ", "")
    values = keys(header, fn)
    listed = ", ".join(map(str, values)) or "0"
    gets = bool(GETS.search(fn.name))
    shown = f'note(" ({KEYED} buffers)");' if gets else "note_extra();"
    return [f"{ctype} a{i} = ({ctype})pick_key((const long long[]){{{listed}}}, {len(values)});",
            f'note(" {p.name}=%lld", (long long)a{i}); make_extra({int(gets)}); {shown}']


ARGUMENTS = ", ".join([f"extra[{i}]" for i in range(8)] + [f"reals[{i}]" for i in range(8)])
