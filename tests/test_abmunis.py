"""Alberta Municipalities' job board (fixtures cut from the real pages, 2026-12-22)."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from pipeline import normalize, trust, validate
from pipeline.sources import abmunis as am

FIX = Path(__file__).parent / "fixtures"
LIST = (FIX / "abmunis_list.html").read_text(encoding="utf-8")      # page 2 of 5: ten of the board's 44 jobs
JOB = (FIX / "abmunis_job.html").read_text(encoding="utf-8")
URL = "https://www.abmunis.ca/jobs"


def source(**k):
    return {"id": "okotoks", "company": "Town of Okotoks", "adapter": "abmunis", "url": URL,
            "organization": "(?:Town of )?Okotoks", "official_domain": "okotoks.ca", "also_official": ["abmunis.ca"],
            "default_location": "Okotoks, AB", **k}


def run(src, pages):
    asked = []

    def fetch(url, **kw):
        asked.append(url)
        page = pages.get(url, JOB)
        return SimpleNamespace(body=page.encode(), final_url=url, sha256="x")
    with tempfile.TemporaryDirectory() as tmp:
        res = am.fetch_source(src, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
        f = Path(tmp) / "raw" / src["id"] / "postings.json"
        return res, json.loads(f.read_text()) if f.exists() else None, asked


def ten(start, total=20):
    """A list page with ten other jobs."""
    page = LIST.replace("44 jobs available", f"{total} jobs available")
    return page.replace('href="/jobs/', f'href="/jobs/p{start}-') if start else page


class Parse(unittest.TestCase):
    def test_list(self):
        rows, total = am.parse_listing(LIST, URL)
        self.assertEqual((len(rows), total), (10, 44))
        self.assertIn({"url": URL + "/engineering-technologist-iii-0", "title": "Engineering Technologist III",
                       "organization": "Town of Okotoks", "category": "Technologists / Technicians",
                       "posted_date": "2026-12-16", "closing_date": "2027-01-10", "closing_text": "Jan 10"}, rows)

    def test_job_page(self):
        job = am.parse_job_page(JOB, URL + "/x")
        self.assertEqual((job["closing_date"], job["closing_text"]), ("2027-01-10", "Jan 10, 2027"))
        self.assertIn("Corporate Asset Management Framework", job["text"])
        self.assertIn("How to apply\nApplication Deadline", job["text"])
        self.assertIn("morinville.ca/careers", job["text"])

    def test_changed_layout_is_an_error_not_an_empty_board(self):
        for f in (am.parse_listing, am.parse_job_page):
            with self.assertRaises(am.ParseError):
                f("<html><body>Welcome</body></html>", URL)


class Fetch(unittest.TestCase):
    def test_reads_every_page_and_keeps_only_this_employer(self):
        res, saved, asked = run(source(), {URL: ten(0), URL + "?page=1": ten(1)})
        self.assertEqual(res.status, "ok")
        self.assertEqual(asked[:2], [URL, URL + "?page=1"])
        self.assertEqual(len(asked), 4)                              # two list pages, two job pages of Okotoks
        self.assertEqual({p["title"] for p in saved["postings"]}, {"Engineering Technologist III"})

    def test_none_right_now_is_saved_as_none(self):
        src = source(id="stalbert", company="City of St. Albert", organization=r"(?:City of )?St\.? Albert")
        res, saved, _ = run(src, {URL: ten(0, total=10)})
        self.assertEqual((res.status, saved["postings"]), ("ok", []))

    def test_a_missing_page_marks_nothing_as_gone(self):
        res, saved, _ = run(source(), {URL: ten(0), URL + "?page=1": ten(0)})      # the site repeats page 1
        self.assertIn("Part of the job list could not be read", res.message)
        self.assertEqual(len(saved["postings"]), 1)

    def test_unreadable_list_changes_nothing(self):
        res, saved, _ = run(source(), {URL: "<html></html>"})
        self.assertEqual((res.status, saved), ("parse_failed", None))

    def test_jobs_are_valid_and_shown(self):
        src = source()
        self.assertEqual(trust.check_source(src), [])
        _, saved, _ = run(src, {URL: ten(0, total=10)})
        job = normalize.build_job(saved["postings"][0], src, saved)
        self.assertEqual(validate.validate_job(job), [])
        self.assertNotEqual(trust.check_job(job, src)[0], "hide")
        self.assertEqual(job["closing_date"], "2027-01-10")


if __name__ == "__main__":
    unittest.main()
