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

    def test_a_job_open_here_and_abroad_names_its_places_here(self):
        towns = [{"country": "United States of America", "cityStateCountry": "Chicago, Illinois, United States of America"},
                 {"country": "Canada", "cityStateCountry": "Toronto, Ontario, Canada"}, {"country": "Canada", "location": "Montreal"}]
        def html(country):
            return f"<script>phApp.ddo = {json.dumps({'jobDetail': {'data': {'job': {'country': country, 'multi_location': towns}}}})};</script>"
        self.assertEqual(phenom.places_here(html("United States of America"), ["Canada"]), "Toronto, Ontario, Canada; Montreal")
        self.assertIsNone(phenom.places_here(html("Canada"), ["Canada"]))          # its own first place stays
        self.assertIsNone(phenom.places_here("<html></html>", ["Canada"]))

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

    def test_spaces_in_an_address(self):                                       # Circle K: "...-clientèle -ACT", also hidden ones
        for space, sent in ((" ", "%20"), ("\u00a0", "%C2%A0")):
            page = f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{BASE}/ca/en/job/R6/Commis{space}-ACT</loc></url></urlset>'
            (url, job_id, title, _), = phenom.parse_sitemap(page)[1]
            self.assertEqual((url, job_id, title), (f"{BASE}/ca/en/job/R6/Commis{sent}-ACT", "R6", "Commis ACT"))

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


def list_page(jobs, total):
    """A page of a site's own list: jobs are (jobId, title, country, more places)."""
    rows = [{"jobId": i, "jobSeqNo": f"SEQ{i}EXT", "title": t, "country": c, "cityStateCountry": f"Somewhere, {c}",
             "multi_location": [f"Somewhere, {x}" for x in (c, *more)]} for i, t, c, *more in jobs]
    found = {"totalHits": total, "hits": len(rows), "data": {"jobs": rows}}
    return f"<html><script>phApp.ddo = {json.dumps({'eagerLoadRefineSearch': found})};</script></html>"


class CanadaList(unittest.TestCase):
    """"search_url": the site's own list with its Country filter, for employers with thousands of jobs abroad."""
    SRC = {**SRC, "id": "crafts", "search_url": BASE + "/us/en/search-results"}

    def run_with(self, answer, robots=lambda u: True, source=None):
        asked = []

        def get(url, **kw):
            asked.append(url)
            return Fetched(url, url, 200, "text/html", answer(url).encode(), "sha", "2026-12-22T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = phenom.fetch_source(source or self.SRC, tmp, fetch_fn=get, robots_fn=robots, sleep=lambda s: None)
            f = Path(tmp) / "raw" / "crafts" / "postings.json"
            return r, json.loads(f.read_text())["postings"] if f.exists() else [], asked

    @staticmethod
    def job(url):
        return page(url.split("/job/")[1].split("/")[0], "Framer", "Canada")

    def test_all_pages_are_read_and_no_sitemap(self):
        def answer(url):
            if "/job/" in url:
                return self.job(url)
            start = int(url.split("from=")[1])
            return list_page([(f"R{n}", f"Framer {n}", "Canada") for n in range(start, min(start + 100, 130))], 130)
        r, saved, asked = self.run_with(answer)
        self.assertEqual((r.status, len(saved)), ("ok", 130))
        self.assertEqual(asked[:2], [f"{BASE}/us/en/search-results?qcountry=Canada&size=100&from={n}" for n in (0, 100)])
        self.assertEqual(asked[2], f"{BASE}/us/en/job/R0/Framer-0")
        self.assertFalse(any("sitemap" in u for u in asked))

    def test_a_lost_filter_is_noticed(self):
        r, saved, _ = self.run_with(lambda u: list_page([("R1", "Framer", "Canada"), ("R2", "Framer", "United States of America"),
                                                              ("R3", "Framer", "United States of America")], 2596))
        self.assertEqual((r.status, saved), ("parse_failed", []))
        self.assertIn("did not apply its Country filter", r.message)

        def second_page_lost(url):
            if "/job/" in url:
                return self.job(url)
            return list_page([(f"R{n}", "Framer", "Canada") for n in range(100)], 130) if url.endswith("from=0") \
                else list_page([("R500", "Framer", "United States of America")], 2596)
        r, saved, _ = self.run_with(second_page_lost)
        self.assertEqual((r.status, len(saved)), ("ok", 100))
        self.assertIn("nothing was marked", r.message)

    def test_a_job_in_several_countries_and_the_longer_number(self):
        def answer(url):
            return self.job(url) if "/job/" in url else list_page([("7", "Médecin (d/f/m)", "Poland", "Canada")], 1)
        r, saved, asked = self.run_with(answer, source={**self.SRC, "job_number": "jobSeqNo"})
        self.assertEqual((r.status, len(saved)), ("ok", 1))
        self.assertIn("/job/SEQ7EXT/M", asked[1])

    def test_one_stray_job_is_judged_by_its_own_page(self):
        def answer(url):
            if "/job/R2/" in url:
                return page("R2", "Buyer", "United States of America")
            return self.job(url) if "/job/" in url else list_page([("R1", "Framer", "Canada"), ("R2", "Buyer", "Nowhere"), ("R3", "Framer", "Canada")], 3)
        r, saved, _ = self.run_with(answer)
        self.assertEqual((r.status, sorted(p["source_job_id"] for p in saved if p["document_text"])), ("ok", ["R1", "R3"]))
        self.assertIn("1 jobs outside Canada left off", r.message)

    def test_empty_changed_or_refused(self):
        self.assertEqual(self.run_with(lambda u: list_page([], 0))[0].status, "no_postings_found")
        self.assertEqual(self.run_with(lambda u: "<html></html>")[0].status, "parse_failed")
        self.assertEqual(self.run_with(lambda u: "", robots=lambda u: False)[0].status, "blocked_by_robots")


if __name__ == "__main__":
    unittest.main()
