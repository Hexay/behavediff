"""Reads function declarations and struct layouts from a C header through clang's JSON AST."""

import json
import re
import subprocess
from dataclasses import dataclass, field


@dataclass
class Param:
    name: str
    spelled: str
    canonical: str


@dataclass
class Function:
    name: str
    ret: str
    ret_canonical: str
    params: list[Param]
    variadic: bool
    formatted: bool = False


@dataclass
class Header:
    functions: dict[str, Function] = field(default_factory=dict)
    structs: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    typedefs: dict[str, str] = field(default_factory=dict)
    anonymous: set[str] = field(default_factory=set)
    unions: set[str] = field(default_factory=set)
    enums: dict[str, dict[str, int]] = field(default_factory=dict)
    macros: dict[str, int] = field(default_factory=dict)

    def c_name(self, struct: str) -> str:
        return struct if struct in self.anonymous else f"{'union' if struct in self.unions else 'struct'} {struct}"

    def canonical(self, spelled: str) -> str:
        """Expands typedefs word by word; enough for the plain C types in library headers."""
        seen = 0
        text = re.sub(r"\b(volatile|restrict|register)\b", "", spelled)
        while seen < 20:
            seen += 1
            new = re.sub(
                r"(?<!struct )(?<!union )(?<!enum )\b[A-Za-z_]\w*\b",
                lambda m: self.typedefs.get(m[0], m[0]),
                text,
            )
            if new == text:
                break
            text = new
        return re.sub(r"\s+", " ", text).replace("* const", "*").replace("*const", "*").strip()


def _split_ret(fn_type: str) -> str:
    return fn_type[: fn_type.index("(")].strip()


def _enum_values(node: dict) -> dict[str, int]:
    values, following = {}, 0
    for constant in (c for c in node.get("inner", []) if c["kind"] == "EnumConstantDecl"):
        explicit = next((int(e["value"]) for e in constant.get("inner", []) if "value" in e), following)
        values[constant["name"]] = explicit
        following = explicit + 1
    return values


def _clang(path: str, include_dirs: list[str], *flags: str) -> str:
    cmd = ["clang", *flags, "-w", "-include", "stdio.h", *(f"-I{d}" for d in include_dirs), "-x", "c", path]
    return subprocess.run(cmd, check=True, capture_output=True, encoding="utf-8", errors="replace").stdout


def _macros(text: str) -> dict[str, int]:
    """Macros that stand for one whole number."""
    found = re.findall(r"^#define (\w+) \(?(-?(?:0[xX][0-9a-fA-F]+|0|[1-9]\d*))[uUlL]*\)?$", text, re.M)
    return {name: int(value, 0) for name, value in found}


def parse(path: str, include_dirs: list[str]) -> Header:
    ast = json.loads(_clang(path, include_dirs, "-fsyntax-only", "-Xclang", "-ast-dump=json"))
    header = Header(macros=_macros(_clang(path, include_dirs, "-E", "-dM")))
    raw, unnamed, unnamed_enums = [], {}, {}
    for node in ast["inner"]:
        kind, name = node["kind"], node.get("name")
        if kind == "TypedefDecl":
            header.typedefs[name] = node["type"]["qualType"]
            owned = next((i["ownedTagDecl"]["id"] for i in node.get("inner", []) if "ownedTagDecl" in i), None)
            if owned in unnamed:
                header.structs[name] = unnamed[owned]
                header.anonymous.add(name)
            if owned in unnamed_enums:
                header.enums[name] = unnamed_enums[owned]
        elif kind == "EnumDecl":
            values = _enum_values(node)
            if name:
                header.enums[name] = values
            else:
                unnamed_enums[node["id"]] = values
        elif kind == "RecordDecl" and node.get("completeDefinition"):
            fields = [f for f in node.get("inner", []) if f["kind"] == "FieldDecl"]
            layout = [(f["name"], f["type"]["qualType"]) for f in fields if "name" in f]
            if name and node.get("tagUsed") == "union":
                header.unions.add(name)
            elif name:
                header.structs[name] = layout
            else:
                unnamed[node["id"]] = layout
        elif kind == "FunctionDecl":
            raw.append(node)
    for name, target in list(header.typedefs.items()):
        if target in (name, f"struct {name}"):
            header.typedefs[name] = f"struct {name}"
    for node in raw:
        ret = _split_ret(node["type"]["qualType"])
        params = [
            Param(p.get("name", f"arg{i}"), p["type"]["qualType"], header.canonical(p["type"]["qualType"]))
            for i, p in enumerate(q for q in node.get("inner", []) if q["kind"] == "ParmVarDecl")
        ]
        header.functions[node["name"]] = Function(
            node["name"], ret, header.canonical(ret), params, node.get("variadic", False),
            any(q["kind"] == "FormatAttr" for q in node.get("inner", []))
        )
    return header
