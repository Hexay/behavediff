"""Works out how a library reports failure, from its header alone."""

import re

from .header import Function, Header
from .patterns import INTEGER, pointee


ANSWERS = re.compile(r"Is[A-Z]|Has[A-Z]|_is_|_has_")


class Status:
    def __init__(self, header: Header, header_text: str, names: list[str]):
        ok = re.search(r"#\s*define\s+\w*_(?:OK|SUCCESS)\s+\(?(-?\d+)", header_text)
        zero_is_error = re.search(r"#\s*define\s+\w*_ERROR\s+\(?0\)?\s", header_text)
        self.int_failure = None
        if ok:
            self.int_failure = "{0} == 0" if ok[1] != "0" and zero_is_error else "{0} < 0"
        elif re.search(r"_FALSE\b", header_text):
            self.int_failure = "{0} == 0"
        self.enums = header.enums
        self.checker = next((n for n in names if n.lower().endswith("iserror") and len(header.functions[n].params) == 1
                             and INTEGER.match(header.functions[n].params[0].canonical)), None)
        self.checked_type = header.functions[self.checker].params[0].canonical if self.checker else None

    def failed(self, fn: Function, value: str) -> str:
        """A C expression that is true when `value`, returned by `fn`, means failure."""
        if pointee(fn.ret_canonical):
            return f"!{value}"
        if self.checker and fn.name != self.checker and fn.ret_canonical == self.checked_type:
            return f"f_iserror({value})"
        zero_names = [n for n, v in self.enums.get(fn.ret_canonical.removeprefix("enum "), {}).items() if v == 0]
        if any(re.search(r"_ERROR(_|$)", n) for n in zero_names):
            return f"({value} == 0)"
        if any(re.search(r"(^|_)(OK|SUCCESS)$", n) for n in zero_names):
            return f"({value} != 0)"
        if self.int_failure and fn.ret_canonical == "int" and not ANSWERS.search(fn.name):
            return f"({self.int_failure.format(value)})"
        if fn.ret_canonical in ("int", "long", "long long") and not ANSWERS.search(fn.name):
            return f"({value} < 0)"
        return "0"
