"""pipeline/sources/dayforce.py: list read with a browser (faked here), job pages read as plain HTML."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import browser
from pipeline.fetch import FetchError, Fetched
from pipeline.sources import ADAPTERS, dayforce

LIST_URL = "https://jobs.dayforcehcm.com/en-US/rockyview/CANDIDATEPORTAL/jobs"
SRC = {"id": "rockyview", "company": "Rocky View County", "adapter": "dayforce", "url": LIST_URL,
       "official_domain": "rockyview.ca"}
PAGE1 = """<html><a href="/en-US/rockyview/CANDIDATEPORTAL/jobs/4107">Read more about Executive Director, Corporate Services,
Req# 469</a><a href="/en-US/rockyview/CANDIDATEPORTAL/jobs/4107">Read More</a>
<a href="/en-US/otherclient/CANDIDATEPORTAL/jobs/1">elsewhere</a><a href="/en-US/rockyview/CANDIDATEPORTAL/jobs/4107/apply">x</a></html>"""
PAGE2 = '<html><a href="https://jobs.dayforcehcm.com/en-US/rockyview/CANDIDATEPORTAL/jobs/4103">Read more about Clerk, Req# 5</a></html>'


def job_page(pid, req, title):
    job = {"jobPostingId": pid, "jobReqId": req, "jobTitle": title, "postingStartTimestampUTC": "2026-12-18T06:00:00+00:00",
           "postingExpiryTimestampUTC": "2027-01-05T06:59:00+00:00",
           "jobPostingContent": {"jobDescriptionHeader": "<p>We value our staff.</p>",
                                 "jobDescription": f"<p>{title} duties.</p>", "jobDescriptionFooter": ""},
           "postingLocations": [{"cityName": "Rocky View County", "stateCode": "AB", "formattedAddress": "County Hall"}],
           "jobPostingAttributes": [{"name": "PayType", "value": "Salary"}, {"name": "HiringMinRate", "value": 196595}]}
    data = {"props": {"pageProps": {"dehydratedState": {"queries": [
        {"queryKey": ["site-info", {}], "state": {"data": {}}}, {"queryKey": ["jobs", {}, {"id": str(pid)}], "state": {"data": job}}]}}}}
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></html>'


class Dayforce(unittest.TestCase):
    def test_registered(self):
        self.assertIs(ADAPTERS["dayforce"], dayforce)

    def test_list_takes_this_boards_job_pages_only(self):
        rows = dayforce.parse_list([PAGE1, PAGE2], LIST_URL)
        self.assertEqual([(r["job_id"], r["title"]) for r in rows],
                         [("4107", "Executive Director, Corporate Services"), ("4103", "Clerk")])

    def test_canada_only(self):
        page = job_page(4107, 469, "Engineer")
        town = {"cityName": "Brisbane", "stateCode": "QLD", "isoCountryCode": "AU"}
        both = page.replace('"postingLocations": [', '"postingLocations": [' + json.dumps(town) + ", ")
        self.assertEqual(dayforce.parse_job_page(both)["location"], "Brisbane, QLD; Rocky View County, AB")
        self.assertEqual(dayforce.parse_job_page(both, True)["location"], "Rocky View County, AB")
        for change in ('"formattedAddress": "x", "isoCountryCode": "US"', '"formattedAddress": "Rocky Mountains", "stateCode": "", "cityName": ""'):
            abroad = page.replace('"formattedAddress": "County Hall"', change)
            abroad = abroad if "isoCountryCode" in change else abroad.replace('"stateCode": "AB"', '"stateCode": null')
            self.assertNotEqual(abroad, page)
            self.assertTrue(dayforce.parse_job_page(abroad))
            with self.assertRaises(dayforce.listed_jobs.Elsewhere):
                dayforce.parse_job_page(abroad, True)

    def test_job_page(self):
        j = dayforce.parse_job_page(job_page(4107, 469, "Executive Director"))
        self.assertEqual((j["source_job_id"], j["title"], j["location"], j["posted_date"], j["closing_date"]),
                         ("469", "Executive Director", "Rocky View County, AB", "2026-12-18", "2027-01-05"))
        self.assertEqual(j["salary_text"], "$196,595.00 (Salary)")
        self.assertIn("We value our staff.\nExecutive Director duties.", j["text"])
        with self.assertRaises(dayforce.ParseError):
            dayforce.parse_job_page("<html>no data</html>")

    def test_fetch_source(self):
        asked = []

        def render(url, **kw):
            self.assertEqual((url, kw["next_button"]), (LIST_URL, dayforce.NEXT_BUTTON))
            return [PAGE1, PAGE2]

        def get(url, **kw):
            asked.append(url)
            pid = int(url.rsplit("/", 1)[1])
            return Fetched(url, url, 200, "text/html", job_page(pid, pid, f"Job {pid}").encode(), "s", "2026-12-21T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = dayforce.fetch_source(SRC, tmp, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None, render=render)
            self.assertEqual(r.status, "ok", r.message)
            saved = json.loads((Path(tmp) / "raw" / "rockyview" / "postings.json").read_text())["postings"]
        self.assertEqual(len(saved), 2)
        self.assertTrue(all(p["document_text"] for p in saved))
        self.assertEqual(len(asked), 2)

    def test_no_browser_changes_nothing(self):
        def render(url, **kw):
            raise FetchError(f"{url}: the browser reader is not installed")
        with tempfile.TemporaryDirectory() as tmp:
            r = dayforce.fetch_source(SRC, tmp, robots_fn=lambda u: True, render=render)
            self.assertEqual(r.status, "fetch_failed")
            self.assertFalse((Path(tmp) / "raw" / "rockyview").exists())

    def test_robots_refusal_opens_no_browser(self):
        def render(url, **kw):
            raise AssertionError("browser opened")
        with tempfile.TemporaryDirectory() as tmp:
            r = dayforce.fetch_source(SRC, tmp, robots_fn=lambda u: False, render=render)
        self.assertEqual(r.status, "blocked_by_robots")

    def test_browser_helper_reports_a_missing_library_as_a_fetch_error(self):
        if browser.available():
            self.skipTest("Playwright is installed here")
        with self.assertRaises(FetchError):
            browser.pages("https://example.com", wait_for="a")


if __name__ == "__main__":
    unittest.main()
