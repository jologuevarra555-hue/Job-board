"""Tests for pipeline/probe.py.

IMPORTANT: these use small SYNTHETIC snippets written to exercise the code's logic. They do NOT show what
recruitment.edmonton.ca really serves. Only running the probe against the real site can show that."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import probe
from pipeline.fetch import Fetched, FetchError

LD_PAGE = """<html><head><title>Clerk - City</title>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"JobPosting",
"title":"Clerk","datePosted":"2026-10-01","validThrough":"2026-10-30","identifier":{"value":"123"}}</script></head></html>"""

DDO_PAGE = """<script>phApp.ddo = {"eagerLoadRefineSearch":{"data":{"jobs":[
{"title":"Analyst {x}","jobId":"9","location":"Edmonton"},{"title":"Clerk","jobId":"10"}]}}}; var z = 1;</script>"""

SITEMAP = """<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://x.test/job/1/a</loc><lastmod>2026-01-01</lastmod></url>
<url><loc>https://x.test/job/2/b</loc><lastmod>2026-09-01</lastmod></url>
<url><loc>https://x.test/job/3/c</loc><lastmod>2026-05-01</lastmod></url>
<url><loc>https://x.test/about</loc></url></urlset>"""


def mk(url, body, ctype="text/html"):
    b = body.encode()
    return Fetched(url=url, final_url=url, status=200, content_type=ctype, body=b, sha256="x", fetched_at="t")


class AnalyzeTests(unittest.TestCase):
    def test_json_ld(self):
        a = probe.analyze_html(LD_PAGE)
        self.assertEqual(a["job_postings"], 1)
        self.assertEqual(a["job_posting_fields"]["title"], "Clerk")
        self.assertIn("validThrough", a["job_posting_fields"])

    def test_embedded_state_with_braces_in_strings(self):
        a = probe.analyze_html(DDO_PAGE)
        self.assertEqual(a["embedded_state_marker"], "phApp.ddo")
        self.assertEqual(a["embedded_job_lists"][0]["count"], 2)

    def test_nothing_found(self):
        a = probe.analyze_html("<html><title>Search</title><body>${job.title}</body></html>")
        self.assertEqual(a["job_postings"], 0)
        self.assertEqual(a["embedded_job_lists"], [])
        self.assertEqual(a["unfilled_placeholders"], 1)

    def test_no_longer_available_flag(self):
        self.assertTrue(probe.analyze_html("<p>This position is No Longer Available</p>")["says_no_longer_available"])

    def test_broken_json_ld_ignored(self):
        html = '<script type="application/ld+json">{oops</script>'
        self.assertEqual(probe.find_job_postings(html), [])

    def test_job_links_counted(self):
        a = probe.analyze_html('<a href="/job/12/clerk">x</a><a href="/job/12/clerk">y</a>')
        self.assertEqual(a["job_links"], 1)


class LinkPatternTests(unittest.TestCase):
    def test_other_link_shapes_are_counted(self):
        html = '<a href="/job/Calgary-Clerk/606971717/">x</a><a href="/job/Calgary-Clerk/606971717/?q=">y</a><a href="/about">z</a>'
        self.assertEqual(probe.analyze_html(html, "/job/")["job_links"], 2)
        self.assertEqual(probe.analyze_html(html, "/nothing/")["job_links"], 0)

    def test_extra_pages_are_fetched_with_politeness(self):
        asked = []

        def fetch(url):
            asked.append(url)
            return mk(url, "", "text/plain") if url.endswith("robots.txt") else mk(url, "<html></html>")

        with tempfile.TemporaryDirectory() as d:
            sleeps = []
            probe.probe("https://x.test", "/go/a/1/", "/job/", 1, d, extra_pages=["/go/a/1/25/?q="],
                        fetch_fn=fetch, robots_fn=lambda u: True, sleep=sleeps.append)
            self.assertIn("https://x.test/go/a/1/25/?q=", asked)
            self.assertTrue((Path(d) / "search-2.html").exists())
            self.assertEqual(len(sleeps), len(asked) - 1)


class SitemapTests(unittest.TestCase):
    def test_urlset_and_samples_newest_first(self):
        kind, rows = probe.parse_sitemap(SITEMAP)
        self.assertEqual(kind, "urlset")
        self.assertEqual(len(rows), 4)
        s = probe.pick_samples(rows, "/job/", 2)
        self.assertEqual([u for u, _ in s], ["https://x.test/job/2/b", "https://x.test/job/3/c"])

    def test_index(self):
        xml = '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://x.test/s1.xml</loc></sitemap></sitemapindex>'
        self.assertEqual(probe.parse_sitemap(xml)[0], "index")


class ProbeRunTests(unittest.TestCase):
    def run_probe(self, fetch_fn, robots_fn=lambda u: True, samples=2):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sleeps = []
        return probe.probe("https://x.test", "/search-results", "/job/", samples, self.tmp.name,
                           fetch_fn=fetch_fn, robots_fn=robots_fn, sleep=self.sleeps.append)

    def test_full_run_and_politeness(self):
        asked = []

        def fetch(url):
            asked.append(url)
            if url.endswith("robots.txt"):
                return mk(url, "User-agent: *\nSitemap: https://x.test/sitemap.xml\n", "text/plain")
            if url.endswith("sitemap.xml"):
                return mk(url, SITEMAP, "application/xml")
            if "search-results" in url:
                return mk(url, DDO_PAGE)
            return mk(url, LD_PAGE)

        r = self.run_probe(fetch)
        self.assertEqual(r["sitemap_job_urls"], 3)
        self.assertEqual(len(asked), 5)                      # robots, sitemap, search, 2 jobs
        self.assertEqual(len(self.sleeps), 4)                # a pause before every request after the first
        self.assertFalse(any("/apply" in u or "jobcart" in u for u in asked))
        out = Path(self.tmp.name)
        self.assertTrue((out / "report.txt").exists())
        self.assertTrue((out / "job-1.html").exists())
        self.assertIn("standard JobPosting", (out / "report.txt").read_text())

    def test_failures_are_reported_not_fatal(self):
        def fetch(url):
            if url.endswith("robots.txt"):
                return mk(url, "", "text/plain")
            raise FetchError("HTTP 404", status=404)

        r = self.run_probe(fetch)
        self.assertTrue(all("error" in p for p in r["pages"][1:]))
        self.assertIn("Nothing readable", (Path(self.tmp.name) / "report.txt").read_text())

    def test_robots_block_means_no_request(self):
        asked = []

        def fetch(url):
            asked.append(url)
            if url.endswith("robots.txt"):
                return mk(url, "", "text/plain")
            return mk(url, SITEMAP, "application/xml")

        r = self.run_probe(fetch, robots_fn=lambda u: "search-results" not in u)
        self.assertFalse(any("search-results" in u for u in asked))
        self.assertIn("blocked by robots.txt", [p for p in r["pages"] if p["kind"] == "search"][0]["error"])

    def test_skip_words_never_requested(self):
        asked = []

        def fetch(url):
            asked.append(url)
            return mk(url, "", "text/plain")

        self.run_probe(fetch)
        r = probe.probe("https://x.test", "/jobcart", "/job/", 1, self.tmp.name, fetch_fn=fetch,
                        robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertFalse(any("jobcart" in u for u in asked))


if __name__ == "__main__":
    unittest.main()
