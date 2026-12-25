"""HRSmart / Deltek Talent Management job sites (pipeline/sources/hrsmart.py), laid out like the real pages of 2026-12-25."""
import tempfile
import unittest
from types import SimpleNamespace

from pipeline.sources import hrsmart

HOME = "https://york.hua.hrsmart.com/hr/ats/JobSearch/viewAll"
SOURCE = {"id": "x", "company": "X", "adapter": "hrsmart", "url": HOME, "default_location": "Newmarket, ON",
          "title_prefix": r"ADMN O \d+R - "}


def listing(numbers, total, first=1, prefix=""):
    rows = "".join(f'<tr><td>{n}</td><td><a href="/hr/ats/Posting/view/{n}"><i class="fas"></i> <span>{prefix}Technician {n}</span></a></td>'
                   '<td>Permanent Full-Time</td><td> 145 Harry Walker Parkway, Newmarket, ON, CA L3Y 7B3<br/></td><td>August 25, 2026</td>'
                   '<td>January 29, 2027</td></tr>' for n in numbers)
    return ('<table id="jobSearchResultsGrid_table"><tr><th>Req. #</th><th>Job Title</th><th>Status</th><th>Location</th><th>Date Opened</th>'
            f'<th>Close Date</th></tr>{rows}</table><div>{first} - {first + len(numbers) - 1} of {total}</div>')


def field(label, value, id_="job_details_f_x_0"):
    return (f'<div class="form-group row"><div class="job-detail-label"> {label} </div>'
            f'<div class="job-detail-input" id="{id_}"> {value} </div></div>')


JOB = (field("Job Title", "Technician", "job_details_ats_requisition_title") + field("Status", "Permanent Full-Time")
       + field("Temporary - Approximate length", "") + field("Salary", "Per hour") + field("Salary Grade", "$47.32 - $51.13")
       + field("Department", "York Region -&gt; Public Works")
       + field("Location", "145 Harry Walker Parkway, - Newmarket, ON L3Y 7B3 CA (Primary)<br/>", "job_details_hua_location_id")
       + field("Close Date", "January 29, 2027") + field("Job Description (E)", "<p>Repairs instruments. " + "Keeps water safe. " * 20 + "</p>"))


class HRSmart(unittest.TestCase):
    def test_a_row_of_the_list(self):
        rows, total = hrsmart.parse_list(listing([9711], 1), HOME)
        self.assertEqual(total, 1)
        self.assertEqual(rows[0], {"url": "https://york.hua.hrsmart.com/hr/ats/Posting/view/9711", "job_id": "9711", "title": "Technician 9711",
                                   "employment_status": "Permanent Full-Time", "location": "Newmarket, ON", "posted_date": "2026-08-25",
                                   "closing_text": "January 29, 2027", "closing_date": "2027-01-29"})

    def test_dates_and_places(self):
        self.assertEqual(hrsmart._day("12/22/2026"), "2026-12-22")
        self.assertIsNone(hrsmart._day("Open"))
        self.assertEqual(hrsmart._place("17250 Yonge Street, - Newmarket, ON L3Y 6Z1 CA (Primary) Hybrid work may apply - CA"), "Newmarket, ON")
        self.assertIsNone(hrsmart._place("Various"))
        self.assertEqual(hrsmart._place("Colwood, BC V9C 1R1 CA Multiple Locations, BC CA (Primary) Victoria, BC V9B 6X2 CA"), "Colwood, BC; Victoria, BC")
        self.assertEqual(hrsmart._place("Multiple Locations, BC CA (Primary)"), "BC")
        self.assertEqual(hrsmart._place("Youth Centre - Newmarket, ON L3Y 1A1 CA Multiple Community Newmarket, ON L3Y 1A1 CA"), "Newmarket, ON")

    def test_one_job(self):
        job = hrsmart.parse_job(JOB)
        self.assertEqual((job["salary_text"], job["location"], job["closing_date"], job["employment_status"]),
                         ("$47.32 - $51.13 per hour", "Newmarket, ON", "2027-01-29", "Permanent Full-Time"))
        self.assertTrue(job["text"].startswith("Status: Permanent Full-Time\nSalary: Per hour"))
        self.assertIn("Department: York Region, Public Works", job["text"])
        self.assertIn("\n\nJob Description\nRepairs instruments.", job["text"])
        self.assertEqual(hrsmart.parse_job(JOB.replace("Per hour", "").replace("$47.32", "$45.65"))["salary_text"], "$45.65 - $51.13 an hour")

    def test_a_changed_page_is_an_error(self):
        for html in ("<p>Nothing</p>", listing([1], 1).replace("1 - 1 of 1", "")):
            with self.assertRaises(hrsmart.ParseError):
                hrsmart.parse_list(html, HOME)
        with self.assertRaises(hrsmart.ParseError):
            hrsmart.parse_job("<h1>Job Details</h1>")

    def test_every_page_of_the_list_and_robots_txt(self):
        asked = []

        def fetch(url, **kw):
            asked.append(url)
            html = JOB if "Posting" in url else listing(range(100, 200), 120, prefix="ADMN O 18R - ") if url.endswith("page:1") else listing(range(200, 220), 120, 101)
            return SimpleNamespace(body=html.encode(), sha256="s", final_url=url, fetched_at="2026-12-25T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = hrsmart.fetch_source(SOURCE, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None, limit=3)
            self.assertEqual((r.status, len(r.postings)), ("ok", 3), r.message)
            self.assertEqual(r.postings[0]["title"], "Technician 100")
            self.assertEqual(sum("JobSearch" in u for u in asked), 2)
            r = hrsmart.fetch_source(SOURCE, tmp, fetch_fn=fetch, robots_fn=lambda u: False, sleep=lambda s: None)
            self.assertEqual(r.status, "blocked_by_robots")


if __name__ == "__main__":
    unittest.main()
