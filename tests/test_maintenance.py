"""Repository upkeep that should not quietly go stale."""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
# The official actions whose majors below these still run on the deprecated Node.js 20 (checked 2026-10-28: v7 of
# checkout, setup-python and upload-artifact declare `using: node24`).
MIN_MAJOR = {"actions/checkout": 7, "actions/setup-python": 7, "actions/upload-artifact": 7}


class WorkflowActions(unittest.TestCase):
    def test_no_workflow_uses_an_action_that_needs_node_20(self):
        for wf in sorted((REPO / ".github" / "workflows").glob("*.yml")):
            for name, major in re.findall(r"uses:\s*(actions/[\w-]+)@(?:[0-9a-f]{40} # )?v(\d+)", wf.read_text()):
                if name in MIN_MAJOR:
                    self.assertGreaterEqual(int(major), MIN_MAJOR[name], f"{wf.name}: {name}@v{major}")


class Readme(unittest.TestCase):
    def setUp(self):
        self.text = (REPO / "README.md").read_text()

    def test_restart_advice_never_stops_other_programs(self):
        self.assertNotIn("pkill -f", self.text)                    # broad: it would stop any matching process
        self.assertIn("Stopping this project's Job Finder", self.text)

    def test_the_restart_line_is_one_line_and_matches_the_script(self):
        line = next(l.strip() for l in self.text.splitlines() if "Stopping this project's Job Finder" in l)
        self.assertTrue(line.startswith("cd /workspaces/job-board && for p in"))
        self.assertTrue(line.endswith("bash scripts/start_web.sh"))
        self.assertIn('[ "$(readlink /proc/$p/cwd 2>/dev/null)" = "$PWD" ]', line)   # only this project's server

    def test_the_title_is_not_from_the_first_prototype(self):
        self.assertNotIn("one so far", self.text)
        self.assertNotIn("stage 1: retrieval for one source", self.text)



_CHECKS = (REPO / ".github" / "workflows" / "checks.yml").read_text()


# The workflow change that goes with this check is merged by the owner by hand (the auto-merge Action may not edit
# workflows). Until it is in main, this waits instead of failing; after that it holds it in place.
@unittest.skipUnless("board-check:" in _CHECKS, "waiting for the owner to merge the checks.yml update by hand")
class BoardCheck(unittest.TestCase):
    """Checks runs one quick browser check of the job board (e2e/board_check.py), on Linux, with a time limit."""

    def test_the_board_check_runs_on_linux_with_a_time_limit(self):
        self.assertIn("python e2e/board_check.py", _CHECKS)
        self.assertIn("runs-on: ubuntu-24.04", _CHECKS)
        self.assertRegex(_CHECKS, r"timeout-minutes: \d+")
        self.assertNotIn("macos", _CHECKS)

    def test_no_old_screen_checks_remain(self):
        for gone in ("browser_checks.py", "explore_checks.py", "universe_checks.py", "compatibility"):
            self.assertNotIn(gone, _CHECKS)


if __name__ == "__main__":
    unittest.main()
