"""Runs the whole tool on a small library whose differences are known."""

import pathlib
import re
import shutil
import subprocess
import sys

import pytest

DATA = pathlib.Path(__file__).parent / "data"
pytestmark = pytest.mark.skipif(not (shutil.which("bwrap") and shutil.which("clang")), reason="needs clang and bubblewrap")


def build(folder: pathlib.Path, name: str, *flags: str) -> str:
    out = folder / f"{name}.so"
    subprocess.run(["clang", "-O1", "-fPIC", "-shared", *flags, "-o", out, DATA / "demo.c"], check=True)
    return str(out)


def compare(folder: pathlib.Path, old: str, new: str, *options: str) -> subprocess.CompletedProcess:
    command = [sys.executable, "-m", "behavediff.cli", str(DATA / "demo.h"), old, new, "--seconds", "0.5", "--jobs", "2"]
    return subprocess.run([*command, "--out", str(folder / "out"), *options], capture_output=True, text=True)


def section(report: str, title: str) -> str:
    """The text between a heading and the next one."""
    found = re.search(rf"^{re.escape(title)} \(.*?(?=^\S|\Z)", report, re.M | re.S)
    return found[0] if found else ""


@pytest.fixture(scope="module")
def report(tmp_path_factory: pytest.TempPathFactory) -> subprocess.CompletedProcess:
    folder = tmp_path_factory.mktemp("demo")
    return compare(folder, build(folder, "old"), build(folder, "new", "-DNEW"), "--markdown", str(folder / "report.md"))


def test_differences_set_the_exit_code(report):
    assert report.returncode == 1, report.stdout + report.stderr


def test_finds_a_single_changed_value(report):
    assert "demo_changed_result value=7" in section(report.stdout, "Different result")


def test_finds_a_crash(report):
    assert "demo_crash" in section(report.stdout, "New library crashes or hangs")


def test_finds_a_bug_that_needs_several_calls(report):
    different = section(report.stdout, "Different result")
    assert different.count("demo_counter_add amount=") >= 3
    assert "demo_counter_total returns" in different


def test_finds_a_bug_that_needs_a_second_object(report):
    assert "-> other\n    demo_counter_compare\n" in section(report.stdout, "Different result")


def test_reports_removed_functions_and_version_text(report):
    assert "Missing from the new library: demo_removed" in report.stdout
    assert "demo_version" in section(report.stdout, "Version text")


def test_does_not_blame_unchanged_functions(report):
    for name in ("demo_same", "demo_overflow", "demo_two_sizes"):
        assert f"{name} " not in report.stdout.split("Different result")[1]


def test_replay_script_repeats_a_finding(report):
    script = re.search(r"To replay a case: (\S+)", report.stdout)[1]
    case = re.search(r"replay: (x_demo_changed_result) (\d+) (\d+)", report.stdout).groups()
    assert "old=7 new=8" in subprocess.run([script, *case], capture_output=True, text=True).stdout


def test_identical_builds_pass(tmp_path):
    old = build(tmp_path, "old")
    result = compare(tmp_path, old, build(tmp_path, "again"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "No differences worth a look." in result.stdout
    assert int(re.search(r"with ([\d,]+) cases", result.stdout)[1].replace(",", "")) > 10_000


def test_a_library_that_cannot_load_is_an_error(tmp_path):
    (tmp_path / "missing.c").write_text("int not_there(void); int demo_same(int a, int b) { return not_there() + a + b; }")
    broken = tmp_path / "broken.so"
    subprocess.run(["clang", "-fPIC", "-shared", "-Wl,-z,now", "-o", broken, tmp_path / "missing.c"], check=True)
    result = compare(tmp_path, build(tmp_path, "old"), str(broken))
    assert result.returncode == 2
    assert "not_there" in result.stderr


def test_ignore_list(tmp_path):
    ignore = tmp_path / "ignore.txt"
    ignore.write_text("# expected\ndemo_changed_result\ndemo_crash\ndemo_counter\n")
    result = compare(tmp_path, build(tmp_path, "old"), build(tmp_path, "new", "-DNEW"), "--ignore", str(ignore))
    assert result.returncode == 0, result.stdout + result.stderr
