"""pipeline/emptied.py: jobs of an employer whose list stays empty are closed, but never after one empty answer."""
import json
import re
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pipeline import cli, emptied
from pipeline.run import RunResult

START = datetime(2026, 12, 30, 6, tzinfo=timezone.utc)
SURE = "The Workday job list answered with no jobs. Not treating that as 'all closed'. Saved postings were kept unchanged."
UNSURE = "The careers page loaded but no job links were found in it. Not treating that as 'all closed'. Kept 2 existing postings unchanged."


class ListsThatStayEmpty(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.save({"title": "A"}, {"title": "B", "structured": {"closing_date": "2027-01-29"}}, {"title": "C", "listed_now": False})

    def save(self, *jobs):
        path = self.root / "data/raw/x/postings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"retrieved_at": "2026-12-23T00:00:00+00:00", "postings": list(jobs)}))

    def open(self):
        return [p["title"] for p in json.loads((self.root / "data/raw/x/postings.json").read_text())["postings"] if p.get("listed_now", True)]

    def read(self, hours, message=SURE, status="no_postings_found"):
        return emptied.after_reading(self.root, "x", status, message, now=START + timedelta(hours=hours))

    def test_closed_after_three_empty_readings_over_a_day(self):
        self.assertEqual([self.read(h) for h in (0, 8, 16)], [0, 0, 0])               # three, but not yet a day
        self.assertEqual(self.open(), ["A", "B"])
        self.assertEqual((self.read(25), self.open()), (2, []))
        self.assertEqual(self.read(33), 0)                                            # nothing left to close

    def test_two_readings_are_not_enough_however_long_ago(self):
        self.assertEqual([self.read(h) for h in (0, 500)], [0, 0])
        self.assertEqual(self.read(501), 2)

    def test_one_job_on_the_list_starts_the_wait_again_a_failed_reading_does_not(self):
        for h, status in ((0, "no_postings_found"), (8, "ok"), (16, "no_postings_found"), (24, "fetch_failed"), (32, "no_postings_found")):
            self.assertEqual(self.read(h, status=status), 0)
        self.assertEqual(self.read(39), 0)                                            # 23 hours after the wait began again
        self.assertEqual(self.read(41), 2)

    def test_a_page_where_no_jobs_were_found_waits_a_week_and_keeps_jobs_with_a_date_to_come(self):
        self.assertEqual([self.read(h, UNSURE) for h in (0, 24, 48, 160)], [0] * 4)
        self.assertEqual((self.read(169, UNSURE), self.open()), (1, ["B"]))
        self.assertEqual(self.read(24 * 40, UNSURE), 1)                               # its closing date has passed

    def test_waiting_does_not_change_the_file_in_every_run(self):
        notes = self.root / emptied.NOTES
        for h in (0, 24, 48):
            self.read(h, UNSURE)
        before = notes.read_text()
        self.read(72, UNSURE)
        self.assertEqual(notes.read_text(), before)
        self.read(80, status="ok")
        self.assertEqual(json.loads(notes.read_text()), {})

    def test_an_employer_without_open_jobs_or_with_a_broken_file_is_left_alone(self):
        self.save({"title": "C", "listed_now": False})
        self.assertEqual(self.read(0), 0)
        (self.root / "data/raw/x/postings.json").write_text("{")
        self.assertEqual(self.read(0), 0)
        self.assertFalse((self.root / emptied.NOTES).exists())

    def test_a_job_that_comes_back_waits_anew(self):
        for h in (0, 8, 25):
            self.read(h)
        self.save({"title": "D"})
        self.assertEqual((self.read(30), self.open()), (0, ["D"]))

    def test_the_owner_sees_what_was_closed(self):
        self.assertEqual(emptied.to_review(self.root), [])
        for h in (0, 8, 25):
            self.read(h)
        day = START.date() + timedelta(days=3)
        self.assertIn("x: 2 on 2026-12-31", emptied.to_review(self.root, day)[0]["why"])
        self.assertEqual(emptied.to_review(self.root, day + timedelta(days=30)), [])

    def test_only_words_that_speak_of_the_sites_own_list_are_sure(self):
        for said in (SURE, "None of the 281 jobs listed is in CA. Kept.", "The page says there are no openings.", "The job feed is empty: nothing is open.",
                     "The site's list shows no jobs. Kept.", "Every job listed is one this source skips."):
            self.assertRegex(said, emptied.SURE)
        for said in (UNSURE, "No job pages were found. Not treating that", "The page loaded but no postings were found. Kept.",
                     "The careers page links to no jobs. Kept.", "The sitemap lists no job pages. Kept.", "", "none"):
            self.assertNotRegex(said, emptied.SURE)

    def test_in_a_collection(self):
        (self.root / "sources.json").write_text(json.dumps({"sources": [{"id": "x", "company": "X", "url": "https://x.ca/"}]}))
        (self.root / emptied.NOTES).write_text(json.dumps({"x": {"since": "2026-01-01T00:00:00+00:00", "readings": 2}}))
        saved = []
        go = lambda **k: cli.fetch_enabled(self.root, run=lambda s, out, delay: RunResult("no_postings_found", SURE),
                                           say=lambda *a, **k: None, on_read=saved.append, **k)[0][0]
        row = go()
        self.assertEqual((row[2], self.open(), saved), ("empty", [], ["x"]))
        self.assertIn("closed 2 saved jobs", row[3])
