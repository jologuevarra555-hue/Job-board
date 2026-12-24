"""The WordPress plugin "WP Job Manager" (feed and job page of Sherbourne Health, 2026-12-24, trimmed), and the titles of
documents and accordions that name no job by themselves."""
import json
import unittest

from pipeline.sources import one_page, pdf_list, wp_job_feed
from tests.test_nonprofit_readers import run

SITE = {"id": "sherbourne", "company": "Sherbourne Health", "url": "https://sherbourne.on.ca/careers/", "skip_talent_pools": True}
FEED = "https://sherbourne.on.ca/?feed=job_feed&posts_per_page=100"


def item(slug, title, company=""):
    return (f"<item><title>{title}</title><link>https://sherbourne.on.ca/job/{slug}/</link><pubDate>Tue, 22 Dec 2026 22:14:34 +0000</pubDate>"
            f"<job_listing:location><![CDATA[Toronto, Ontario]]></job_listing:location>"
            f"<job_listing:company><![CDATA[{company}]]></job_listing:company></item>")


def feed(*items):
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:job_listing="https://sherbourne.on.ca"><channel><title>Sherbourne</title>'
            + "".join(items) + "</channel></rss>")


def job_page(title):
    data = {"@context": "http://schema.org/", "@type": "JobPosting", "datePosted": "2026-12-22T22:14:34+00:00", "title": title,
            "validThrough": "2027-01-10T23:59:59-05:00", "description": "<p>" + "Works with clients of the clinic. " * 20 + "</p>",
            "identifier": {"@type": "PropertyValue", "value": "https://sherbourne.on.ca/?post_type=job_listing&p=7712"},
            "jobLocation": {"@type": "Place", "address": "Toronto, Ontario"}}
    return f'<html><h1>{title}</h1><script type="application/ld+json">{json.dumps(data)}</script></html>'


class WpJobFeed(unittest.TestCase):
    def test_jobs_come_from_the_feed_and_texts_from_the_pages(self):
        r, saved, asked = run(wp_job_feed, SITE, {
            FEED: feed(item("nurse", "Registered Nurse &#8211; Part Time"), item("pool", "Open Talent Pool")),
            "https://sherbourne.on.ca/job/nurse/": job_page("Registered Nurse &#8211; Part Time")})
        self.assertEqual((r.status, len(saved)), ("ok", 1))
        self.assertEqual(asked, [FEED, "https://sherbourne.on.ca/job/nurse/"])
        self.assertEqual(saved[0]["title"], "Registered Nurse – Part Time")
        st = saved[0]["structured"]
        self.assertEqual((st["location"], st["posted_date"], st["closing_date"]), ("Toronto, Ontario", "2026-12-22", "2027-01-10"))
        self.assertIn("Works with clients", saved[0]["document_text"])

    def test_a_board_of_several_employers_is_refused(self):
        r, saved, _ = run(wp_job_feed, SITE, {FEED: feed(item("a", "Clinician", "Strides Toronto"), item("b", "Therapist", "Family Services"))})
        self.assertEqual((r.status, saved), ("parse_failed", []))
        self.assertIn("job board", r.message)

    def test_one_employer_under_its_own_name_is_fine(self):
        self.assertEqual(len(wp_job_feed.parse_feed(feed(item("a", "Cook", "Sherbourne Health"), item("b", "Nurse", "Sherbourne  health")).encode(), SITE)), 2)

    def test_an_empty_feed_says_that_nothing_is_open(self):
        self.assertEqual(run(wp_job_feed, SITE, {FEED: feed()})[0].status, "no_postings_found")

    def test_something_else_at_the_address_is_an_error(self):
        for page in ("<html><p>Not found</p></html>", "<rss", "<!DOCTYPE rss [<!ENTITY a 'b'>]><rss><channel/></rss>"):
            self.assertEqual(run(wp_job_feed, SITE, {FEED: page})[0].status, "parse_failed", page)
        self.assertEqual(run(wp_job_feed, SITE, {FEED: 403})[0].status, "fetch_failed")


class Titles(unittest.TestCase):
    def rows(self, html, **more):
        return [r["title"] for r in pdf_list.parse_listing(html, "https://x.org/careers", {"id": "x", **more})]

    def test_a_document_may_name_the_job_better_than_its_button(self):
        page = ("<h2>Available Opportunities</h2><a href='/a/2026-Overnight-Warming-Centre-Cleaner.pdf'>How to Apply</a>"
                "<a href='/s/Development-Officer-Job-Description.pdf'>View Job Description</a>"
                "<a href='/s/Job-Posting-OG-Tutor.docx.pdf'>Open roles</a>")
        self.assertEqual(self.rows(page, title_from="file"), ["Overnight Warming Centre Cleaner", "Development Officer", "OG Tutor"])
        self.assertEqual(self.rows(page, title_from="document"), [None, None, None])

    def test_words_an_employer_puts_around_every_title(self):
        page = ("<a href='/a.pdf'>Competition 26-80 – Community Support Worker</a><a href='/b.pdf'>Competition 26-79 – Cook arrow_forward_ios</a>")
        self.assertEqual(self.rows(page, title_prefix=r"Competition \d+-\d+\s*–\s*", title_suffix=r"\s*arrow_forward_ios"), ["Community Support Worker", "Cook"])

    def test_words_and_numbers_that_are_not_the_title(self):
        self.assertEqual(self.rows("<h3>Legacy Giving Advisor</h3><a href='/a.pdf'>Read the complete role description in this PDF!</a>"),
                         ["Legacy Giving Advisor"])
        self.assertEqual(self.rows("<h3>Nursing</h3><a href='/a.pdf'>26-19 Licensed Practical Nurse (Casual)</a>"), ["Licensed Practical Nurse (Casual)"])
        self.assertEqual(self.rows("<h3>Support</h3><a href='/a.pdf'>24-7 Support Worker</a>"), ["24-7 Support Worker"])
        self.assertEqual(self.rows("<a href='/a.pdf'>2026-264R Residential Care Worker</a><a href='/b.pdf'>26-14 Cook</a>"),
                         ["Residential Care Worker", "Cook"])

    def test_a_drawn_arrow_is_not_part_of_the_title(self):
        source = {"id": "x", "job_selector": "li", "title_selector": "h3"}
        page = f"<li><h3><button>Regional Educator <svg><title>Accordion toggle open button</title></svg></button></h3><p>{'Teaches families. ' * 20}</p></li>"
        self.assertEqual(one_page.parse_page(page, "https://x.org/careers", source)[0]["title"], "Regional Educator")

    def test_a_page_without_text_is_called_a_robot_check(self):
        with self.assertRaisesRegex(one_page.ParseError, "robot check"):
            one_page.parse_page("<title>One moment, please...</title><p>Loader</p>", "https://x.org/careers", {"id": "x", "job_selector": "li"})
        with self.assertRaisesRegex(one_page.ParseError, "layout may have changed$"):
            one_page.parse_page(f"<p>{'Welcome to our careers page. ' * 20}</p>", "https://x.org/careers", {"id": "x", "job_selector": "li"})


if __name__ == "__main__":
    unittest.main()
