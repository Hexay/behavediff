"""Tests that the C decoder can undo the port's encoder, for ports allowed to encode differently."""

import re

from .header import Header
from .roles import Role
from .status import Status

PAIRS = [("compress", "uncompress"), ("compress", "decompress"), ("Compress", "Decompress"), ("encode", "decode")]
ENCODES = re.compile(r"(?<![uU]n)(?<![dD]e)compress|Compress|deflate|encode|Encode")


def is_encoder(name: str) -> bool:
    return bool(ENCODES.search(name))


def _sides(roles: list[Role]) -> tuple[int, int, int | None] | None:
    """(destination, source, reported length) positions for a whole-buffer encoder or decoder."""
    buffers = [i for i, r in enumerate(roles) if r.kind == "buf"]
    if len(buffers) != 2 or any(r.kind not in ("buf", "len", "outlen", "int") for r in roles):
        return None
    sized = {r.of for r in roles if r.kind == "outlen"}
    dest = min(buffers, key=lambda i: (roles[i].param.canonical.startswith("const"), i not in sized, i))
    source = next(i for i in buffers if i != dest)
    return dest, source, next((i for i, r in enumerate(roles) if r.kind == "outlen" and r.of == dest), None)


def find_pairs(members: dict[str, tuple[list[Role], str | None]]) -> list[tuple[str, str]]:
    pairs = []
    for name, (roles, obj) in members.items():
        base = re.sub(r"\d+$", "", name)
        for forward, back in PAIRS:
            other = base.replace(forward, back)
            if other not in members:
                other = other.replace("Encoder", "Decoder")
            if is_encoder(name) and other != name and other in members and not obj and not members[other][1]:
                if _sides(roles) and _sides(members[other][0]):
                    pairs.append((name, other))
                    break
    return pairs


def _call(header: Header, status: Status, name: str, roles: list[Role], side: int, tag: str, source: str, size: str) -> str:
    dest, src, reported = _sides(roles)
    args = []
    for i, r in enumerate(roles):
        if i in (dest, src):
            args.append(f"{tag}_out" if i == dest else f"(void *){source}")
        elif r.kind == "outlen":
            args.append(f"&{tag}_n")
        elif r.kind == "len":
            args.append(size if r.of == src else f"sizeof {tag}_out")
        else:
            args.append(f"({r.param.spelled})(rnd() % 10)" if tag == "enc" else "0")
    kind = "size_t" if reported is None else f"__typeof__(*({roles[reported].param.spelled})0)"
    fn = header.functions[name]
    made = f"{tag}_n = {tag}_ret;" if reported is None else ""
    return f"""    static unsigned char {tag}_out[SLOT_BYTES]; {kind} {tag}_n = sizeof {tag}_out; {fn.ret} {tag}_ret;
    if (!CALL({tag}_ret = f_{name}[{side}]({", ".join(args)}))) return INVALID;
    if ({status.failed(fn, f"{tag}_ret")}) {{ bad = 1; }} {made}"""


def test_pair(header: Header, status: Status, members: dict, encoder: str, decoder: str) -> str:
    enc = _call(header, status, encoder, members[encoder][0], 1, "enc", "master[0]", "n")
    dec = _call(header, status, decoder, members[decoder][0], 0, "dec", "enc_out", "enc_n")
    return f"""static int round_{encoder}(void) {{
    size_t n = fill(0, rnd_len()); int bad = 0;
{enc}
    if (bad) return INVALID;
{dec}
    if (bad || dec_n != n || memcmp(dec_out, master[0], n)) {{
        note_bytes("source", master[0], n); differ("{encoder} output cannot be decoded by the old library"); return DIFF;
    }}
    return SAME;
}}"""
