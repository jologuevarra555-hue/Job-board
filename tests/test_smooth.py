"""The part of the page that keeps it smooth on each visitor's device (ui/smooth.js), tried out on made-up devices in
tests/smooth.test.mjs. Needs Node, so it is skipped where there is none; e2e/board_check.py also tries it in a real browser."""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Smooth(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is not installed here")
    def test_it_learns_what_each_device_needs(self):
        run = subprocess.run(["node", "--test", "tests/smooth.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout[-4000:] + run.stderr[-2000:])

    def test_every_effect_it_can_switch_off_is_looked_for_by_the_files_that_draw_it(self):
        ui = {name: (ROOT / "ui" / name).read_text(encoding="utf-8") for name in ("glass.css", "sky.js", "critters.js", "smooth.js")}
        self.assertIn('const SAVERS = ["glass", "sky", "helpers", "extras"];', ui["smooth.js"])
        for effect, files in (("glass", ["glass.css"]), ("sky", ["glass.css", "sky.js"]), ("helpers", ["critters.js"]), ("extras", ["glass.css"])):
            for name in files:
                self.assertIn("save-" + effect, ui[name], name)


if __name__ == "__main__":
    unittest.main()
