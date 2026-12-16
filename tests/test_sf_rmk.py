"""pipeline/sources/sf_rmk.py: SuccessFactors careers sites, checked on the Government of Alberta's saved pages (same layout)."""
import unittest
from pathlib import Path

from pipeline.sources import sf_rmk
from pipeline.sources.listed_jobs import ParseError

FX = Path(__file__).resolve().parent / "fixtures"


class SfRmk(unittest.TestCase):
    def test_listing(self):
        rows, total = sf_rmk.parse_listing((FX / "alberta_search_1.html").read_text(), "https://jobpostings.alberta.ca/search/")
        self.assertEqual((len(rows), total), (25, 137))
        self.assertTrue(all(r["url"].startswith("https://jobpostings.alberta.ca/job/") for r in rows))

    def test_job_page(self):
        d = sf_rmk.parse_job_page((FX / "alberta_job_606490017.html").read_text(), "u")
        self.assertEqual(d["title"], "Manager, Financial Operations")
        self.assertEqual(d["closing_date"], "2026-10-14")
        self.assertIn("Job Requisition", d["text"])

    def test_no_open_positions_is_an_empty_list(self):
        html = ("<html><body><div>Search results for \"\". There are currently no open positions matching \" \". "
                "The 0 most recent jobs posted by AGLC are listed below.</div></body></html>")
        self.assertEqual(sf_rmk.parse_listing(html, "https://careers.aglc.ca/search/"), ([], 0))

    def test_not_a_job_list(self):
        with self.assertRaises(ParseError):
            sf_rmk.parse_listing("<html><p>Sign in</p></html>", "https://x.ca/search/")

    def test_dates(self):
        self.assertEqual(sf_rmk.parse_date("January 9, 2027"), "2027-01-09")
        self.assertEqual(sf_rmk.parse_date("9 Jan. 2027"), "2027-01-09")
        self.assertIsNone(sf_rmk.parse_date("Open until filled"))

    def test_search_address(self):
        self.assertEqual(sf_rmk.search_url("https://jobs.toronto.ca/jobsatcity", 50),
                         "https://jobs.toronto.ca/jobsatcity/search/?q=&sortColumn=referencedate&sortDirection=desc&startrow=50")


if __name__ == "__main__":
    unittest.main()
