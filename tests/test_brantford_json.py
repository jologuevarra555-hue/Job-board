"""pipeline/sources/brantford_json.py, on two jobs from the City of Brantford's real data files (2026-12-21)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched
from pipeline.sources import brantford_json as bj
from pipeline.sources.listed_jobs import ParseError

FIX = Path(__file__).parent / "fixtures"
LISTS, POSTINGS = (FIX / "brantford_lists.json").read_bytes(), (FIX / "brantford_postings.json").read_bytes()
SRC = {"id": "brantford", "company": "City of Brantford",
       "url": "https://www.brantford.ca/your-government/careers/current-opportunities/"}


def run(tmp, lists=LISTS, postings=POSTINGS):
    def fetch(url, **kw):
        return Fetched(url=url, final_url=url, status=200, content_type="application/json", sha256="x",
                       body=lists if url == bj.LISTS else postings, fetched_at="2026-12-21T22:00:00+00:00")
    result = bj.fetch_source(SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
    saved = Path(tmp) / "raw" / "brantford" / "postings.json"
    return result, json.loads(saved.read_text())["postings"] if saved.exists() else []


class Brantford(unittest.TestCase):
    def test_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, jobs = run(tmp)
        self.assertEqual((result.status, len(jobs)), ("ok", 2))
        job = next(j for j in jobs if j["source_job_id"] == "2743")
        self.assertEqual(job["posting_url"], SRC["url"] + "job-profile?jobID=2743&jobType=full-time")
        st = job["structured"]
        self.assertEqual((job["title"], st["employment_status"], st["salary_text"], st["posted_date"], st["closing_date"]),
                         ("Director of Development Engineering", "Permanent Full Time", "$80.92 to $101.15 an hour",
                          "2026-12-10", "2026-12-31"))
        self.assertIn("Reporting to the General Manager of Community Development", job["document_text"])
        self.assertIn("Graduation from a four (4) year University Degree", job["document_text"])

    def test_pay(self):
        self.assertEqual(bj.pay("67760.00", "123200.00"), "$67,760.00 to $123,200.00 a year")
        self.assertEqual(bj.pay("21.83", "21.83"), "$21.83 an hour")
        self.assertIsNone(bj.pay(None, ""))
        self.assertIsNone(bj.pay("negotiable", None))

    def test_a_listed_job_without_its_text_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, jobs = run(tmp, postings=b"[]")
        self.assertEqual((result.status, len(jobs)), ("ok", 2))
        self.assertEqual(jobs[0]["retrieval_error"], "posting text not read yet")

    def test_changed_or_empty_files_close_nothing(self):
        with self.assertRaises(ParseError):
            bj.parse_lists(b"<html>")
        with self.assertRaises(ParseError):
            bj.parse_postings(b'{"error": 1}')
        with tempfile.TemporaryDirectory() as tmp:
            run(tmp)
            result, jobs = run(tmp, lists=b'{"Values": {"full-time": []}}')
        self.assertEqual((result.status, [j["listed_now"] for j in jobs]), ("no_postings_found", [True, True]))


if __name__ == "__main__":
    unittest.main()
