"""The test runner of the merge robot (scripts/run_tests.py): the same tests as unittest, several files at once."""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CASE = "import os, unittest\n\n\nclass T(unittest.TestCase):\n    def test_it(self):\n        {}\n"


class RunTests(unittest.TestCase):
    def run_with(self, **files):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "tests").mkdir()
            for name, body in files.items():
                (Path(d) / "tests" / f"{name}.py").write_text(body)
            r = subprocess.run([sys.executable, str(ROOT / "scripts" / "run_tests.py")], cwd=d, capture_output=True,
                               text=True, timeout=60)
        # the lines auto-merge.sh reads to compare a branch with main
        return r.returncode, sorted(set(re.findall(r"^(?:FAIL|ERROR): (.*)$", r.stdout, re.M))), r.stdout

    def test_all_files_run_and_pass(self):
        code, failing, said = self.run_with(test_a=CASE.format("pass"), test_b=CASE.format("pass"), test_none="X = 1\n",
                                            helper="raise SystemExit(3)\n")
        self.assertEqual((code, failing), (0, []), said)
        self.assertIn("Ran 2 tests from 3 files", said)

    def test_a_failure_is_named_as_unittest_names_it_and_shown_last(self):
        code, failing, said = self.run_with(test_a=CASE.format("self.fail('no')"), test_b=CASE.format("pass"),
                                            test_c="import not_there\n")
        self.assertEqual(code, 1)
        self.assertEqual(failing, ["test_c (unittest.loader._FailedTest.test_c)", "test_it (test_a.T.test_it)"])
        self.assertLess(said.index("test_b.py: 1 tests"), said.index("AssertionError: no"))
        self.assertTrue(said.endswith("FAILED: test_a.py, test_c.py\n"), said)

    def test_a_file_that_stops_early_is_never_a_pass(self):
        for body in ("os._exit(0)", "os._exit(7)", "os.kill(os.getpid(), 9)"):
            code, failing, said = self.run_with(test_a=CASE.format(body), test_b=CASE.format("pass"))
            self.assertEqual((code, failing), (1, ["test_a.py (stopped before its tests finished)"]), said)

    def test_no_tests_at_all_is_not_a_pass(self):
        self.assertEqual(self.run_with(helper="")[0], 1)
        self.assertEqual(self.run_with(test_none="X = 1\n")[0], 1)


if __name__ == "__main__":
    unittest.main()
