# behavediff

**Find out what a C library upgrade really changes.**

ABI checkers tell you whether a function still has the same signature. behavediff tells you whether it still
gives the same answers. Give it a header and two builds of the library. It writes the test program itself, runs
millions of calls against both builds, and shows the shortest example it found of each difference.

```console
$ behavediff cJSON.h libcjson-1.7.15.so libcjson-1.7.18.so

Different result (3 functions)

  cJSON_PrintUnformatted
    cJSON_CreateNumber num=-0
    cJSON_PrintUnformatted
        => cJSON_PrintUnformatted returns: old=-0 new=0
```

You write no tests and no configuration. (Output shortened.)

## What it found in real upgrades

Each of these was confirmed by calling both versions directly, without behavediff.

| Upgrade | Call | Old | New |
| --- | --- | --- | --- |
| xxHash 0.8.0 → 0.8.3 | `XXH3_64bits_reset_withSecret` with a secret that is too short | rejected | accepted |
| libtiff 4.5.0 → 4.7.2 | `TIFFCurrentTile` on a newly opened file | `0` | `4294967295`, no tile yet |
| libtiff 4.5.0 → 4.7.2 | `TIFFSetField` with an empty ICC profile or XMP packet | rejected | accepted with a warning |
| md4c 0.4.6 → 0.5.2 | parsing the one-character document `-` | a paragraph | an empty list |
| lz4 1.9.2 → 1.10.0 | `LZ4_decompress_safe_partial` on the single byte `4a` | error `-2` | `0`, not an error |
| cJSON 1.7.15 → 1.7.18 | printing the number `-0.0` | `-0` | `0` |
| zlib 1.2.11 → 1.3.1 | `crc32_combine(3, 2, -3)` | returns `3` | never returns |
| utf8proc 2.8.0 → 2.10.0 | `utf8proc_category_string(80787)` | `Cn` | `Lo` |

The xxHash one can't be seen by reading the function. Its check is still in the 0.8.3 source, but an assertion just
before it lets optimised gcc and clang builds delete the check. Upstream's current code rejects short secrets again.

A difference is not always a bug. md4c's change is a fix listed in its changelog. zlib's header says that length must not be negative, and utf8proc moved from
Unicode 15 to 16. The point is to learn about the change before your users do.

It also led us to a bug in zlib 1.2.11 and 1.3.1 that can expose private data. If a program opens a `.gz` file for writing, seeks forward
and closes it, the gap is filled with old heap contents where there should be zeros. behavediff had set the case aside
because the old library's answer changed from run to run, and a small C program then showed why. zlib had already fixed
it in 1.4. Use `--all` to see such cases.

## Does it cry wolf?

We built one version of each of ten libraries (the seven above, http-parser, jansson and libdeflate) with two
compilers, clang and gcc, and compared the builds. Early runs turned up a few false alarms, which led to fixes. The
latest runs, about 335 million cases with new random seeds, had none.

One earlier libtiff run did report a crash in only one of the two builds. That came from libtiff 4.5.0 itself: after a
malformed EXIF directory it reads more arguments than it was passed, so the result depends on the compiler.

That measures noise from compilers and memory. In a real upgrade it can still report a call that no sensible
program makes, such as the negative length above.

## Install

Linux only. You need Python 3.10 or later, `clang`, `nm` (binutils) and `bubblewrap`:

```sh
sudo apt install clang binutils bubblewrap
git clone https://github.com/Hexay/behavediff && cd behavediff
uv tool install .        # or: pipx install .
```

## Use

```sh
behavediff HEADER OLD.so NEW.so
```

| Option | Purpose |
| --- | --- |
| `--seconds N` | time per generated test (default 2); more time finds rarer differences |
| `--samples FILE...` | example inputs, such as small images or documents |
| `--ignore FILE` | expected differences, one regular expression per line |
| `--markdown FILE` | also write the report as Markdown |
| `--old-asan LIB` | old library built with `-fsanitize=address`; removes more false alarms |
| `--all` | show an example for every group, including those set aside |
| `-I DIR` | extra include folder |

Exit status is `0` for no differences worth a look, `1` for differences, and `2` if the comparison could not be
made. A run that managed to compare nothing is an error, not a pass.

Every finding comes with a replay line, and `replay.sh` in the output folder runs that one case again.

### In GitHub Actions

`action.yml` installs what is needed and adds the report to the job summary:

```yaml
- uses: Hexay/behavediff@main
  with:
    header: include/foo.h
    old: old/libfoo.so
    new: build/libfoo.so
```

### Rust ports

The new library can be anything with the same C interface, including a Rust rewrite of the old one.

## How it works

1. clang reads the header. Parameter types and names show what goes together: `src` with `srcSize`, a
   `foo_create` with its `foo_destroy`.
2. behavediff writes a C program that loads both libraries and makes the same calls on each, including random
   sequences of calls on one object. Callbacks record what they were sent, so that is compared too. Buffers end at a protected page, so an overrun is caught at once.
3. If the old library crashes on an input, the case is thrown away, because the call itself was probably wrong.
4. Functions that take a path, a `FILE *` or a file descriptor get a small file of their own for each library, and the two
   files are compared afterwards.
5. Each difference is shortened, then replayed with different memory contents and with the old library against
   itself. If the old library doesn't agree with itself, the difference is set aside.

Everything runs in a sandbox with no network and a read-only file system, because random arguments can reach
any file on the machine.

## Limits

- It can't show that two versions are the same. It only shows differences it happened to reach, and rare ones may
  appear in one run and not in the next.
- It skips functions it doesn't understand and lists them in the report. Typical ones take a `va_list`
  or return a raw pointer. In the upgrades above it tested all 42 xxHash
  functions, 40 of 41 in lz4, 75 of 78 in cJSON, 26 of 29 in utf8proc and 74 of 79 in zlib.
- It tested 144 of libtiff's 184 functions. Give it `--samples` for libraries that read complex files.
- It can call functions with variable arguments if they work like `printf`, or if a number says what follows, as in
  `TIFFSetField(tif, tag, ...)`. For the second kind it takes the numbers from the header and tries whole numbers, reals
  and pointers, since the header doesn't say what each one needs. Functions with their own format language, such as
  jansson's `json_pack`, are skipped.
- If the old library crashed on an input and the new one doesn't, you won't hear about it.
- It loads and runs the libraries you give it. The sandbox limits the damage but isn't a defence against hostile
  code.

## Related tools

[abidiff](https://sourceware.org/libabigail/manual/abidiff.html) and
[ABI Compliance Checker](https://github.com/lvc/abi-compliance-checker) compare binary interfaces: types, symbols
and layouts. Use one of them as well, since behavediff doesn't check those.

## Development

```sh
uv run pytest
```

The tests build a small library twice, with known differences planted in the second build. `tools/upgrade.sh`
compares two versions of a real library, `tools/rebuild.sh` and `tools/false_alarms_all.sh` measure false alarms, and
`tools/untested.py` lists the functions that get no test and why.

MIT licensed.
