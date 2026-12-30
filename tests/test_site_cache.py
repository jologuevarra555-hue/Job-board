import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from pipeline.board import get_today
from pipeline.site_data import publish
from scripts import build_site, site_cache
from tests.test_site_data import board, job


class SiteCache(unittest.TestCase):
    def test_only_current_complete_data_is_reused_with_fresh_pages(self):
        with tempfile.TemporaryDirectory() as temp:
            site, marker = Path(temp) / "_site", Path(temp) / "jobs.digest"
            site.mkdir()
            sample = board(job("one", description="Repair buses"))
            sample["today"] = get_today().isoformat()
            publish(sample, site, packed=True)
            marker.write_text("example " + site_cache.digest(site))
            self.assertFalse(site_cache.restore(site, marker, "different"))
            with patch.object(site_cache, "get_today", return_value=get_today() + timedelta(days=1)):
                self.assertFalse(site_cache.restore(site, marker, "example"))
            with patch.object(build_site, "FIREBASE_API_KEY", "AIza" + "a" * 35):
                self.assertTrue(site_cache.restore(site, marker, "example"))
            self.assertIn("data-project=", (site / "index.html").read_text(encoding="utf-8"))
            self.assertTrue((site / "ui/board.js").is_file())
            self.assertEqual((site / "showing.txt").read_text(), "yes\n")
            next((site / "text").glob("*.json")).unlink()
            self.assertFalse(site_cache.restore(site, marker, "example"))

    def test_a_board_that_was_built_before_publishes_the_same_parts(self):
        """build() used to write its own report ("fit") into the board it was given. The tests share one board, so when they all run in
        one process (Collect jobs) the next build published that report, and the paused board seemed to miss a part."""
        shared = board(job("one", description="Repair buses"))
        before = json.dumps(shared)
        with tempfile.TemporaryDirectory() as temp:
            def parts(name):
                return set(json.loads((Path(temp) / name / "board.json").read_text(encoding="utf-8")))
            build_site.build_hidden(Path(temp) / "paused")
            for turn in ("new", "built before"):
                with self.subTest(turn), patch.object(build_site, "build_board", return_value=shared):
                    self.assertIn("fit", build_site.build(Path(temp) / turn))      # the run's summary and the dashboard still get it
                    self.assertEqual(json.dumps(shared), before)
                    self.assertNotIn("fit", parts(turn))
                    self.assertEqual(parts(turn) - parts("paused"), set())         # the page finds every part it reads
            self.assertEqual(parts("new"), parts("built before"))

    def test_a_board_hidden_by_the_owner_never_stands_in_for_the_jobs(self):
        with tempfile.TemporaryDirectory() as temp:
            site, marker = Path(temp) / "_site", Path(temp) / "jobs.digest"
            build_site.build_hidden(site)
            marker.write_text("example " + site_cache.digest(site))
            self.assertFalse(site_cache.restore(site, marker, "example"))

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_interface_edits_reuse_data_but_new_jobs_invalidate_it(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            def git(*args):
                subprocess.run(["git", "-c", "user.email=test@example.org", "-c", "user.name=test", *args],
                               cwd=root, check=True)
            git("init", "-q")
            for folder in ("ui", "data"):
                (root / folder).mkdir()
                (root / folder / "file").write_text("one")
            git("add", ".")
            git("commit", "-qm", "initial")
            first = site_cache.key(root)
            (root / "ui/file").write_text("two")
            git("commit", "-qam", "interface")
            self.assertEqual(first, site_cache.key(root))
            with patch.dict("os.environ", EMPLOYER_CHOICES='{"rest":"hide","except":[]}'):
                self.assertNotEqual(first, site_cache.key(root))              # a hidden employer never comes back from saved files
            (root / "data/file").write_text("two")
            git("commit", "-qam", "job")
            self.assertNotEqual(first, site_cache.key(root))
