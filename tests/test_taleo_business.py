"""pipeline/sources/taleo_business.py, on Simon Fraser University's real pages (2026-12-21, trimmed)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import FetchError, Fetched
from pipeline.sources import taleo_business as tb
from pipeline.sources.listed_jobs import ParseError

FIX = Path(__file__).parent / "fixtures"
SRC = {"id": "sfu", "company": "Simon Fraser University", "org": "SIMOFRAS", "cws": "37",
       "url": "https://tre.tbe.taleo.net/tre01/ats/careers/v2/searchResults?org=SIMOFRAS&cws=37"}
LIST = (FIX / "taleo_business_sfu_list.html").read_text(encoding="utf-8")
JOB = (FIX / "taleo_business_sfu_job.html").read_text(encoding="utf-8")
PAGE2 = LIST.replace("rid=", "rid=9").split('<a href="/tre01')[0]


class TaleoBusiness(unittest.TestCase):
    def test_list_and_next_link(self):
        rows, nxt = tb.parse_list(LIST, SRC["url"], SRC)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["title"], "Assessment Administrator")
        self.assertEqual(rows[0]["url"], "https://tre.tbe.taleo.net/tre01/ats/careers/v2/viewRequisition?org=SIMOFRAS&cws=37&rid=7544")
        self.assertTrue(nxt.startswith("https://tre.tbe.taleo.net/tre01/ats/careers/v2/searchResults?next&rowFrom=10"))
        self.assertIn("&currentTime=", nxt)
        self.assertTrue(nxt.isascii())

    def test_an_employer_on_another_taleo_server(self):
        banff = {"id": "banffcentre", "org": "BANFFCENTRE", "cws": "39",
                 "url": "https://phe.tbe.taleo.net/phe02/ats/careers/v2/searchResults?org=BANFFCENTRE&cws=39"}
        page = LIST.replace("tre.tbe", "phe.tbe").replace("tre01", "phe02")
        rows, nxt = tb.parse_list(page, tb.list_url(banff), banff)
        self.assertEqual(tb.list_url(banff), banff["url"])
        self.assertEqual(rows[0]["url"], "https://phe.tbe.taleo.net/phe02/ats/careers/v2/viewRequisition?org=BANFFCENTRE&cws=39&rid=7544")
        self.assertTrue(nxt.startswith("https://phe.tbe.taleo.net/phe02/ats/careers/v2/searchResults?next&rowFrom=10"))
        self.assertTrue(tb.list_url({**banff, "url": "https://example.com/x"}).startswith(tb.BASE))
        away = page.replace('href="/phe02/', 'href="https://tre.tbe.taleo.net/phe02/')
        self.assertIsNone(tb.parse_list(away, tb.list_url(banff), banff)[1])      # a link to another server is not followed

    def test_job(self):
        j = tb.parse_job(JOB)
        self.assertEqual(j["title"], "Assessment Administrator")
        self.assertEqual(j["closing_date"], "2027-01-10")            # the page's own date, not the UTC one (January 11)
        self.assertEqual(j["closing_date_text"], "January 10, 2027")
        self.assertEqual(j["posted_date"], "2026-12-18")
        self.assertEqual(j["salary_text"], "78,813 to 94,005 annually")
        self.assertEqual(j["employment_status"], "Permanent Full Time")
        self.assertIn("Surrey", j["location"])
        self.assertIn("Simon Fraser University is a leading research university", j["text"])

    def test_closing_day(self):
        self.assertEqual(tb.closing_day("2027-02-01 05:00:00.0"), "2027-01-31")      # Oakville's list says 1/31/27
        self.assertIsNone(tb.closing_day(None))

    def test_other_pages_are_a_parse_error(self):
        with self.assertRaises(ParseError):
            tb.parse_list("<html>Come Back Soon</html>", SRC["url"], SRC)
        with self.assertRaises(ParseError):
            tb.parse_job("<html></html>")

    def run_with(self, page2):
        asked = []

        def fetch(url, **_):
            asked.append(url)
            body = JOB if "viewRequisition" in url else LIST if "org=" in url else page2
            if body is None:
                raise FetchError(f"{url}: HTTP 500", status=500)
            return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-21T00:00:00+00:00")

        with tempfile.TemporaryDirectory() as tmp:
            r = tb.fetch_source(SRC, Path(tmp), fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            saved = json.loads((Path(tmp) / "raw" / "sfu" / "postings.json").read_text())
        return r, saved, asked

    def test_reads_every_page_of_the_list(self):
        r, saved, _ = self.run_with(PAGE2)
        self.assertEqual(r.status, "ok")
        self.assertEqual(len(saved["postings"]), 6)
        self.assertNotIn("nothing was marked", r.message)

    def test_a_failed_or_repeated_page_marks_nothing_closed(self):
        for page2 in (None, LIST):
            r, saved, _ = self.run_with(page2)
            self.assertEqual(len(saved["postings"]), 3)
            self.assertIn("nothing was marked", r.message)


class PageWithoutJobData(unittest.TestCase):
    def test_bc_securities_commission(self):
        """No schema.org data and no name on the text: it stands in the column beside the box with the title (2026-12-23)."""
        html = ('<div class="row"><div class="col-md-4"><div class="well oracletaleocwsv2-job-description"><strong> Legal Counsel </strong><div class="row">'
                '<div><span>Location</span><strong>Vancouver, BC</strong></div><div><span>Employment Duration</span><strong>Permanent - Full Time</strong></div>'
                '<div><span>Closing Date</span><strong>1/8/27</strong></div></div></div><a href="applyRequisition?rid=601">Apply Now</a></div>'
                f'<div class="col-md-8"><section><h2>Company Overview</h2><p>{"We regulate the markets. " * 20}</p></section></div></div>')
        job = tb.parse_job(html)
        self.assertEqual({k: job[k] for k in ("title", "location", "employment_status", "closing_date", "closing_date_text")}, {
            "title": "Legal Counsel", "location": "Vancouver, BC", "employment_status": "Permanent - Full Time",
            "closing_date": "2027-01-08", "closing_date_text": "1/8/27"})
        self.assertIn("We regulate the markets.", job["text"])
        self.assertNotIn("Apply Now", job["text"])
        with self.assertRaises(tb.ParseError):                     # a page without its text is reported, never saved half
            tb.parse_job(html.replace("We regulate the markets. ", ""))
        self.assertEqual([tb.short_day(d) for d in ("12/31/26", "03/01/2027", "31/12/26", "Open until filled", None)],
                         ["2026-12-31", None, None, None, None])


if __name__ == "__main__":
    unittest.main()
