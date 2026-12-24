"""Compiles a generated harness, runs it and replays its findings."""

import argparse
import os
import pathlib
import shutil
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor

from .triage import Finding

HERE = pathlib.Path(__file__).parent / "harness"
JUDGE_EXIT = 77
MAX_SAMPLE = 8188


class HarnessError(Exception):
    """The test program could not do its job, so silence from it proves nothing."""


class Runner:
    def __init__(self, args: argparse.Namespace, source: str):
        self.args = args
        self.stem = pathlib.Path(args.old).stem
        self.out = pathlib.Path(args.out).resolve()
        self.c_file = self.out / f"{self.stem}_test.c"
        self.c_file.write_text(source)
        self.inputs = self.out / self.stem
        for old in [*self.out.glob(f"{self.stem}.*.strings"), *self.out.glob(f"{self.stem}.*.recipes")]:
            old.unlink()
        self.c_copy = self.out / f"{self.stem}_copy.so"
        shutil.copy(args.old, self.c_copy)
        builds = [self._compile("fast", ["-O1", "-rdynamic", "-DEXPLORE", "-DLOAD_FLAGS=RTLD_DEEPBIND"])]
        if args.old_asan:
            builds.append(self._compile("asan", ["-O1", "-g", "-fsanitize=address", "-DLOAD_FLAGS=0"]))
        if any([b.wait() for b in builds]):
            raise HarnessError("the generated test did not compile; please report this header")

    def _compile(self, kind: str, flags: list[str]) -> subprocess.Popen:
        includes = [f"-I{HERE}", *[f"-I{d}" for d in self.args.include]]
        return subprocess.Popen(["clang", "-w", "-ferror-limit=3", *flags, *includes, "-o", self.out / f"{self.stem}_{kind}",
                                 self.c_file, "-ldl"])

    def command(self, kind: str, c_lib: str, port: str) -> list:
        """Runs in a sandbox, since random arguments may reach functions that touch files or the network."""
        folders = sorted({os.path.dirname(p) for lib in (c_lib, port) for p in (os.path.abspath(lib), os.path.realpath(lib))})
        # The empty /tmp would hide libraries that live there.
        visible = [arg for folder in folders for arg in ("--ro-bind", folder, folder)]
        sandbox = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--unshare-net", "--tmpfs", "/tmp", *visible,
                   "--bind", self.out, self.out, "--chdir", "/tmp", "--die-with-parent"]
        return [*sandbox, self.out / f"{self.stem}_{kind}", os.path.abspath(c_lib), os.path.abspath(port),
                str(self.args.seed), self.inputs]

    def write_pool(self, samples: list[bytes], chunks: list[bytes]) -> None:
        """Keeps an even spread of what was produced; samples, when given, fill half of the pool."""
        unique = sorted(set(chunks), key=len)
        given = (samples * (128 // len(samples) + 1))[:128] if samples else []
        room = 256 - len(given)
        picked = given + unique[:: max(1, -(-len(unique) // room))][:room]
        self.inputs.with_name(f"{self.stem}.strings").write_bytes(b"".join(struct.pack("<I", len(c)) + c for c in picked))

    def produced(self) -> list[bytes]:
        chunks = []
        for path in self.out.glob(f"{self.stem}.made.*"):
            data, at = path.read_bytes(), 0
            while at + 4 <= len(data):
                n = struct.unpack_from("<I", data, at)[0]
                chunks.append(data[at + 4 : at + 4 + n])
                at += 4 + n
        return chunks

    def explore(self, tests: list[str]) -> None:
        """Runs C against itself, so that no difference cuts a case short. Object tests get most of the time."""
        for is_object in (True, False):
            chosen = [t for t in tests if t.startswith("seq_") == is_object]
            rows = self.run(chosen, self.args.explore / (1 if is_object else 20), "explore", self.args.coverage, str(self.c_copy))
            for row in (r for r in rows if r[0] == "X"):
                print(f"  exploring {row[1]} stopped early, status {row[2]}; what it found so far is used")
            for _, name, cases, kept, reached in (r for r in rows if is_object and r[0] == "E"):
                print(f"  explored {name}: {int(cases):,} cases, {kept} kept, {reached} places in the code reached")

    def run(self, tests: list[str], seconds: float, mode: str = "run", c_lib: str | None = None,
            port: str | None = None) -> list[list[str]]:
        jobs = [tests[i :: self.args.jobs] for i in range(self.args.jobs)]
        command = self.command("fast", c_lib or self.args.old, port or self.args.new)
        procs = [
            subprocess.Popen([*command, mode, str(seconds), self.out / f"{self.stem}.made.{i}", *job],
                             cwd=self.out, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
            for i, job in enumerate(jobs) if job
        ]
        results = [p.communicate() for p in procs]
        for p, (_, errors) in zip(procs, results):
            if p.returncode:
                raise HarnessError(f"the test program failed with status {p.returncode}: {errors.strip()[-1000:]}")
        return [line.split("\t", 9) for output, _ in results for line in output.splitlines()]

    def _replay(self, kind: str, c_lib: str, port: str, f: Finding, env: dict) -> subprocess.CompletedProcess | None:
        try:
            return subprocess.run([*self.command(kind, c_lib, port), "replay", f.test, f.case, f.mask], cwd=self.out,
                                  env={**os.environ, **env}, capture_output=True, text=True, errors="replace", timeout=30)
        except subprocess.TimeoutExpired:
            return None

    def is_stable(self, f: Finding) -> bool:
        """True when a fresh process shows the same difference, C agrees with itself, and C does not misuse memory."""
        port, c_lib = self.args.new, self.args.old
        seen = [self._replay("fast", c_lib, port, f, {"MALLOC_PERTURB_": fill}) for fill in ("0", "85", "170")]
        if any(r is None or r.stdout != seen[0].stdout or not r.stdout.startswith("1") for r in seen):
            return False
        if f"<<< {f.sig}:" not in seen[0].stdout:
            return False
        itself = self._replay("fast", c_lib, str(self.c_copy), f, {"MALLOC_PERTURB_": "85"})
        if itself is None or itself.stdout.startswith("1"):
            return False
        if not self.args.old_asan:
            return True
        options = f"exitcode={JUDGE_EXIT}:detect_leaks=0:allow_user_segv_handler=1:allocator_may_return_null=1:handle_abort=0"
        judged = self._replay("asan", self.args.old_asan, port, f, {"ASAN_OPTIONS": options})
        return judged is not None and judged.returncode != JUDGE_EXIT

    def all_stable(self, findings: list[Finding]) -> list[bool]:
        with ThreadPoolExecutor(self.args.jobs) as pool:
            return list(pool.map(self.is_stable, findings))
