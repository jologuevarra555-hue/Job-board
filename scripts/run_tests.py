"""Runs the Python tests, several test files at the same time. Used by scripts/auto-merge.sh before every merge.

    python3 scripts/run_tests.py          from the project folder; exit code 0 means every test passed

Each file runs on its own through `unittest discover -s tests -p FILE`, so together they are exactly the tests that
`python3 -m unittest discover -s tests` runs, under the same names. A file that stops before its tests finish (a crash,
or a test that ends the program) counts as an error. The output of files with a failing test comes last.
The files that need the whole job board share one (JF_TEST_SHARED, tests/real_board.py): a new, empty folder for each run.
"""
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# The slowest files start first, so none of them is left running alone at the end. This only sets the order: every
# other file runs too, and a name that no longer exists does no harm.
# test_site.py builds the shared board; the other two that need it come after the slow ones that don't, so nobody waits long.
SLOW_FIRST = ("test_site.py", "test_merge_rules.py", "test_review_check.py", "test_health.py", "test_security.py", "test_safefetch.py")
NO_TESTS = 5            # unittest's exit code for a file without tests (Python 3.12 and newer)


def test_files(folder="tests"):
    names = {p.name for p in Path(folder).rglob("test*.py")}          # the files unittest looks for
    return sorted(names, key=lambda n: (SLOW_FIRST.index(n) if n in SLOW_FIRST else len(SLOW_FIRST), n))


def run_file(name, shared=""):
    """(file name, passed, number of tests, seconds, output)"""
    start = time.monotonic()
    p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", name],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                       env={**os.environ, "JF_TEST_SHARED": shared})
    out = p.stdout.decode("utf-8", "replace")
    ran = re.findall(r"^Ran (\d+) tests? in ", out, re.M)
    passed = bool(ran) and p.returncode in (0, NO_TESTS)
    if not passed and not (ran and re.search(r"^(FAIL|ERROR): ", out, re.M)):
        out += f"\nERROR: {name} (stopped before its tests finished)\nexit code {p.returncode}\n"
    return name, passed, int(ran[-1]) if ran else 0, time.monotonic() - start, out


def main():
    files, start = test_files(), time.monotonic()
    at_once = min(4, os.cpu_count() or 1)
    total, failed = 0, []
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(at_once) as pool:
        shared = folder if importlib.util.find_spec("fcntl") else ""            # Windows: every file builds its own
        for job in as_completed([pool.submit(run_file, name, shared) for name in files]):
            name, passed, count, seconds, out = job.result()
            total += count
            print(f"{'ok    ' if passed else 'FAILED'} {name}: {count} tests in {seconds:.1f}s", flush=True)
            if not passed:
                failed.append((name, out))
    for name, out in sorted(failed):
        print(f"\n######## {name}\n{out.rstrip()}")
    print(f"\nRan {total} tests from {len(files)} files in {time.monotonic() - start:.0f}s, {at_once} files at a time")
    if not total:
        print("No tests were found.")
        return 1
    print("FAILED: " + ", ".join(name for name, _ in sorted(failed)) if failed else "OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
