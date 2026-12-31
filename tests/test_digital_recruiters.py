"""DigitalRecruiters job sites (pipeline/sources/digital_recruiters.py). The answers are shortened copies of Moment Factory's of
2026-12-25."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import FetchError, Fetched
from pipeline.sources import digital_recruiters as dr

SITE = "https://jobs.momentfactory.com/en"
SRC = {"id": "momentfactory", "company": "Moment Factory", "adapter": "digital_recruiters", "url": f"{SITE}/annonces", "locale": "en_GB",
       "official_domain": "momentfactory.com", "found_on": "https://momentfactory.com/jobs"}
LIST = "https://api.digitalrecruiters.com/public/v1/careers-site/job-ads?domainName=jobs.momentfactory.com&limit=20&page={}&locale=en_GB"
BUYER, PARIS, PLANT = "4746771-buyer-h2v-4h8-montreal", "4719251-chef-de-projet-paris", "4749139-responsable-uap-hf-37400-amboise"


def item(slug, title, place):
    return {"id": slug[:7] + "-97076835", "job_ad_id": int(slug[:7]), "title": title, "contract": "Permanent contract", "location": place,
            "url": slug, "is_external": False}


def job(title, town, region, country):
    data = {"@context": "https://schema.org", "@type": "JobPosting", "datePosted": "2026-12-21", "employmentType": ["FULL_TIME"], "title": title,
            "description": "<div>" + "You buy lamps and projectors for the shows. " * 10 + "</div>",
            "baseSalary": {"@type": "MonetaryAmount", "currency": "EUR", "value": {"@type": "QuantitativeValue", "minValue": None, "maxValue": None}},
            "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": town, "addressRegion": region,
                                                          "addressCountry": country}}}
    return f'<html><script type="application/ld+json">{json.dumps(data)}</script></html>'


PAGES = {LIST.format(1): {"count": 3, "items": [item(BUYER, "Buyer", "Montréal"), item(PARIS, "Chef de projet", "Paris")]},
         LIST.format(2): {"count": 3, "items": [item(PLANT, "Responsable UAP", "Amboise")]},
         f"{SITE}/annonce/{BUYER}": job("Buyer", "Montréal", "Québec", "Canada"),
         f"{SITE}/annonce/{PARIS}": job("Chef de projet", "Paris", "Île-de-France", "France")}


def run(pages):
    asked = []

    def fetch(url, expect=None, payload=None):
        asked.append(url)
        if (payload is None) == ("/job-ads?" in url):            # the list only answers a POST, a job page only a GET
            raise FetchError(f"{url}: HTTP 405", status=405)
        got = pages.get(url, 404)
        if isinstance(got, int):
            raise FetchError(f"{url}: HTTP {got}", status=got)
        body = got if isinstance(got, str) else json.dumps(got)
        return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-25T00:00:00Z")

    with tempfile.TemporaryDirectory() as out:
        r = dr.fetch_source(SRC, out, fetch_fn=fetch, post_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
        file = Path(out) / "raw" / "momentfactory" / "postings.json"
        return r, json.loads(file.read_text(encoding="utf-8"))["postings"] if file.exists() else [], asked


class DigitalRecruiters(unittest.TestCase):
    def test_all_pages_are_read_and_jobs_abroad_are_left_off(self):
        r, saved, asked = run(PAGES)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(asked, list(PAGES))                     # the address with a French postcode is not opened
        self.assertEqual([(p["canonical_url"], p["structured"]["location"]) for p in saved], [(f"{SITE}/annonce/{BUYER}", "Montréal, Québec")])
        self.assertIn("lamps and projectors", saved[0]["document_text"])
        self.assertEqual(saved[0]["structured"]["posted_date"], "2026-12-21")
        self.assertIsNone(saved[0]["structured"].get("salary_text"))

    def test_a_list_that_cannot_be_read_in_full_changes_nothing(self):
        self.assertEqual(run({**PAGES, LIST.format(2): 403})[0].status, "fetch_failed")
        self.assertEqual(run({**PAGES, LIST.format(2): {"count": 3, "items": []}})[0].status, "parse_failed")
        self.assertEqual(run({LIST.format(1): "<title>Just a moment...</title>"})[0].status, "parse_failed")
        self.assertEqual(run({LIST.format(1): {"count": 0, "items": []}})[0].status, "no_postings_found")


if __name__ == "__main__":
    unittest.main()
