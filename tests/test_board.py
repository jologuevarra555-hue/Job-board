"""The job board data (pipeline/board.py): every open job from every source, with its posting text, and no matching."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from pipeline.board import _page, build_board

ROOT = Path(__file__).resolve().parent.parent


def job(key, source, title, closing=None, listed=True, text="Duties\nDo the work."):
    return {"job_key": key, "source_id": source, "title": title, "company": "Employer", "location": "Edmonton, AB",
            "closing_date": closing, "listed_now": listed, "description": text, "posting_url": "https://jobs.alberta.ca/" + key[-1],
            "first_seen": "2026-12-10T00:00:00+00:00", "division": None, "employment_status": "Permanent"}


class Board(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.jobs = Path(self.tmp.name) / "jobs.json"
        self.jobs.write_text(json.dumps({"jobs": [
            job("https://a/1", "edmonton", "Clerk", "2026-12-20"),
            job("https://b/2", "grandeprairie", "Arborist", "2026-12-18", text=None),
            job("https://c/3", "calgary", "Closed one", "2026-12-01"),
            job("https://d/4", "alberta", "Gone from the listing", listed=False),
            job("https://e/5", "strathcona", "No closing date"),
        ]}))

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_open_listed_job_with_its_text(self):
        d = build_board(ROOT, date(2026, 12, 14), self.jobs)
        self.assertEqual([j["title"] for j in d["jobs"]], ["Arborist", "Clerk", "No closing date"])   # closing soonest first
        self.assertEqual(d["count"], 3)
        self.assertEqual(d["with_text"], 2)
        clerk = next(j for j in d["jobs"] if j["title"] == "Clerk")
        self.assertEqual(clerk["description"], "Duties\nDo the work.")
        self.assertEqual(clerk["department"], "")
        self.assertEqual(next(j for j in d["jobs"] if j["title"] == "Arborist")["description"], "")
        for j in d["jobs"]:
            self.assertFalse({"tier", "essential", "relevance", "keyword_match"} & set(j))

    def test_lists_every_enabled_source_even_with_no_jobs(self):
        d = build_board(ROOT, date(2026, 12, 14), self.jobs)
        enabled = [s["id"] for s in json.loads((ROOT / "sources.json").read_text())["sources"] if s.get("enabled")]
        self.assertEqual([s["id"] for s in d["sources"]][:len(enabled)], enabled)
        self.assertEqual({s["id"]: s["count"] for s in d["sources"]}["edmonton"], 1)
        self.assertEqual({s["id"]: s["count"] for s in d["sources"]}["calgary"], 0)
        self.assertEqual({s["id"]: s["name"] for s in d["sources"]}["grandeprairie"], "City of Grande Prairie")

    def test_a_job_gc_jobs_only_links_to_is_shown_once_from_the_employers_own_site(self):
        bank = "https://careers.bankofcanada.ca/job/"
        rows = [("own", "bankofcanada", bank + "Ottawa-%28Downtown%29-Supervisor-ON/608254017/", None),
                ("copy", "gcjobs", "https://emploisfp-psjobs.cfp-psc.gc.ca/psrs-srfp/applicant/page1800?poster=1",
                 bank + "Ottawa-or-Toronto-Supervisor%2C-Registration-ON/608254017/"),
                ("only on GC Jobs", "gcjobs", "https://emploisfp-psjobs.cfp-psc.gc.ca/psrs-srfp/applicant/page1800?poster=2",
                 bank + "Ottawa-Analyst-ON/608999999/"),
                ("GC Jobs itself", "gcjobs", "https://emploisfp-psjobs.cfp-psc.gc.ca/psrs-srfp/applicant/page1800?poster=3", None)]
        self.jobs.write_text(json.dumps({"jobs": [
            dict(job(f"k{i}", source, title), posting_url=url, application_url=apply)
            for i, (title, source, url, apply) in enumerate(rows)]}))
        shown = [j["title"] for j in build_board(ROOT, date(2026, 12, 14), self.jobs)["jobs"]]
        self.assertEqual(sorted(shown), ["GC Jobs itself", "only on GC Jobs", "own"])

    def test_job_page_addresses_are_compared_without_their_words(self):
        same = [("https://x.wd10.myworkdayjobs.com/Site/job/Ottawa/Analyst_JR-841", "https://x.wd10.myworkdayjobs.com/en-US/Site/job/Analyst_JR-841"),
                ("https://jobs.a.ca/job/One/600654517/", "https://jobs.a.ca/job/Un/600654517?utm_source=gc")]
        for a, b in same:
            self.assertEqual(_page(a), _page(b))
        self.assertNotEqual(_page("https://a.taleo.net/v2/viewRequisition?org=A&rid=7"), _page("https://a.taleo.net/v2/viewRequisition?org=A&rid=8"))
        self.assertIsNone(_page(None))
        self.assertIsNone(_page("mailto:hr@town.ca"))


if __name__ == "__main__":
    unittest.main()
