"""Guesses what each C parameter means, so a harness can be written without a person."""

import re
from dataclasses import dataclass

from .header import Function, Header, Param

INTEGER = re.compile(
    r"^(const )?(_Bool|bool|(signed |unsigned )?(char|short|int|long|long long)|unsigned|enum \w+)( int)?$"
)
BYTE_POINTER = re.compile(r"^(const )?(void|char|unsigned char|signed char) ?(\*|\[\])$")
REAL = re.compile(r"^(const )?(float|double)$")
INT_POINTER = re.compile(r"^(unsigned |signed )?(short|int|long|long long|enum \w+)( int)? ?\*$")
OUT_POINTER = re.compile(r"^(const )?(unsigned char|char|void) ?\*\*$")
STRUCT_POINTER = re.compile(r"^(const )?(?:struct|union) (\w+) ?\*$")
CALLBACK = re.compile(r"^int \(\*\)\((.*)\)$")
FUNCTION_POINTER = re.compile(r"\(\*\)\(")
STRING = re.compile(r"^const char ?\*$")
LENGTH_NAME = re.compile(r"len|size|count|avail|bytes|capacity|^n$", re.I)
GENERIC_WORDS = {"size", "len", "length", "count", "avail", "available", "bytes", "buffer", "buf", "next", "capacity"}
TOUCHES_FILES = re.compile(r"file_?name|path|handle(?!r)|^fd$", re.I)

OPENS_FILES = re.compile(r"[Oo]pen|[Ff]ile")


class Unsupported(Exception):
    pass


@dataclass
class Role:
    """kind: int, real, len, cstr, buf, bigbuf, cursor, ptrptr, outlen, intptr, array, struct, obj, peer, helper, callback, null, outptr, reader, writer,
    version or objsize. `of` links a length to its buffer."""

    kind: str
    param: Param
    of: int | None = None
    struct: str | None = None


def is_plain_struct(header: Header, name: str) -> bool:
    fields = header.structs.get(name)
    return bool(fields) and all(INTEGER.match(header.canonical(t)) for _, t in fields)


def is_cursor(header: Header, name: str) -> bool:
    """A struct of exactly (byte pointer, size, position)."""
    types = [header.canonical(t) for _, t in header.structs.get(name, [])]
    return len(types) == 3 and bool(BYTE_POINTER.match(types[0])) and all(map(INTEGER.match, types[1:]))


def pointee(p_canonical: str) -> str | None:
    m = STRUCT_POINTER.match(p_canonical)
    return m[2] if m else None


def related(a: str, b: str) -> bool:
    words = [{w.lower() for w in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+", n)} - GENERIC_WORDS for n in (a, b)]
    return bool(words[0] & words[1])


def returns_bytes(fn: Function) -> bool:
    """A byte pointer returned together with its length through one `size *` parameter."""
    lengths = [p for p in fn.params if INT_POINTER.match(p.canonical) and LENGTH_NAME.search(p.name)]
    return bool(BYTE_POINTER.match(fn.ret_canonical)) and not STRING.match(fn.ret_canonical) and len(lengths) == 1


def _is_int(p: Param) -> bool:
    return bool(INTEGER.match(p.canonical))


def _is_opaque(header: Header, p: Param) -> bool:
    """True for a named handle such as BZFILE, which is only a typedef of void."""
    word = p.spelled.replace("const", "").replace("*", "").strip()
    return "*" in p.spelled and header.typedefs.get(word) == "void"


def classify(header: Header, fn: Function, obj: str | None = None, helpers: dict | None = None,
             peers: bool = False) -> list[Role]:
    """`obj` names the struct whose live instance the test keeps; without it, objects are refused.
    Creators get NULL callbacks; setters get one that records its calls.
    `helpers` maps other structs to a no-argument function that creates one.
    `peers` says that a second object of the same type can be created for the call."""
    if fn.variadic:
        raise Unsupported("variadic")
    if OPENS_FILES.search(fn.name) and any(STRING.match(p.canonical) for p in fn.params):
        raise Unsupported("opens files")
    if re.search(r"[Ff]ree|[Rr]ealloc", fn.name) and any(p.canonical == "void *" for p in fn.params):
        raise Unsupported("frees a raw pointer")
    ret = fn.ret_canonical
    makes_obj = obj and pointee(ret) == obj
    if not (makes_obj or ret == "void" or INTEGER.match(ret) or REAL.match(ret) or ret == "char *" or STRING.match(ret) or returns_bytes(fn)):
        raise Unsupported(f"returns {fn.ret}")
    roles: list[Role | None] = [None] * len(fn.params)
    has_callback = any(FUNCTION_POINTER.search(p.canonical) for p in fn.params)
    for i, p in enumerate(fn.params):
        if TOUCHES_FILES.search(p.name) and pointee(p.canonical) is None:
            raise Unsupported(f"{p.name}: opens files")
        if _is_opaque(header, p):
            raise Unsupported(f"{p.name}: object {p.spelled}")
        if p.name == "version" and STRING.match(p.canonical):
            roles[i] = Role("version", p)
        elif p.name == "stream_size" and obj:
            roles[i] = Role("objsize", p, struct=obj)
        elif BYTE_POINTER.match(p.canonical):
            if p.canonical == "void *" and has_callback:
                roles[i] = Role("null", p)
            else:
                _pair_length(fn, roles, i)
        elif OUT_POINTER.match(p.canonical):
            _pair_remaining(fn, roles, i)
        elif INT_POINTER.match(p.canonical) and roles[i] is None:
            _pair_count(fn, roles, i)
    _pair_in_order(fn, roles)
    seen_obj = False
    for i, p in enumerate(fn.params):
        if roles[i] is None:
            is_obj = obj is not None and pointee(p.canonical) == obj
            if is_obj and seen_obj:
                if not peers:
                    raise Unsupported(f"{p.name}: second object")
                roles[i] = Role("peer", p, struct=obj)
                continue
            seen_obj |= is_obj
            if FUNCTION_POINTER.search(p.canonical) and not CALLBACK.match(p.canonical) and (makes_obj or (obj and ret == "void")):
                roles[i] = Role("null" if makes_obj else "callback", p)
                continue
            roles[i] = Role("obj", p, struct=obj) if is_obj else _single(header, p, obj, helpers or {})
    _pair_leftover(roles)
    return roles


def _pair_in_order(fn: Function, roles: list) -> None:
    """(source, dest, size, size): with no helpful names, the sizes follow the order of the buffers."""
    buffers = [i for i, p in enumerate(fn.params) if BYTE_POINTER.match(p.canonical)]
    named = {r.of for r in roles if r and r.kind in ("len", "outlen") and related(r.param.name, fn.params[r.of].name)}
    sizes = [i for i, p in enumerate(fn.params) if _is_int(p) and LENGTH_NAME.search(p.name)]
    if len(buffers) == len(sizes) == 2 and not named and buffers[1] < sizes[0]:
        for b, s in zip(buffers, sizes):
            roles[b], roles[s] = Role("buf", fn.params[b]), Role("len", fn.params[s], of=b)


def _pair_leftover(roles: list[Role]) -> None:
    """One text of unknown size and one unused length belong together, such as src and compressedSize."""
    texts = [i for i, r in enumerate(roles) if r.kind == "cstr"]
    lengths = [i for i, r in enumerate(roles) if r.kind == "int" and LENGTH_NAME.search(r.param.name)]
    if len(texts) == len(lengths) == 1:
        roles[texts[0]].kind = "buf"
        roles[lengths[0]] = Role("len", roles[lengths[0]].param, of=texts[0])


def _pair_count(fn: Function, roles: list, i: int) -> None:
    """`int *values, size count`: an array of numbers."""
    after = fn.params[i + 1] if i + 1 < len(fn.params) else None
    if after and _is_int(after) and (LENGTH_NAME.search(after.name) or re.match(r"arg\d+$", after.name)):
        roles[i], roles[i + 1] = Role("array", fn.params[i]), Role("len", after, of=i)


def _pair_remaining(fn: Function, roles: list, i: int) -> None:
    """`size *available, byte **next`: the function moves the pointer and lowers the count."""
    for j in (i - 1, i + 1):
        if 0 <= j < len(roles) and roles[j] is None:
            p = fn.params[j]
            if INT_POINTER.match(p.canonical) and LENGTH_NAME.search(p.name) and related(p.name, fn.params[i].name):
                roles[i], roles[j] = Role("ptrptr", fn.params[i]), Role("outlen", p, of=i)
                return


def _named_length(fn: Function, roles: list, i: int) -> int | None:
    """Position of the length whose name shares a word with buffer `i`, such as src and srcSize."""
    buffer = fn.params[i].name
    fits = [j for j, p in enumerate(fn.params) if roles[j] is None and (_is_int(p) or INT_POINTER.match(p.canonical))
            and (LENGTH_NAME.search(p.name) and related(p.name, buffer) or _is_int(p) and p.name.startswith(buffer))]
    return min(fits, key=lambda j: abs(j - i), default=None)


def is_guess(roles: list[Role]) -> bool:
    """True when the header does not say how big a buffer must be, or whether an object may be left out."""
    kinds = {r.kind for r in roles}
    sized_output = any(r.kind == "buf" and not r.param.canonical.startswith("const") for r in roles)
    return "bigbuf" in kinds or any(r.kind == "null" and r.struct for r in roles) or ("cstr" in kinds and sized_output)


def _pair_length(fn: Function, roles: list, i: int) -> None:
    p, params = fn.params[i], fn.params
    named = _named_length(fn, roles, i)
    if named is not None:
        roles[i] = Role("buf", p)
        roles[named] = Role("len" if _is_int(params[named]) else "outlen", params[named], of=i)
        return
    after = params[i + 1] if i + 1 < len(params) else None
    before = params[i - 1] if i > 0 and roles[i - 1] is None else None
    roles[i] = Role("buf", p)
    if after and _is_int(after) and not (STRING.match(p.canonical) and not LENGTH_NAME.search(after.name)):
        roles[i + 1] = Role("len", after, of=i)
    elif after and INT_POINTER.match(after.canonical) and LENGTH_NAME.search(after.name):
        roles[i + 1] = Role("outlen", after, of=i)
    elif before and _is_int(before) and LENGTH_NAME.search(before.name):
        roles[i - 1] = Role("len", before, of=i)
    elif STRING.match(p.canonical):
        roles[i] = Role("cstr", p)
    else:
        roles[i] = Role("bigbuf", p)


def _single(header: Header, p: Param, obj: str | None, helpers: dict) -> Role:
    if _is_int(p):
        return Role("int", p)
    if REAL.match(p.canonical):
        return Role("real", p)
    if INT_POINTER.match(p.canonical):
        return Role("intptr", p)
    callback = CALLBACK.match(p.canonical)
    if callback and obj:
        args = [a.strip() for a in callback[1].split(",")]
        for a, b in zip(args, args[1:]):
            if BYTE_POINTER.match(a) and INTEGER.match(b):
                return Role("writer" if a.startswith("const") else "reader", p)
    if OUT_POINTER.match(p.canonical):
        return Role("outptr", p)
    struct = pointee(p.canonical)
    if struct and is_plain_struct(header, struct):
        return Role("struct", p, struct=struct)
    if struct and is_cursor(header, struct):
        return Role("cursor", p, struct=struct)
    if struct and obj:
        return Role("helper" if struct in helpers else "null", p, struct=struct)
    if struct:
        raise Unsupported(f"{p.name}: object {struct}")
    raise Unsupported(f"{p.name}: {p.spelled}")
