"""Writes callbacks that record every event they receive, so both sides' events can be compared."""

import re

from .header import Function
from .roles import FUNCTION_POINTER, INTEGER, STRING, Role


def _split(params: str) -> list[str]:
    """Splits a C parameter list at its top-level commas."""
    parts, depth = [""], 0
    for ch in params:
        depth += (ch == "(") - (ch == ")")
        if ch == "," and depth == 0:
            parts.append("")
        else:
            parts[-1] += ch
    return [p.strip() for p in parts if p.strip() not in ("", "void")]


def signature(canonical: str) -> tuple[str, list[str]] | None:
    """(return type, parameter types) when a recorder can be written for this function pointer."""
    m = re.match(r"^(.*?) ?\(\*\)\((.*)\)$", canonical)
    if not m:
        return None
    ret, params = m[1].strip(), _split(m[2])
    simple = all("*" in p or INTEGER.match(p) for p in params)
    return (ret, params) if simple and (ret == "void" or INTEGER.match(ret)) else None


def name(fn: Function, i: int) -> str:
    return f"event_{fn.name}_{i}"


def _record(params: list[str], j: int) -> str:
    kind = params[j]
    if INTEGER.match(kind):
        return f'event_int((long long)p{j});'
    if STRING.match(kind):
        sized = j + 1 < len(params) and params[j + 1] == "int"
        return f"event_text(p{j}, {f'p{j + 1}' if sized else '-1'});"
    return f"event_int(p{j} != 0);"


def recorder(fn: Function, i: int, role: Role) -> str:
    ret, params = signature(role.param.canonical)
    declared = ", ".join(f"{'const void *' if '*' in p else p + ' '}p{j}" for j, p in enumerate(params)) or "void"
    body = " ".join(_record(params, j) for j in range(len(params)))
    back = "" if ret == "void" else " return callback_answer;"
    return f'static {ret} {name(fn, i)}({declared}) {{ event_begin("{fn.name}"); {body}{back} }}'


def recorders(members: dict, functions: dict[str, Function]) -> list[str]:
    return [recorder(functions[n], i, r) for n, (roles, _) in members.items()
            for i, r in enumerate(roles) if r.kind == "callback"]


def is_recordable(canonical: str) -> bool:
    return bool(FUNCTION_POINTER.search(canonical)) and signature(canonical) is not None
