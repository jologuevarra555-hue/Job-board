"""Collection health (pipeline/health.py): the owner's private dashboard tab, published as health.json.
Small offline fixtures, adapted from the checks in the PC-only Collection health page (admin_dashboard)."""
import json
import shutil
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from pipeline import health
from tests.real_board import real_board

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 16, 18, tzinfo=timezone.utc)
AT = "2026-12-16T17:00:00Z"
NEXT = "2026-12-16T20:00:00Z"


class Health(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copy(ROOT / "filters.toml", self.root / "filters.toml")
        self.source = dict(id="a", company="Example", url="https://example.org", official_domain="example.org",
                           enabled=True)
        self.save("sources.json", sources=[self.source])
        self.post = dict(canonical_url="https://example.org/one", document_text="Details")
        self.job = dict(source_id="a", job_key="https://example.org/one", title="Clerk", company="Example",
                        posting_url="https://example.org/one", first_seen=AT, closing_date="2026-12-20",
                        location="Edmonton, AB", description="Details")

    def save(self, name, **data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def raw(self, posts=None, at=AT, **kw):
        return self.save("data/raw/a/postings.json", retrieved_at=at,
                         postings=[self.post] if posts is None else posts, **kw)

    def result(self):
        with patch("pipeline.board.get_today", return_value=date(2026, 12, 16)):
            return health.report(self.root, NOW)

    def row(self):
        return self.result()["employers"][0]

    def test_missing_and_malformed_files_are_unknown_not_errors(self):
        self.assertIsNone(self.row()["saved"])
        self.assertEqual(self.row()["status"], "Unknown")
        self.assertNotIn("open", self.result()["metrics"])
        self.raw().write_text("{")
        self.assertEqual(self.row()["status"], "Unknown")
        self.raw([None])
        self.assertIsNone(self.row()["missing"])
        self.save("sources.json", sources=[dict(self.source, id="../bad")])
        self.assertEqual(self.result()["employers"], [])
        self.assertNotIn("enabled", self.result()["metrics"])

    def test_healthy_partial_and_stale(self):
        self.raw()
        self.assertEqual(self.row()["status"], "Healthy")
        self.raw(at="2026-12-13T16:30:00Z")
        self.assertEqual(self.row()["status"], "Stale")
        self.raw(listing_complete=False)
        self.assertEqual(self.row()["status"], "Partial")
        self.raw([])
        self.assertEqual(self.row()["issue"], "Empty job list")
        self.raw([dict(self.post, document_text=" ")])
        self.assertEqual((self.row()["status"], self.row()["missing"]), ("Partial", 1))

    def test_rate_limit_then_cooldown(self):
        self.raw([dict(self.post, retrieval_error="HTTP 429", document_text=" ")])
        self.assertEqual(self.row()["status"], "Rate-limited")
        self.save("data/raw/a/cooldown.json", not_before=NEXT)
        self.assertEqual(self.row()["status"], "Waiting")
        self.assertEqual(self.row()["next"], NEXT)
        self.assertEqual(self.result()["recommendations"][0]["title"], "Let the rate limits cool down")

    def test_paused_source_needs_no_attention(self):
        self.save("sources.json", sources=[dict(self.source, enabled=False)])
        self.raw()
        self.assertEqual(self.row()["status"], "Paused")
        self.assertEqual(self.result()["metrics"]["attention"], 0)

    def test_duplicates_by_link_or_job_number(self):
        self.save("sources.json", sources=[self.source, dict(self.source, id="b")])
        p = dict(self.post, source_job_id="123")
        self.raw([p, p, dict(p, canonical_url="https://example.org/two")])
        data = self.result()
        self.assertEqual(data["metrics"]["duplicates"], 3)
        self.assertEqual(len(data["employers"]), 1)            # two feeds, one employer name
        self.assertEqual(len(data["employers"][0]["feeds"]), 2)
        self.assertIsNone(data["employers"][0]["saved"])         # feed b has no file: total unknown
        self.assertTrue(any("duplicates" in r["title"] for r in data["recommendations"]))

    def test_board_numbers(self):
        self.raw()
        self.save("data/normalized/jobs.json", generated_at=AT, jobs=[
            self.job, dict(self.job, job_key="old", closing_date="2026-12-15"),
            dict(self.job, job_key="off", listed_now=False)])
        m = self.result()["metrics"]
        self.assertEqual((m["open"], m["day"], m["week"], m["past"], m["normalized"]), (1, 1, 1, 1, 3))
        self.assertEqual((m["rawOnly"], m["normOnly"], m["generated"]), (0, 2, AT))
        self.save("data/normalized/jobs.json", generated_at=AT, jobs=[])
        row = self.row()
        self.assertEqual((row["status"], row["feeds"][0]["gap"]), ("Partial", 1))   # saved, not on the board yet

    def test_browser_sync(self):
        self.assertIsNone(self.result()["browser"])
        self.save("pipeline/browser_jobs.json", schema="wd3-browser-v1",
                  records=[dict(observed="2026-12-16T10:00:00Z"), dict(observed="2026-12-14T10:00:00Z"), "junk"])
        self.assertEqual(self.result()["browser"], dict(records=3, latest="2026-12-16T10:00:00Z", fresh=1))

    def test_same_files_give_the_same_report(self):
        self.raw()
        first = json.dumps(self.result(), sort_keys=True)
        self.assertEqual(first, json.dumps(self.result(), sort_keys=True))
        self.assertNotIn("Details", first)                       # no job text leaves the repository files

    def test_build_still_publishes_if_health_breaks(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build_site.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out = self.root / "site"
        board = real_board()
        some = {**board, "jobs": board["jobs"][::100], "count": len(board["jobs"][::100])}      # tests/test_site.py publishes them all
        with patch.object(mod, "build_board", return_value=some), patch.object(mod.health, "report", side_effect=RuntimeError("boom")):
            mod.build(out)
        self.assertTrue((out / "board.json").is_file())
        self.assertFalse((out / "health.json").exists())


if __name__ == "__main__":
    unittest.main()
