"""MacEwan University's postings file (pipeline/sources/macewan.py), laid out like the real one of 2026-12-30."""
import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from pipeline.sources import macewan

PAGE = "https://www.macewan.ca/about-macewan/careers/opportunities/"
SOURCE = {"id": "x", "company": "X", "adapter": "macewan", "url": PAGE, "data_url": "https://www.macewan.ca/data/p.json", "default_location": "Edmonton, AB"}
NOW = datetime(2026, 12, 30, tzinfo=timezone.utc)
JOB = {"content": {"competition": "26.12.332", "title": "Clerk", "subtitle": "Wellness", "postingType": "3"},
       "details": {"category": "Full-Time", "closing": "January 10, 2027.", "salary": "$24.25 per hour",
                   "descriptionHtml": "<p>" + "Helps students. " * 20 + "</p>", "howToApplyHtml": "<p>Send a resume.</p>"},
       "metadata": {"active": True, "datePosted": 1794924000000, "expiryDate": 4102444800000}}


def job(part=None, **changed):
    new = copy.deepcopy(JOB)
    if part:
        new[part].update(changed)
    return new


def body(*jobs):
    return json.dumps({"results": [{"posting": j} for j in jobs]}).encode()


class MacEwan(unittest.TestCase):
    def test_a_job(self):
        got, = macewan.parse_postings(body(job()), PAGE, NOW)
        self.assertEqual((got["url"], got["closing_date"], got["posted_date"]), (PAGE + "postings/?competition=26.12.332", "2027-01-10", "2026-11-17"))
        self.assertTrue(got["text"].endswith("Send a resume."))

    def test_ended_internal_and_inactive_jobs_are_left_out(self):
        jobs = [job("metadata", expiryDate=1790402340000), job("content", postingType="1"), job("metadata", active=False),
                job("metadata", expiryDate=None)]
        self.assertEqual(len(macewan.parse_postings(body(*jobs), PAGE, NOW)), 1)

    def test_words_in_place_of_a_day_give_no_closing_date(self):
        words = "A review of applications will begin January 4, 2027 and continue until a suitable candidate is found."
        got, = macewan.parse_postings(body(job("details", closing=words)), PAGE, NOW)
        self.assertEqual((got["closing_date"], got["closing_text"]), (None, words[:-1]))

    def test_a_changed_file_closes_nothing(self):
        for bad in (b"<html>", b'{"jobs": []}', body({"content": {}, "details": {}, "metadata": {}})):
            with self.assertRaises(macewan.ParseError):
                macewan.parse_postings(bad, PAGE, NOW)

    def test_a_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            for data, status in ((body(job()), "ok"), (body(), "no_postings_found"), (b"<html>", "parse_failed")):
                got = SimpleNamespace(body=data, sha256="x", final_url=SOURCE["data_url"], fetched_at="2026-12-30T07:00:00+00:00")
                r = macewan.fetch_source(SOURCE, tmp, fetch_fn=lambda u, **k: got, robots_fn=lambda u: True, sleep=lambda s: None)
                self.assertEqual(r.status, status)


if __name__ == "__main__":
    unittest.main()
