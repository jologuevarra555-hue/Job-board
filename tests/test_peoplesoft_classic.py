"""pipeline/sources/peoplesoft_classic.py: McMaster University's older PeopleSoft list (in a portal frame, 25 a page,
"next" button) and job pages, read in one browser visit. A fake visit stands in for the browser here."""
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from pipeline import locations
from pipeline.fetch import FetchError
from pipeline.sources import ADAPTERS, peoplesoft_classic as pc

FIX = Path(__file__).parent / "fixtures"
JOB_PAGE = (FIX / "calgary_job_315418.html").read_text(encoding="utf-8")
SRC = {"id": "mcmaster", "company": "McMaster University", "adapter": "peoplesoft_classic",
       "url": "https://careers.mcmaster.ca/psp/prcsprd/EMPLOYEE/HRMS/c/HRS_HRAM.HRS_APP_SCHJOB.GBL?Page=HRS_APP_SCHJOB"
              "&Action=U&FOCUS=Applicant&SiteId=1001",
       "job_base": "https://hrprd.mcmaster.ca/psc/prhrprd/EMPLOYEE/HRMS/c/HRS_HRAM.HRS_APP_SCHJOB.GBL",
       "site_id": "1001", "official_domain": "mcmaster.ca"}


def row(i, jid, title, where="Central Campus"):
    return (f'<a id="POSTINGLINK${i}" title="Display details of {title} - {jid}">{title} -  {jid}</a>'
            f'<span id="JOBATTRIBUTES${i}">Department: SCI MMKHI   | Location: {where}   | Posted Date: 2026/12/18</span>')


PAGE1 = "<html><div>3 matches found</div>" + row(0, "315418", "Program Manager") + row(1, "2", "Recruitment Officer") + "</html>"
PAGE2 = "<html><div>3 matches found</div>" + row(0, "3", "Caretaker", "Ron Joyce Centre") + "</html>"


class FakeVisit:
    def __init__(self, list_pages):
        self.list_pages, self.asked = list_pages, []

    def pages(self, url, **kw):
        self.asked.append(("list", url, kw))
        return self.list_pages

    def html(self, url, **kw):
        self.asked.append(("job", url, kw))
        if "JobOpeningId=315418&PostingSeq=1" in url:
            return JOB_PAGE
        return "<html>Search Jobs</html>"


def fake(visit):
    @contextmanager
    def opener():
        yield visit
    return opener


class PeopleSoftClassic(unittest.TestCase):
    def test_registered(self):
        self.assertIs(ADAPTERS["peoplesoft_classic"], pc)

    def test_list_pages(self):
        rows, total = pc.parse_list([PAGE1, PAGE2], lambda j: "u" + j, "list")
        self.assertEqual(total, 3)
        self.assertEqual([r["job_id"] for r in rows], ["315418", "2", "3"])
        self.assertEqual((rows[0]["title"], rows[0]["department"], rows[0]["location"], rows[0]["posted_date"],
                          rows[0]["posting_url"]),
                         ("Program Manager", "SCI MMKHI", "Central Campus", "2026-12-18", "list"))

    def test_changed_page_is_an_error_not_an_empty_list(self):
        with self.assertRaises(pc.ParseError):
            pc.parse_list(["<html>Sign in</html>"], str, "list")

    def test_one_visit_reads_list_and_jobs(self):
        v = FakeVisit([PAGE1, PAGE2])
        with tempfile.TemporaryDirectory() as tmp:
            r = pc.fetch_source(SRC, tmp, robots_fn=lambda u: True, sleep=lambda s: None, visit=fake(v))
            self.assertEqual(r.status, "ok", r.message)
            saved = {p["source_job_id"]: p for p in
                     json.loads((Path(tmp) / "raw" / "mcmaster" / "postings.json").read_text())["postings"]}
        kind, url, kw = v.asked[0]
        self.assertEqual((kind, url, kw["frame"]), ("list", SRC["url"], "TargetContent"))
        self.assertIn("hdown", kw["next_button"])
        job = saved["315418"]
        self.assertIn("As a Grant Consultant", job["document_text"])
        self.assertEqual(job["posting_url"], SRC["url"])          # visitors can only open a job from the list
        self.assertTrue(job["canonical_url"].endswith("JobOpeningId=315418&PostingSeq=1"))
        self.assertTrue(saved["2"]["retrieval_error"])            # not a job page: kept, error recorded
        self.assertTrue(all(u.startswith(("https://careers.mcmaster.ca/", "https://hrprd.mcmaster.ca/"))
                            for _, u, _ in v.asked))

    def test_robots_refusal_opens_nothing(self):
        v = FakeVisit([PAGE1])
        with tempfile.TemporaryDirectory() as tmp:
            r = pc.fetch_source(SRC, tmp, robots_fn=lambda u: "hrprd" not in u, sleep=lambda s: None, visit=fake(v))
        self.assertEqual(r.status, "blocked_by_robots")
        self.assertEqual(v.asked, [])

    def test_no_browser_keeps_saved_jobs(self):
        @contextmanager
        def broken():
            raise FetchError("the browser reader is not installed")
            yield
        with tempfile.TemporaryDirectory() as tmp:
            r = pc.fetch_source(SRC, tmp, robots_fn=lambda u: True, sleep=lambda s: None, visit=broken)
        self.assertEqual(r.status, "fetch_failed")
        self.assertIn("kept unchanged", r.message)

    def test_placed_in_hamilton(self):
        self.assertEqual(locations.LOCAL["mcmaster"], "Hamilton ON")
        self.assertEqual(locations.LOCAL["mcmasterfaculty"], "Hamilton ON")


if __name__ == "__main__":
    unittest.main()
