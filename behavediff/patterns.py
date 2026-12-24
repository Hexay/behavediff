"""Recognises C types from their canonical spelling."""

import re

INTEGER = re.compile(
    r"^(const )?(_Bool|bool|(signed |unsigned )?(char|short|int|long|long long)|unsigned|enum \w+)( int)?$"
)
BYTE_POINTER = re.compile(r"^(const )?(void|char|unsigned char|signed char) ?(\*|\[\])$")
REAL = re.compile(r"^(const )?(float|double)$")
INT_POINTER = re.compile(r"^(unsigned |signed )?(short|int|long|long long|enum \w+)( int)? ?\*$")
NUMBERS = re.compile(r"^(const )?((unsigned |signed )?(short|int|long|long long)( int)?|float|double) ?\*$")
OUT_POINTER = re.compile(r"^(const )?(unsigned char|char|void) ?\*\*$")
STRUCT_POINTER = re.compile(r"^(const )?(?:struct|union) (\w+) ?\*$")
STRUCT_VALUE = re.compile(r"^(?:const )?struct (\w+)$")
FIXED_ARRAY = re.compile(r"^([^\[]*?) ?\[(\d+)\]$")
CALLBACK = re.compile(r"^int \(\*\)\((.*)\)$")
FUNCTION_POINTER = re.compile(r"\(\*\)\(")
STRING = re.compile(r"^const char ?\*$")
LENGTH_NAME = re.compile(r"len|size|count|avail|bytes|capacity|^n$", re.I)
MAYBE_LENGTH = re.compile(r"len|size|sz|count|avail|bytes|cap|max|num|room|^(n|c|cc|nb|nmemb|arg\d+)$", re.I)
GENERIC_WORDS = {"size", "len", "length", "count", "avail", "available", "bytes", "buffer", "buf", "next", "capacity"}


def pointee(canonical: str) -> str | None:
    m = STRUCT_POINTER.match(canonical)
    return m[2] if m else None


def related(a: str, b: str) -> bool:
    words = [{w.lower() for w in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+", n)} - GENERIC_WORDS for n in (a, b)]
    return bool(words[0] & words[1])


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
