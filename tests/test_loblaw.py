"""Loblaw (schema_jobs): addresses with accents, and the pay and the store that are only shown on the page (2026-12-22)."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from pipeline import normalize, trust, validate
from pipeline.sources import schema_jobs
from pipeline.urls import ascii_url, canonical

ROOT = Path(__file__).resolve().parent.parent
SRC = next(s for s in json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))["sources"] if s["id"] == "loblaw")
SITE = "https://careers.loblaw.ca"
CASHIER = SITE + "/caissier-caissi%C3%A8re-temps-partiel-jour/job/R2000698162"
MECHANIC = SITE + "/310j-trailer-mechanic-technician/job/R2000706548"
PAY = "Hiring Range / Échelle salariale à l’embauche :<br/>$17.95 - $25.35 / 17,95$ - 25,35$ (per hour / de l’heure)"


def page(title, text, logo=""):
    data = {"@type": "JobPosting", "title": title, "description": f"<p>{text}</p>", "datePosted": "2026-11-15T18:33:06.38+00:00",
            "identifier": {"value": "R2"}, "employmentType": ["PART_TIME"],
            "jobLocation": [{"address": {"addressLocality": "Goderich", "addressRegion": "ON", "addressCountry": "CA"}}]}
    return (f'<script type="application/ld+json">{json.dumps(data)}</script><header class="job-header">'
            f'<span>Retail</span><h1>{title}</h1>{logo}</header><img alt="Joe Fresh" src="/footer.png">')


class Loblaw(unittest.TestCase):
    def setUp(self):
        self.pages = {
            SITE + "/sitemap.xml": f"<sitemapindex><sitemap><loc>{SITE}/sitemap-1-en.xml</loc></sitemap>"
                                   f"<sitemap><loc>{SITE}/sitemap-content.xml</loc></sitemap></sitemapindex>",
            SITE + "/sitemap-1-en.xml": f"<urlset><url><loc>{SITE}/caissier-caissière-temps-partiel-jour/job/R2000698162</loc>"
                                        f"<lastmod>2026-10-23</lastmod></url><url><loc>{MECHANIC}</loc></url></urlset>",
            SITE + "/sitemap-content.xml": f"<urlset><url><loc>{SITE}/retail/</loc></url></urlset>",
            CASHIER: page("Caissier", "Serving our customers.<br/>" + PAY, '<img alt="Nofrills" src="/n.png">'),
            MECHANIC: page("310J Mechanic", "A $1,000 signing bonus is paid after 3 months.")}
        self.asked = []

    def run_once(self):
        def fetch(url, **kw):
            url.encode("ascii")                    # what Python's own downloader insists on
            self.asked.append(url)
            return SimpleNamespace(body=self.pages[url].encode(), final_url=url, sha256="x", fetched_at="2026-12-22T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = schema_jobs.fetch_source(SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            f = Path(tmp) / "raw" / "loblaw" / "postings.json"
            return r, json.loads(f.read_text(encoding="utf-8"))

    def test_accents_pay_and_store(self):
        r, saved = self.run_once()
        self.assertEqual((r.status, self.asked[3:]), ("ok", [CASHIER, MECHANIC]))
        jobs = [normalize.build_job(p, SRC, saved) for p in saved["postings"]]
        self.assertEqual([(j["division"], j["salary_text"], j["location"]) for j in jobs],
                         [("No Frills", "$17.95 - $25.35 per hour", "Goderich, ON"), (None, None, "Goderich, ON")])
        self.assertEqual(trust.check_source(SRC), [])
        for j in jobs:
            self.assertEqual(validate.validate_job(j), [])
            self.assertNotEqual(trust.check_job(j, SRC)[0], "hide")

    def test_a_job_abroad_is_not_shown_and_names_are_written_out(self):
        self.pages[MECHANIC] = self.pages[MECHANIC].replace("Goderich", "Oak Brook").replace('"ON"', '"IL"')
        self.pages[CASHIER] = self.pages[CASHIER].replace("Nofrills", "Your Ind Grocer")
        _, saved = self.run_once()
        self.assertEqual([(p["listed_now"], p["structured"]["department"]) for p in saved["postings"]],
                         [(True, "Your Independent Grocer"), (False, None)])
        for place, abroad in (("Oak Brook, IL; Toronto, ON", False), ("Toronto", False), (None, False), ("Reno, NV", True)):
            self.assertIs(schema_jobs._abroad(place), abroad)

    def test_addresses_without_accents_stay_as_they_are(self):
        for url in (MECHANIC, CASHIER, SITE + "/a%20b/job/R1?x=1&y=%2F"):
            self.assertEqual(ascii_url(url), url)
        self.assertEqual(canonical(ascii_url(SITE + "/épicerie/job/R1")), SITE + "/%C3%A9picerie/job/R1")


if __name__ == "__main__":
    unittest.main()
