import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline.budget import deadline
from pipeline.sources import listed_jobs as jobs
from scripts import site_changed as site
from scripts.save_data import strip


class Efficiency(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = dict(id="demo", company="Demo", url="https://example.org/")
        self.rows = [dict(title=str(n), url=f"https://example.org/{n}") for n in range(40)]

    def saved(self):
        return json.loads((self.root / "raw/demo/postings.json").read_bytes())

    def test_refresh_survives_save_and_date_change_bypasses_it(self):
        calls = []

        def read(row):
            calls.append(row["url"])
            return {"text": "unchanged"}

        def collect(day):
            with patch.object(jobs, "utcnow", return_value=f"2026-12-{day}T12:00:00+00:00"):
                jobs.save(self.source, self.root, self.rows[:1], read=read)
            return self.saved()

        first = collect(12)
        second = collect(14)
        self.assertNotEqual(strip(first), strip(second))
        self.assertEqual(strip(second), strip(collect(14)))
        self.assertEqual(len(calls), 2)
        self.rows[0]["closing_text"] = "December 31"
        collect(14)
        self.assertEqual(len(calls), 3)

    def test_empty_detail_retries_without_erasing_previous_text(self):
        self.source["refresh_hours"] = 0
        for text in ("previous", "   "):
            jobs.save(self.source, self.root, self.rows[:1], read=lambda r: {"text": text})
        post = self.saved()["postings"][0]
        self.assertEqual(post["document_text"], "previous")
        self.assertTrue(post["retrieval_error"])

    def test_interruption_keeps_unseen_jobs_and_resumes(self):
        jobs.save(self.source, self.root, [dict(title="old", url="old", text="prior")])

        def read(row):
            if row == self.rows[26]:
                raise KeyboardInterrupt
            return {"text": "valid"}

        with self.assertRaises(KeyboardInterrupt):
            jobs.save(self.source, self.root, self.rows, read=read)
        partial = self.saved()
        self.assertEqual(len(partial["postings"]), 26)
        self.assertTrue(all(p["listed_now"] for p in partial["postings"]))
        self.assertEqual(partial["listing_count"], 1)
        calls = []
        jobs.save(self.source, self.root, self.rows, read=lambda r: calls.append(r) or {"text": "ok"})
        self.assertEqual(calls, self.rows[25:])

    def test_deadline_preserves_small_batch(self):
        calls = []
        token = deadline.set((lambda: len(calls), 2))
        self.addCleanup(deadline.reset, token)
        result = jobs.save(self.source, self.root, self.rows, read=lambda r: calls.append(r) or {"text": "ok"})
        self.assertEqual(result.status, "fetch_failed")
        self.assertEqual(len(self.saved()["postings"]), 2)

    def test_site(self):
        board = self.root / "board.json"
        board.write_text('{"made":"1","today":"12","jobs":[]}')
        marker = site.fingerprint(self.root).encode()
        url = "https://example.org"
        fetch = lambda *a, **k: io.BytesIO(marker)
        board.write_text('{"made":"2","today":"12","jobs":[]}')
        self.assertFalse(site.changed(self.root, url, fetch=fetch))
        self.assertTrue(site.changed(self.root, url, force=True, fetch=fetch))
        with patch("io.BytesIO", side_effect=TimeoutError):
            self.assertTrue(site.changed(self.root, url, fetch=fetch))
        asset = self.root / "reports.js"
        asset.write_text("changed")
        self.assertTrue(site.changed(self.root, url, fetch=fetch))
        asset.unlink()
        board.write_text('{"today":"13","jobs":[]}')
        self.assertTrue(site.changed(self.root, url, fetch=fetch))
        board.write_text('{"today":"12","jobs":[1]}')
        self.assertTrue(site.changed(self.root, url, fetch=fetch))
