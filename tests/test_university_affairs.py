"""University Affairs, the Universities Canada job board (fixtures cut from the real pages, 2026-12-22)."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from pipeline import normalize, trust, validate
from pipeline.sources import university_affairs as ua

FIX = Path(__file__).parent / "fixtures"
LIST = (FIX / "university_affairs_list.html").read_bytes()
JOB = (FIX / "university_affairs_job.html").read_bytes()
URL = "https://universityaffairs.ca/search-jobs/"


def source(**k):
    return {"id": "ualberta", "company": "University of Alberta", "adapter": "university_affairs", "url": URL,
            "institution": r"University of Alberta(?: - .*)?", "official_domain": "ualberta.ca",
            "also_official": ["universityaffairs.ca"], "default_location": "Edmonton, AB",
            "campuses": {"Augustana": "Camrose, AB"}, "crawl_delay": 10, **k}


def run(src, listing=LIST):
    asked, waits = [], []

    def fetch(url, **kw):
        asked.append(url)
        return SimpleNamespace(body=listing if url == URL else JOB, final_url=url, sha256="x")
    with tempfile.TemporaryDirectory() as tmp:
        res = ua.fetch_source(src, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=waits.append)
        f = Path(tmp) / "raw" / src["id"] / "postings.json"
        return res, json.loads(f.read_text()) if f.exists() else None, asked, waits


class Parse(unittest.TestCase):
    def test_list_names_every_institution(self):
        rows = ua.parse_listing(LIST.decode(), URL)
        self.assertEqual(len(rows), 6)
        self.assertIn("University of Alberta - Augustana Campus", [r["institution"] for r in rows])
        self.assertTrue(all(r["job_id"].isdigit() and r["title"] and r["posted_date"] for r in rows))

    def test_job_page(self):
        job = ua.parse_job_page(JOB.decode(), URL + "?job_id=73032")
        self.assertEqual(job["closing_date"], "2027-02-16")
        self.assertIn("Soil Science", job["text"])

    def test_changed_layout_is_an_error_not_an_empty_board(self):
        with self.assertRaises(ua.ParseError):
            ua.parse_listing("<html><body>Welcome</body></html>", URL)
        with self.assertRaises(ua.ParseError):
            ua.parse_job_page("<html><body>Welcome</body></html>", URL)


class Fetch(unittest.TestCase):
    def test_only_the_universitys_own_jobs_and_its_campuses(self):
        res, saved, asked, waits = run(source())
        self.assertEqual(res.status, "ok")
        self.assertEqual(len(saved["postings"]), 2)
        self.assertEqual(len(asked), 3)                      # the list and two job pages
        self.assertEqual(waits, [10.0, 10.0])                # the pace its robots.txt asks for
        places = {p["structured"].get("location") for p in saved["postings"]}
        self.assertEqual(places, {None, "Camrose, AB"})      # Augustana is in Camrose, the rest use default_location

    def test_a_similar_name_is_not_taken(self):
        _, saved, _, _ = run(source(id="concordia", company="Concordia University", institution="Concordia University"))
        self.assertEqual(len(saved["postings"]), 1)          # not Concordia University of Edmonton

    def test_none_right_now_is_saved_as_none(self):
        res, saved, _, _ = run(source(id="x", company="X University", institution="X University"))
        self.assertEqual((res.status, saved["postings"]), ("ok", []))

    def test_unreadable_list_changes_nothing(self):
        res, saved, _, _ = run(source(), listing=b"<html></html>")
        self.assertEqual((res.status, saved), ("parse_failed", None))

    def test_jobs_are_valid_and_shown(self):
        src = source()
        _, saved, _, _ = run(src)
        self.assertEqual(trust.check_source(src), [])
        for p in saved["postings"]:
            job = normalize.build_job(p, src, saved)
            self.assertEqual(validate.validate_job(job), [])
            self.assertNotEqual(trust.check_job(job, src)[0], "hide")
            self.assertEqual(job["closing_date"], "2027-02-16")


if __name__ == "__main__":
    unittest.main()
