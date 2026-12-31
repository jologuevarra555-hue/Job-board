"""schema_jobs "links_in_data": a list page that keeps its jobs as data and shows only the first few as links (RONA, 2026-12-29)."""
import unittest

from pipeline.fetch import Fetched
from pipeline.sources import own_pages, schema_jobs

SITE = {"id": "rona", "url": "https://jobs.example.ca/", "job_path": "/careers/",
        "links_in_data": r"&quot;(/careers/[a-z0-9-]+-\d+-en)&quot;"}
PAGE = """<a href="/careers/">All</a><a href="/careers/loader-maple-ontario-1-en">Loader</a><astro-island props="{&quot;jobs&quot;:[
{&quot;path&quot;:[0,&quot;/careers/loader-maple-ontario-1-en&quot;],&quot;altLangJobPath&quot;:[0,&quot;/carrieres/chargeur-maple-ontario-1-fr&quot;]},
{&quot;path&quot;:[0,&quot;/careers/cashier-laval-quebec-2-en&quot;],&quot;altLangJobPath&quot;:[0,&quot;/carrieres/caissier-laval-quebec-2-fr&quot;]}]}">"""


def links(**settings):
    def fetch(url, **kw):
        return Fetched(url, url, 200, "text/html", PAGE.encode(), "sha", "2026-12-29T00:00:00+00:00")
    return [u.rsplit("/", 1)[1] for u, _ in schema_jobs.list_jobs({**SITE, **settings}, fetch, lambda u: True)[0]]


class LinksInData(unittest.TestCase):
    def test_every_job_once_in_one_language(self):
        self.assertEqual(links(), ["loader-maple-ontario-1-en", "cashier-laval-quebec-2-en"])

    def test_without_the_setting_only_the_links(self):
        self.assertEqual(links(links_in_data=None), ["loader-maple-ontario-1-en"])

    def test_own_pages_with_a_prefix(self):
        page = '<a href="/careers/driver-1-en">Driver</a><astro-island props="{&quot;path&quot;:[0,&quot;/driver-1-en&quot;]},{&quot;path&quot;:[0,&quot;/clerk-2-en&quot;]}">'
        site = {"id": "transdev", "job_path": r"^/careers/[a-z0-9-]+-en$", "links_prefix": "/careers",
                "links_in_data": r"&quot;path&quot;:\[0,&quot;(/[a-z0-9-]+)&quot;"}
        rows = own_pages.parse_listing(page, "https://careers.example.ca/search/", site)
        self.assertEqual([r["url"] for r in rows], [f"https://careers.example.ca/careers/{x}" for x in ("driver-1-en", "clerk-2-en")])


if __name__ == "__main__":
    unittest.main()
