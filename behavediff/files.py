"""Finds the parameters that lead to a file. Each side works in its own folder, on its own copy of the file."""

import re

from .header import Function
from .patterns import LENGTH_NAME, STRING, pointee

KINDS = ("path", "mode", "file", "fd")
OPENS = re.compile(r"[Oo]pen|[Ff]ile")
PATH_NAME = re.compile(r"file_?name|path", re.I)
TAKES_FD = re.compile(r"[A-Za-z_](fd|Fd|FD|dopen|fdopen|FdOpen)(Ext)?$")
UNNAMED = re.compile(r"arg\d+$")


def is_file(canonical: str) -> bool:
    return pointee(canonical) == "_IO_FILE"


def find(fn: Function) -> dict[int, str]:
    """Position -> kind for every parameter that names, opens or is a file."""
    found = {}
    texts = [i for i, p in enumerate(fn.params) if STRING.match(p.canonical)]
    numbers = [i for i, p in enumerate(fn.params) if p.canonical == "int"]
    for i, p in enumerate(fn.params):
        if is_file(p.canonical):
            found[i] = "file"
    path = next((i for i in texts if PATH_NAME.search(fn.params[i].name)), None)
    if path is None and texts and OPENS.search(fn.name) and not found and not TAKES_FD.search(fn.name):
        after = fn.params[texts[0] + 1] if texts[0] + 1 < len(fn.params) else None
        path = None if after and LENGTH_NAME.search(after.name) else texts[0]
    if path is not None:
        found[path] = "path"
    descriptor = next((i for i in numbers if fn.params[i].name == "fd"), numbers[0] if numbers and TAKES_FD.search(fn.name) else None)
    if descriptor is not None:
        found[descriptor] = "fd"
    rest = [i for i in texts if found and i not in found and (fn.params[i].name == "mode" or UNNAMED.match(fn.params[i].name))]
    found.update({i: "mode" for i in rest})
    if len(rest) > 1:
        found[rest[0]] = "path"
    return found
