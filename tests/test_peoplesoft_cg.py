"""pipeline/sources/peoplesoft_cg.py: PeopleSoft Candidate Gateway "View All Jobs" list + job pages (Winnipeg, Surrey,
Metro Vancouver, CBE, EPSB). The job page is the City of Calgary's saved real page (same PeopleSoft layout)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import locations
from pipeline.fetch import FetchError, Fetched
from pipeline.sources import ADAPTERS, peoplesoft_cg as ps

FIX = Path(__file__).parent / "fixtures"
JOB_PAGE = (FIX / "calgary_job_315418.html").read_text(encoding="utf-8")
SRC = {"id": "winnipeg", "company": "City of Winnipeg", "adapter": "peoplesoft_cg", "host": "careers.winnipeg.ca",
       "site": "cgext", "node": "HRMS", "site_id": "1", "url": "https://careers.winnipeg.ca/x",
       "official_domain": "winnipeg.ca"}


def row(i, jid, title, opened="12/18/2026", closes=""):
    return (f'<span id="SCH_JOB_TITLE${i}">{title}</span><span id="HRS_APP_JBSCH_I_HRS_JOB_OPENING_ID${i}">{jid}</span>'
            f'<span id="LOCATION${i}">Winnipeg Fleet Mgmt Agency</span>'
            f'<span id="HRS_APP_JBSCH_I_HRS_DEPT_DESCR${i}">FM-Manufacturing Shop</span>'
            f'<span id="JOB_FAMILY_LABEL${i}">Trades</span><span id="SCH_OPENED${i}">{opened}</span>'
            f'<span id="HRS_CLS_DT_DESCR${i}">{closes}</span>')


LIST = ("<html><body><div>2 jobs found.</div>" + row(0, "315418", "Capital Grant Consultant", closes="01/14/2027")
        + row(1, "999", "Welder") + "</body></html>")


class PeopleSoftCG(unittest.TestCase):
    def test_registered(self):
        self.assertIs(ADAPTERS["peoplesoft_cg"], ps)

    def test_addresses(self):
        self.assertEqual(ps.list_url(SRC), "https://careers.winnipeg.ca/psc/cgext/EMPLOYEE/HRMS/c/HRS_HRAM_FL."
                                           "HRS_CG_SEARCH_FL.GBL?Page=HRS_APP_SCHJOB_FL&Action=U&FOCUS=Applicant&SiteId=1")
        self.assertTrue(ps.job_url(SRC, "7").endswith("Page=HRS_APP_JBPST_FL&Action=U&FOCUS=Applicant&SiteId=1"
                                                      "&JobOpeningId=7&PostingSeq=1"))

    def test_listing(self):
        rows, total = ps.parse_listing(LIST, lambda j: "u" + j)
        self.assertEqual(total, 2)
        r = rows[0]
        self.assertEqual((r["job_id"], r["title"], r["department"], r["category"], r["posted_date"], r["closing_date"]),
                         ("315418", "Capital Grant Consultant", "FM-Manufacturing Shop", "Trades", "2026-12-18",
                          "2027-01-14"))
        self.assertIsNone(rows[1]["closing_date"])

    def test_changed_page_is_an_error_not_an_empty_list(self):
        with self.assertRaises(ps.ParseError):
            ps.parse_listing("<html>An error has occurred</html>", str)

    def test_fetch_source_reads_only_the_list_and_job_pages(self):
        asked = []

        def get(url, **kw):
            asked.append(url)
            if "Page=HRS_APP_SCHJOB_FL" in url:
                body = LIST
            elif "JobOpeningId=315418&PostingSeq=2" in url:
                body = JOB_PAGE                       # posted again: posting 1 is the search page, not the job
            elif "JobOpeningId=315418" in url:
                body = "<html>Search Jobs</html>"
            else:
                raise FetchError(f"{url}: HTTP 500", status=500)
            return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-21T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = ps.fetch_source(SRC, tmp, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None)
            self.assertEqual(r.status, "ok", r.message)
            saved = {p["source_job_id"]: p for p in
                     json.loads((Path(tmp) / "raw" / "winnipeg" / "postings.json").read_text())["postings"]}
        self.assertEqual(saved["315418"]["title"], "Capital Grant Consultant")
        self.assertIn("As a Grant Consultant", saved["315418"]["document_text"])
        self.assertEqual(saved["315418"]["structured"]["closing_date"], "2026-10-26")      # the page's own Apply By
        self.assertTrue(saved["315418"]["application_url"].endswith("JobOpeningId=315418&PostingSeq=2"))
        self.assertTrue(saved["999"]["retrieval_error"])                                   # kept, error recorded
        self.assertTrue(all("Page=HRS_APP_SCHJOB_FL" in u or "Page=HRS_APP_JBPST_FL" in u for u in asked))

    def test_school_boards_are_placed_in_their_city(self):
        self.assertEqual(locations.resolve("epsb", "Bannerman", ""), ({"AB": ["Edmonton"]}, False))
        self.assertEqual(locations.resolve("cbe", "Highfield Building", ""), ({"AB": ["Calgary"]}, False))


if __name__ == "__main__":
    unittest.main()
