"""pipeline/sources/phenom.py: Phenom sitemap + job pages, Canada only (RBC, Air Canada)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched, on_the_wire
from pipeline.sources import ADAPTERS, phenom

BASE = "https://jobs.example-bank.com"
SRC = {"id": "bank", "company": "Example Bank", "adapter": "phenom", "url": BASE + "/ca/en",
       "sitemap_url": BASE + "/ca/en/sitemap_index.xml", "official_domain": "example-bank.com", "refresh_hours": 168}
INDEX = f"""<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<sitemap><loc>{BASE}/ca/en/sitemap1.xml</loc></sitemap><sitemap><loc>https://evil.example.com/s.xml</loc></sitemap>
</sitemapindex>"""
SITEMAP = f"""<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>{BASE}/ca/en</loc></url>
<url><loc>{BASE}/ca/en/job/BANKR1EXTERNALENCA/Mortgage-Specialist</loc><lastmod>2026-12-20</lastmod></url>
<url><loc>{BASE}/ca/en/job/BANKR2EXTERNALENCA/Analyst-New-York</loc><lastmod>2026-12-20</lastmod></url>
<url><loc>{BASE}/ca/en/job/BANKR3EXTERNALENCA/Developer</loc><lastmod>2026-12-20</lastmod></url>
</urlset>"""


def page(job_id, title, country, more=()):
    job = {"jobId": job_id, "title": title, "description": f"<p>{title} duties.</p>", "country": country,
           "location": f"Somewhere, {country}", "multi_location": [{"country": c} for c in (country, *more)]}
    return f"<html><script>phApp.ddo = {json.dumps({'jobDetail': {'data': {'job': job}}})};</script></html>"


PAGES = {
    SRC["sitemap_url"]: INDEX, BASE + "/ca/en/sitemap1.xml": SITEMAP,
    BASE + "/ca/en/job/BANKR1EXTERNALENCA/Mortgage-Specialist": page("R1", "Mortgage Specialist", "Canada"),
    BASE + "/ca/en/job/BANKR2EXTERNALENCA/Analyst-New-York": page("R2", "Analyst", "United States of America"),
    BASE + "/ca/en/job/BANKR3EXTERNALENCA/Developer": page("R3", "Developer", "United States of America", ["CANADA"]),
}


class Phenom(unittest.TestCase):
    def setUp(self):
        self.asked = []

    def get(self, url, **kw):
        self.asked.append(url)
        if url not in PAGES:
            raise AssertionError("unexpected request " + url)
        return Fetched(url, url, 200, "text/html", PAGES[url].encode(), "sha", "2026-12-21T00:00:00+00:00")

    def run_once(self, tmp):
        return phenom.fetch_source(SRC, tmp, fetch_fn=self.get, robots_fn=lambda u: True, sleep=lambda s: None)

    def test_registered(self):
        self.assertIs(ADAPTERS["phenom"], phenom)

    def test_sitemap(self):
        kind, items = phenom.parse_sitemap(SITEMAP)
        self.assertEqual(kind, "jobs")
        self.assertEqual([(i[1], i[2]) for i in items], [("BANKR1EXTERNALENCA", "Mortgage Specialist"),
                                                         ("BANKR2EXTERNALENCA", "Analyst New York"),
                                                         ("BANKR3EXTERNALENCA", "Developer")])
        self.assertEqual(phenom.parse_sitemap(INDEX)[0], "index")

    def test_worldwide_addresses(self):                                        # Cisco, Winners' owner TJX, Roche
        self.assertEqual(phenom.parse_sitemap(SITEMAP.replace("/ca/en/job/", "/global/en/job/"))[1][0][1], "BANKR1EXTERNALENCA")

    def test_accented_addresses_can_be_asked_for(self):                        # Circle K, Bird Construction
        self.assertEqual(on_the_wire(BASE + "/ca/en/job/7/Pr\u00e9pos\u00e9%28e%29?a=b"),
                         BASE + "/ca/en/job/7/Pr%C3%A9pos%C3%A9%28e%29?a=b")
        self.assertEqual(on_the_wire(BASE + "/x?a=b%20c|d"), BASE + "/x?a=b%20c|d")      # others go out as they always did

    def test_only_jobs_in_canada_are_kept_and_others_are_not_read_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = self.run_once(tmp)
            self.assertEqual(r.status, "ok", r.message)
            saved = json.loads((Path(tmp) / "raw" / "bank" / "postings.json").read_text())
            self.assertEqual(sorted(p["title"] for p in saved["postings"]), ["Developer", "Mortgage Specialist"])
            self.assertIn("Mortgage Specialist duties.", saved["postings"][0]["document_text"] + saved["postings"][1]["document_text"])
            self.assertNotIn("https://evil.example.com/s.xml", self.asked)          # never another site's sitemap
            self.asked.clear()
            self.run_once(tmp)                    # nothing changed: the US-only job is skipped without asking again
            self.assertNotIn(BASE + "/ca/en/job/BANKR2EXTERNALENCA/Analyst-New-York", self.asked)
            again = json.loads((Path(tmp) / "raw" / "bank" / "postings.json").read_text())
            self.assertEqual(len(again["postings"]), 2)

    def test_a_job_not_read_yet_is_not_shown(self):
        with tempfile.TemporaryDirectory() as tmp:
            phenom.fetch_source({**SRC, "max_pages_per_run": 1}, tmp, fetch_fn=self.get, robots_fn=lambda u: True,
                                sleep=lambda s: None)
            saved = json.loads((Path(tmp) / "raw" / "bank" / "postings.json").read_text())
            self.assertTrue(all(p["document_text"] for p in saved["postings"]))
            self.assertLessEqual(len(saved["postings"]), 1)

    def test_countries_can_be_chosen(self):
        self.assertTrue(phenom.in_countries(["CANADA"], ["Canada"]))
        self.assertFalse(phenom.in_countries(["India"], ["Canada"]))


if __name__ == "__main__":
    unittest.main()
