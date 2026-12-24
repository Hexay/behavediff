"""Writes callbacks that record every event they receive, so both sides' events can be compared."""

from .header import Function
from .patterns import INTEGER, STRING, signature


def name(fn: Function, i: int) -> str:
    return f"event_{fn.name}_{i}"


def _is_length(params: list[str], j: int) -> bool:
    return j < len(params) and bool(INTEGER.match(params[j])) and "enum" not in params[j]


def _record(params: list[str], j: int) -> str:
    kind = params[j]
    if INTEGER.match(kind):
        return f"event_int((long long)p{j});"
    if STRING.match(kind):
        return f"event_text(p{j}, {f'(long long)p{j + 1}' if _is_length(params, j + 1) else '-1'});"
    return f"event_int(p{j} != 0);"


def recorder(function: str, label: str, canonical: str) -> str:
    ret, params = signature(canonical)
    declared = ", ".join(f"{'const void *' if '*' in p else p + ' '}p{j}" for j, p in enumerate(params)) or "void"
    body = " ".join(_record(params, j) for j in range(len(params)))
    back = "" if ret == "void" else " return callback_answer;"
    return f'static {ret} {function}({declared}) {{ event_begin("{label}"); {body}{back} }}'


def recorders(members: dict, functions: dict[str, Function]) -> list[str]:
    return [recorder(name(functions[n], i), n, r.param.canonical) for n, (roles, _) in members.items()
            for i, r in enumerate(roles) if r.kind == "callback"]
