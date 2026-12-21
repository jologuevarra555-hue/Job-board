"""pipeline/sources/city_pages.py, on real pages of Nanaimo, North Bay and Saanich (2026-12-21, trimmed)."""
import unittest
from pathlib import Path

from pipeline.sources import city_pages as cp

FIX = Path(__file__).parent / "fixtures"
page = lambda name: (FIX / f"city_pages_{name}.html").read_text(encoding="utf-8")


class CityPages(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(cp.date_in("Closes: Jan 04, 2027 4:30 PM"), "2027-01-04")
        self.assertEqual(cp.date_in("January 4, 2027"), "2027-01-04")
        self.assertIsNone(cp.date_in("Will remain open until filled"))
        self.assertIsNone(cp.date_in("Feb 31, 2027"))

    def test_nanaimo(self):
        rows = cp.nanaimo_listing(page("nanaimo_list"), "https://www.nanaimo.ca/your-government/careers/job-postings")
        self.assertEqual([(r["title"], r["job_id"], r["closing_date"]) for r in rows],
                         [("Casual Lifeguard/Instructors", None, None), ("Manager, Civic Facilities", "26-144", "2027-01-04")])
        self.assertEqual(rows[1]["url"], "https://www.nanaimo.ca/your-government/careers/job-postings/manager--civic-facilities")
        job = cp.nanaimo_job(page("nanaimo_job"), rows[0]["url"])
        self.assertEqual((job["title"], job["department"]), ("Casual Lifeguard/Instructors", "Recreation & Culture"))
        self.assertIn("lifeguarding and swim instructional duties", job["text"])
        self.assertNotIn("greater diversity", job["text"])       # the site's own introduction is not the job's

    def test_northbay(self):
        rows = cp.northbay_listing(page("northbay_list"), "https://northbay.ca/city-government/careers/")
        self.assertEqual([r["title"] for r in rows], ["Apprentice Mechanic (Temporary Full-Time)", "Signal Technician"])
        self.assertEqual(rows[1]["closing_text"], "until filled")
        job = cp.northbay_job(page("northbay_job"), rows[1]["url"])
        self.assertEqual((job["source_job_id"], job["employment_status"], job["salary_text"]),
                         ("26E-03", "Permanent Full-Time", "$39.30 per hour"))
        self.assertIn("traffic control systems", job["text"])

    def test_saanich(self):
        rows = cp.saanich_listing(page("saanich_list"), "https://www.saanich.ca/EN/main/local-government/careers-at-saanich/"
                                                        "current-employment-opportunities.html")
        self.assertEqual([(r["title"], r["closing_date"]) for r in rows],
                         [("Program Leader I – Youth Centres", None),
                          ("Community Programmer I – Child and Youth Services", "2027-01-17")])
        self.assertEqual(rows[1]["employment_status"], "1 Permanent Full-Time (CUPE Local 2011) Position")
        job = cp.saanich_job(page("saanich_job"), rows[1]["url"])
        self.assertEqual((job["title"], job["source_job_id"], job["closing_date"]),
                         ("Community Programmer I – Child and Youth Services", "26289", "2027-01-17"))
        self.assertIn("$45.03 per hour", job["salary_text"])
        self.assertIn("oversight and daily operations of the Youth Centre", job["text"])

    def test_changed_pages_are_reported(self):
        for listing, job in cp.LAYOUTS.values():
            for parse in (listing, job):
                with self.assertRaises(cp.ParseError):
                    parse("<html><body><h1>Careers</h1></body></html>", "https://example.ca/")


if __name__ == "__main__":
    unittest.main()
