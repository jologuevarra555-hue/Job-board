"""The older SuccessFactors job site (Kingston Health Sciences Centre), as its list was on 2026-12-29."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from pipeline.fetch import FetchError
from pipeline.sources import sf_xml

SOURCE = {"id": "kingstonhsc", "company": "Kingston Health Sciences Centre", "url": "https://career012.successfactors.eu/career?company=KGH"}
TEXT = """<h2>Registered Nurse</h2><img src="data:image/png;base64,AAAA"/><p><strong>Location:</strong> Kingston General Hospital Site</p>
<p><strong>Hours of Work:</strong> Part-Time Position; Day Shifts</p><p><strong>Pay Band:</strong> $38.80 - $52.91 per hour</p>
<p><strong>Union:</strong> ONA</p>""" + "<p>Cares for patients.</p>" * 8


def feed(*jobs):
    return ("""<?xml version="1.0" encoding="UTF-8"?>\n<Job-Listing>""" + "".join(
        f"<Job><JobTitle><![CDATA[{title}]]></JobTitle><Job-Description><![CDATA[{text}]]></Job-Description><ReqId>{number}</ReqId>"
        "<filter1><label>Job Category</label><value>Nursing</value></filter1></Job>" for number, title, text in jobs) + "</Job-Listing>").encode()


class OlderSuccessFactors(unittest.TestCase):
    def test_a_job(self):
        r, = sf_xml.parse_list(feed((105384, "Nurse &amp; Educator", TEXT)), SOURCE)
        self.assertEqual((r["job_id"], r["title"], r["category"], r["location"], r["employment_status"], r["salary_text"]),
                         ("105384", "Nurse & Educator", "Nursing", "Kingston General Hospital Site", "Part-Time Position; Day Shifts",
                          "$38.80 - $52.91 per hour"))
        self.assertEqual(r["posting_url"], "https://career012.successfactors.eu/sfcareer/jobreqcareer?jobId=105384&company=KGH")
        self.assertIn("Cares for patients.", r["text"])
        self.assertNotIn("base64", r["text"])

    def test_a_box_without_a_name(self):
        """Peterborough's list has "<>208593</>" in every job, which is no valid XML."""
        self.assertEqual(sf_xml.parse_list(feed((7, "Clerk", TEXT)).replace(b"<ReqId>", b"<>208593</>\n<ReqId>"), SOURCE)[0]["job_id"], "7")

    def test_the_pay_band_without_an_amount_is_no_pay(self):
        r, = sf_xml.parse_list(feed((1, "Clerk", "<p>Pay Band: C</p><p>Hourly Rate: $25.00</p>" + "<p>Answers the phone.</p>" * 9)), SOURCE)
        self.assertEqual(r["salary_text"], "$25.00")

    def test_blanks_that_only_the_job_page_fills_in_are_left_out(self):
        text = ("<p>Requisition ID: [[id]]</p><p>Employment Type: [[jobGrade3]] (On-site)</p><p>Salary: $40.11 per hour</p>"
                "<p>Join [[company]]. " + "Fixes the buses. " * 14 + "</p>")
        r, = sf_xml.parse_list(feed((1, "Mechanic", text)), SOURCE)
        self.assertNotIn("[[", r["text"])
        self.assertNotIn("Requisition", r["text"])
        self.assertIn("Fixes the buses.", r["text"])
        self.assertEqual((r["employment_status"], r["salary_text"]), (None, "$40.11 per hour"))

    def test_a_changed_site_is_reported(self):
        for body in (b"<html><p>Sign in", b"<html/>", feed(("x", "Clerk", "")), feed((5, "", "")), b'<!DOCTYPE a [<!ENTITY b "c">]><Job-Listing/>'):
            with self.subTest(body[:30]), self.assertRaises(sf_xml.ParseError):
                sf_xml.parse_list(body, SOURCE)
        with self.assertRaises(sf_xml.ParseError):
            sf_xml.list_url({"url": "https://career012.successfactors.eu/career"})

    def run_it(self, body, ok=True):
        asked = []

        def get(url, **kw):
            asked.append(url)
            if isinstance(body, Exception):
                raise body
            return SimpleNamespace(body=body, sha256="0", url=url, final_url=url)
        with tempfile.TemporaryDirectory() as d:
            return sf_xml.fetch_source(SOURCE, Path(d), fetch_fn=get, robots_fn=lambda u: ok, sleep=lambda s: None), asked

    def test_a_run_asks_for_one_page(self):
        done, asked = self.run_it(feed((1, "Nurse", TEXT), (2, "Clerk", TEXT)))
        self.assertEqual((done.status, len(done.postings)), ("ok", 2))
        self.assertEqual(asked, ["https://career012.successfactors.eu/career?company=KGH&career_ns=job_listing_summary&resultType=XML"])

    def test_nothing_is_lost_when_it_does_not_work(self):
        self.assertEqual(self.run_it(feed())[0].status, "no_postings_found")
        self.assertEqual(self.run_it(b"<html/>")[0].status, "parse_failed")
        self.assertEqual(self.run_it(FetchError("HTTP 500"))[0].status, "fetch_failed")
        self.assertEqual(self.run_it(feed(), ok=False)[0].status, "blocked_by_robots")


if __name__ == "__main__":
    unittest.main()
