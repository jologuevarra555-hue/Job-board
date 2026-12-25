"""Hospitals. eRecruit (Lakeridge Health, Niagara Health, Thunder Bay Regional): its feed and job page of 2026-12-25, shortened."""
import unittest

from pipeline.sources import erecruit, jobvite
from tests.test_nonprofit_readers import run

SITE = {"id": "lakeridge", "company": "Lakeridge Health", "url": "https://careers.lakeridgehealth.on.ca/erecruit/",
        "towns": {"Oshawa": "Oshawa, ON", "Ajax": "Ajax, ON", "Whitby": "Whitby, ON"}}
BASE = SITE["url"]


def entry(number, title, day="Wed, 23 Dec 2026 09:12:56 GMT"):
    return (f"<h1>{title}      </h1><description><p style='font: 11pt'>Job Title: {title}<br>a line that was never closed <description> "
            f"</description><link>https://careers.lakeridgehealth.on.ca/VacancyDetail.aspx?VacancyUID={number}   </link><pubDate>{day} </pubDate>")


def feed(*entries):
    return ('<?xml version="1.0" encoding="Windows-1252"?><rss version="2.0"><channel><item><item /></item></channel></rss><main><div id="pnlRSS">'
            "<title>Lakeridge Health Careers</title><description>RSS Description </description><link>https://careers.lakeridgehealth.on.ca </link>"
            "<ttl>60 </ttl>" + "".join(entries) + "</div></main>")


def page(title="Pharmacy Technician", closing="1/7/2027", place="Lakeridge Health Oshawa &amp; Whitby"):
    at = "ctl00_cphContent_fvVacancyDetail_"
    return (f'<html><body><span id="ctl00_lblTotalOpenVacancies">Total open vacancies available: 91</span>'
            f'<span id="{at}lblJobtitle">Job Title:</span><span id="{at}lbldbJobTitle">{title}</span>'
            f'<span id="{at}lbldbPublishDate">12/23/2026</span><span id="{at}lbldbClosingdate">{closing}</span>'
            f'<span id="{at}lbldbFuncDisc">Pharmacy</span><span id="{at}lbldbJobDetails"><style>p {{color: red}}</style>OPSEU<br>Job Title: {title}'
            f'<br>Status: Temporary Part Time<br>Location: {place}<br>Wage Schedule: $34.040 - $39.240 per hour<br>'
            + "Prepares medicines for the patients of the hospital. " * 12 + "</span></body></html>")


class ERecruit(unittest.TestCase):
    def test_the_feed_names_the_jobs_and_each_page_gives_the_rest(self):
        r, saved, asked = run(erecruit, SITE, {BASE + "RSS.aspx": feed(entry("000000054896", "Pharmacy Technician")),
                                               BASE + "VacancyDetail.aspx?VacancyUID=000000054896": page()})
        self.assertEqual((r.status, len(saved)), ("ok", 1))
        self.assertEqual(asked, [BASE + "RSS.aspx", BASE + "VacancyDetail.aspx?VacancyUID=000000054896"])
        st = saved[0]["structured"]
        self.assertEqual((saved[0]["title"], st["location"], st["posted_date"], st["closing_date"], st["department"], st["employment_status"]),
                         ("Pharmacy Technician", "Oshawa, ON; Whitby, ON", "2026-12-23", "2027-01-07", "Pharmacy", "Temporary Part Time"))
        self.assertIn("$34.040 - $39.240 per hour", st["salary_text"])
        self.assertIn("Prepares medicines", saved[0]["document_text"])
        self.assertNotIn("color: red", saved[0]["document_text"])

    def test_dates_and_places_that_are_not_given(self):
        job = erecruit.parse_job(page(closing="None specified", place="Multi-Site"), SITE["towns"])
        self.assertEqual((job["closing_date"], job["location"]), (None, None))
        self.assertEqual(erecruit.parse_job(page(closing="2027-01-01"))["closing_date"], "2027-01-01")

    def test_an_empty_feed_is_not_an_error_but_something_else_is(self):
        self.assertEqual(run(erecruit, SITE, {BASE + "RSS.aspx": feed()})[0].status, "no_postings_found")
        self.assertEqual(run(erecruit, SITE, {BASE + "RSS.aspx": "<html><p>Sign in</p></html>"})[0].status, "parse_failed")
        self.assertEqual(run(erecruit, SITE, {BASE + "RSS.aspx": 403})[0].status, "fetch_failed")

    def test_a_job_without_a_title_stops_the_reading(self):
        broken = feed(entry("1", "Cook")).replace("<h1>Cook      </h1>", "")
        self.assertEqual(run(erecruit, SITE, {BASE + "RSS.aspx": broken})[0].status, "parse_failed")


class TheRoyal(unittest.TestCase):
    def test_a_list_shown_inside_the_hospitals_own_website(self):
        """Without "?nl=1&fr=false" Jobvite sends the reader to theroyal.ca, whose page holds only an empty frame."""
        at, more = "https://jobs.jobvite.com/theroyal", "?nl=1&fr=false"
        r, saved, asked = run(jobvite, {"id": "theroyal", "company": "The Royal", "url": at + "/jobs", "list_path": "/jobs" + more, "page_query": more}, {
            at + "/jobs" + more: '<div class="jv-job-list"><table><tr><td><a href="/theroyal/job/o34gBfwI">Laboratory Assistant</a></td>'
                                 '<td>Brockville, Ontario</td></tr></table></div>',
            at + "/job/o34gBfwI" + more: '<h2 class="jv-header">Laboratory Assistant</h2><div class="jv-job-detail-description">'
                                         + "Takes samples and keeps the laboratory in order. " * 10 + "</div>"})
        self.assertEqual((r.status, len(saved)), ("ok", 1))
        self.assertEqual(saved[0]["posting_url"], at + "/job/o34gBfwI")            # what visitors open: the hospital's own page
        self.assertIn("Takes samples", saved[0]["document_text"])


if __name__ == "__main__":
    unittest.main()
