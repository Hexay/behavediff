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


def test_bytes_after_the_reported_length_are_not_a_changed_result(report):
    assert "demo_leftover" in section(report.stdout, "Leaves different bytes after the part it says it wrote")
    assert "demo_leftover" not in section(report.stdout, "Different result")


def test_finds_a_bug_in_an_object_the_caller_allocates(report):
    assert "demo_parser_feed leaves field state" in section(report.stdout, "Different result")


def test_finds_changed_events_from_a_struct_of_callbacks(report):
    assert "demo_split sends different events" in section(report.stdout, "Different result")


@pytest.mark.parametrize("change", ["demo_make_pair returns", "demo_write_digest writes *digest", "demo_sum returns", "demo_upper returns"])
def test_finds_changes_in_structs_arrays_and_strings(report, change):
    assert change in section(report.stdout, "Different result")


def test_finds_a_different_file(report):
    different = section(report.stdout, "Different result")
    assert "demo_save_file leaves a different file" in different
    assert "closing leaves a different file" in different and "demo_log_close" in different


def test_reads_the_same_file_on_both_sides(report):
    assert "demo_first_byte_file" not in report.stdout.replace("Tested", "")


def test_finds_a_change_in_a_printf_like_function(report):
    assert "demo_snprintf writes out" in section(report.stdout, "Different result")


def test_finds_a_change_that_is_set_and_read_back_through_variable_arguments(report):
    different = section(report.stdout, "Different result")
    assert different.count("demo_counter_set option=103") == 2
    assert "demo_counter_get writes through its variable arguments" in different


def test_says_when_variable_arguments_are_not_understood(report):
    assert "Not tested (variable arguments): demo_pack" in report.stdout


def test_all_shows_examples_for_every_group(tmp_path):
    result = compare(tmp_path, build(tmp_path, "old"), build(tmp_path, "new", "-DNEW"), "--all")
    assert "demo_version returns: old=1.0 new=2.0" in section(result.stdout, "Version text")


def test_a_missing_object_is_called_unclear(report):
    title = "Differs, but the header does not say enough to make the call properly, so this may be the test's fault"
    assert "demo_counter_create_with" in section(report.stdout, title)
    assert "demo_counter_create_with" not in section(report.stdout, "New library crashes or hangs")


def test_a_crash_the_old_library_shares_is_called_unclear(report):
    assert "demo_needs_spare_byte" in report.stdout
    assert "demo_needs_spare_byte" not in section(report.stdout, "New library crashes or hangs")


def test_reports_removed_functions_and_version_text(report):
    assert "Missing from the new library: demo_removed" in report.stdout
    assert "demo_version" in section(report.stdout, "Version text")


def test_does_not_blame_unchanged_functions(report):
    for name in ("demo_same", "demo_overflow", "demo_two_sizes", "demo_pair_low", "demo_read_row", "demo_read_items"):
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


def test_an_item_size_and_count_fit_the_buffer(report):
    barely = re.search(r"Barely tested.*", report.stdout)[0]
    assert "demo_read_items" not in barely + report.stdout.split("Different result")[1]


def test_ignore_list(tmp_path):
    ignore = tmp_path / "ignore.txt"
    ignore.write_text("# expected\ndemo_changed_result\ndemo_crash\ndemo_counter\ndemo_parser\ndemo_split\ndemo_make_pair\ndemo_write_digest\ndemo_sum\ndemo_upper\ndemo_save_file\nclosing leaves a different file\ndemo_log\ndemo_snprintf\n")
    result = compare(tmp_path, build(tmp_path, "old"), build(tmp_path, "new", "-DNEW"), "--ignore", str(ignore))
    assert result.returncode == 0, result.stdout + result.stderr
