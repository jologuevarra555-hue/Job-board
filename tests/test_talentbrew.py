"""TalentBrew careers sites (IKEA, Ford, L'Oréal). The fixtures are shortened copies of IKEA's real sitemap and one of its
real job pages, 2026-12-22."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import FetchError, Fetched
from pipeline.sources import schema_jobs, talentbrew as T

FIX = Path(__file__).parent / "fixtures"
SITEMAP = (FIX / "talentbrew_sitemap.xml").read_bytes()
ULM = (FIX / "talentbrew_job.html").read_text(encoding="utf-8")
SOURCE = {"id": "ikea", "company": "IKEA Canada", "url": "https://jobs.ikea.com/en", "sitemap_url": "https://jobs.ikea.com/en/sitemap.xml"}


def page(town="Toronto", region="Ontario", country="Canada", more=()):
    j = schema_jobs.find_postings(ULM)[0]
    place = lambda t, r, c: {"@type": "Place", "address": {"addressLocality": t, "addressRegion": r, "addressCountry": c}}   # noqa: E731
    j["jobLocation"] = [place(town, region, country)] + [place(*x) for x in more]
    return f'<script type="application/ld+json">{json.dumps(j)}</script>'.encode()


class TalentBrew(unittest.TestCase):
    def run_it(self, answer, times=1, robots=lambda u: True, **more):
        with tempfile.TemporaryDirectory() as tmp:
            for _ in range(times):
                opened = []

                def fetch(url, **k):
                    opened.append(url)
                    return Fetched(url, url, 200, "text/html", answer(url), "sha", "2026-12-22T05:30:00+00:00")
                r = T.fetch_source({**SOURCE, **more}, tmp, fetch_fn=fetch, robots_fn=robots, sleep=lambda s: None)
            file = Path(tmp) / "raw" / "ikea" / "postings.json"
            return r, json.loads(file.read_text(encoding="utf-8")) if file.exists() else None, opened

    def test_canadian_towns_and_their_jobs(self):
        pages, _ = schema_jobs.parse_sitemap(SITEMAP.decode("utf-8"))
        self.assertEqual(T.towns(pages), {"canada", "quebec", "ontario", "quebec-city", "toronto"})
        rows = T.job_rows(pages, SOURCE["url"])
        self.assertEqual([r["job_id"] for r in rows], ["104744404688", "104914366048"])        # Ulm is not opened
        self.assertEqual(rows[0]["title"], "food service team member ikea downtown toronto")

    def test_names_with_a_province_inside(self):
        base = "https://x.example/en/location/%s-jobs/1/6251999-%s"
        pages = [(base % ("moose-jaw-saskatchewan-canada", "1-2/4"), None), (base % ("st-johns-newfoundland-and-labrador-canada", "1-2/4"), None),
                 (base % ("new-brunswick-canada", "1/3"), None), ("https://x.example/en/location/ontario-california-united-states-jobs/1/6252001-5/4", None)]
        self.assertEqual(T.towns(pages), {"canada", "moose-jaw", "st-johns", "new-brunswick"})

    def test_a_site_in_french_only(self):                                 # jobs.unifirst.ca, 2026-12-24
        base = "https://jobs.unifirst.ca/"
        pages = [(base + "lieu/offresdemploi-kelowna-colombie-britannique-canada/22524/6251999-5909050-5990579/4", None),
                 (base + "lieu/offresdemploi-louisville-kentucky-etats-unis/22524/6252001-6254925-4299276/4", None),
                 (base + "emploi/kelowna/production-generale-unifirst-canada/22524/104984982960", None),
                 (base + "emploi/louisville/production-team-partner-unifirst/22524/104971154720", None)]
        self.assertEqual(T.towns(pages), {"canada", "kelowna"})
        self.assertEqual([r["job_id"] for r in T.job_rows(pages, base)], ["104984982960"])

    def test_saves_jobs_in_canada(self):
        r, saved, opened = self.run_it(lambda u: SITEMAP if "sitemap" in u else page(more=[("Ulm", "Baden", "Germany"), ("Vaughan", "Ontario", "CA")]))
        self.assertEqual((r.status, len(saved["postings"]), len(opened)), ("ok", 2, 3))
        self.assertEqual(saved["postings"][0]["structured"]["location"], "Toronto, Ontario; Vaughan, Ontario")
        self.assertTrue(saved["postings"][0]["document_text"])

    def test_a_town_abroad_with_the_same_name_is_read_once(self):
        r, saved, opened = self.run_it(lambda u: SITEMAP if "sitemap" in u else page("Toronto", "Ohio", "United States"), times=2)
        self.assertEqual((saved["postings"], opened), ([], [SOURCE["sitemap_url"]]))

    def test_refusals_and_changes(self):
        def no(url):
            raise FetchError(f"{url}: HTTP 403")
        self.assertEqual(self.run_it(no)[0].status, "fetch_failed")
        self.assertEqual(self.run_it(no, robots=lambda u: False)[0].status, "blocked_by_robots")
        self.assertEqual(self.run_it(lambda u: SITEMAP.replace(b"/job/", b"/other/"))[0].status, "parse_failed")
        self.assertEqual(self.run_it(lambda u: SITEMAP.replace(b"6251999", b"999"))[0].status, "no_postings_found")


if __name__ == "__main__":
    unittest.main()
