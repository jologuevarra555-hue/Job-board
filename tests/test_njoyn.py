"""pipeline/sources/njoyn.py, checked on real Njoyn pages saved 2026-12-15 (Abbotsford, Vaughan, Carleton)."""
import unittest
from pathlib import Path

from pipeline.sources import njoyn
from pipeline.sources.listed_jobs import ParseError

FX = Path(__file__).resolve().parent / "fixtures"
ABB = "https://abbotsford.njoyn.com/CL3/xweb/xweb.asp?page=joblisting&CLID=55227&lang=1"
CARL = "https://carleton.njoyn.com/CL2/xweb/xweb.asp?page=joblisting&CLID=53443&lang=1"


class Njoyn(unittest.TestCase):
    def test_list(self):
        rows = njoyn.parse_listing((FX / "njoyn_abbotsford_list.html").read_text(), ABB)
        self.assertEqual(len(rows), 3)
        r = rows[0]
        self.assertEqual((r["job_id"], r["title"], r["closing_date"]), ("J1026-0979", "FT Guard/Instructor", "2026-12-17"))
        self.assertNotIn("tbtoken", r["url"])
        self.assertTrue(r["url"].startswith("https://abbotsford.njoyn.com/CL3/xweb/xweb.asp?clid=55227&Page=JobDetails"))

    def test_list_with_day_month_year_dates(self):
        rows = njoyn.parse_listing((FX / "njoyn_carleton_list.html").read_text(), CARL)
        self.assertEqual(len(rows), 15)
        self.assertEqual((rows[0]["posted_date"], rows[0]["closing_date"]), ("2026-12-15", "2026-12-22"))

    def test_an_employers_own_codes_are_not_a_job_type(self):
        html = (FX / "njoyn_abbotsford_list.html").read_text()
        kind = njoyn.parse_listing(html, ABB)[0]["employment_status"]
        self.assertTrue(kind)
        coded = njoyn.parse_listing(html.replace(kind, "BDC"), ABB)           # Gatineau
        self.assertIsNone(coded[0]["employment_status"])
        self.assertEqual(njoyn._kind("FT"), "FT")

    def test_a_link_without_the_client_number(self):
        page = "https://clients.njoyn.com/cl2/xweb/xweb.asp?page=joblisting&CLID=51330&lang=1"
        self.assertEqual(njoyn.job_url("XWeb.asp?NTKN=c&Page=JobDetails&Jobid=J1226-0137&BRID=384795&SBDID=1", page),
                         "https://clients.njoyn.com/cl2/xweb/XWeb.asp?ntkn=c&clid=51330&Page=JobDetails&Jobid=J1226-0137&brid=384795&lang=1")

    def test_a_job_in_the_employers_own_frame(self):               # CIBC Mellon: each label stands on a line above its value
        lines = {"Job Number:": "J0926-0005", "Employment Type:": "Full Time", "City:": "Toronto", "Posting Date:": "December 18, 2026",
                 "Closing Date:": "January 15, 2027"}
        html = ('<div class="side-nav">Careers Home</div><div class="side-nav-content"><div class="widget-container"><h2>Analytics Manager</h2>'
                + "".join(f"<div>{k}</div><div>{v}</div>" for k, v in lines.items()) + "<p>You lead the team.</p></div></div>")
        d = njoyn.parse_job_page(html, "u")
        self.assertEqual((d["location"], d["employment_status"], d["posted_date"], d["closing_date"]),
                         ("Toronto", "Full Time", "2026-12-18", "2027-01-15"))
        self.assertNotIn("Careers Home", d["text"])

    def test_job_pages(self):
        d = njoyn.parse_job_page((FX / "njoyn_vaughan_job.html").read_text(), "u")
        self.assertEqual(d["title"], "Senior Manager, Business and Sector Development")
        self.assertEqual((d["closing_date"], d["salary_text"]), ("2027-01-15", "$153,225.00 - $179,251.00/Year"))
        a = njoyn.parse_job_page((FX / "njoyn_abbotsford_job.html").read_text(), "u")
        self.assertNotIn("Career Alert", a["text"])
        self.assertNotIn("JavaScript", a["text"])
        c = njoyn.parse_job_page((FX / "njoyn_carleton_job.html").read_text(), "u")
        self.assertEqual(c["department"], "Student Experience Office")

    def test_not_njoyn(self):
        with self.assertRaises(ParseError):
            njoyn.parse_listing("<html></html>", ABB)
        with self.assertRaises(ParseError):
            njoyn.parse_job_page("<html><p>x</p></html>", "u")



class OtherLabels(unittest.TestCase):
    """Airdrie, Saint John and Queen's name the lines differently (pages saved 2026-12-16)."""
    def page(self, name):
        return njoyn.parse_job_page((FX / f"njoyn_{name}_job.html").read_text(encoding="utf-8", errors="replace"), "u")

    def test_airdrie_position_id_and_min_max_salary(self):
        d = self.page("airdrie")
        self.assertEqual((d["closing_date"], d["employment_status"]), ("2026-12-24", "Full Time"))
        self.assertEqual(d["salary_text"], "$46.81/Hour - $58.51/Hour")
        self.assertIn("fastest growing cities in Alberta", d["text"])

    def test_saint_john_competition_number(self):
        d = self.page("saintjohn")
        self.assertEqual((d["closing_date"], d["salary_text"]), ("2027-01-12", "$89,911.00 - $120,205.00/Year"))

    def test_queens_position_title(self):
        d = self.page("queensu")
        self.assertEqual((d["title"], d["posted_date"], d["closing_date"]), ("Hub Coordinator", "2026-12-15", "2027-01-11"))


if __name__ == "__main__":
    unittest.main()
