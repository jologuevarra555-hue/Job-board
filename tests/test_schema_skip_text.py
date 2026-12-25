"""schema_jobs "skip_text": postings that say they are not for the public (Santé Québec Saguenay, 2026-12-25)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched
from pipeline.sources import schema_jobs

SITE = {"id": "santesaglac", "company": "Santé Québec Saguenay", "url": "https://emplois.example.ca/annonces", "job_path": "/annonce/",
        "sitemap_url": "https://emplois.example.ca/sitemap.xml", "skip_text": "[Cc]oncours réservé au personnel"}


def run(out, *texts):
    pages = {f"https://emplois.example.ca/annonce/{n}": text for n, text in enumerate(texts, 1)}

    def fetch(url, **kw):
        body = ("<urlset>" + "".join(f"<url><loc>{u}</loc></url>" for u in pages) + "</urlset>" if url.endswith(".xml") else
                f"""<script type="application/ld+json">{json.dumps({"@type": "JobPosting", "title": "Commis", "description": pages.get(url, "")})}</script>""")
        return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-25T00:00:00+00:00")
    return schema_jobs.fetch_source(SITE, Path(out), fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)


class SkipText(unittest.TestCase):
    def test_not_for_the_public(self):
        with tempfile.TemporaryDirectory() as d:
            result = run(d, "<p>***Concours réservé au personnel des établissements***</p>", "<p>Ouvert au public. " + "Travail de bureau. " * 10 + "</p>")
            self.assertEqual([p["canonical_url"][-1] for p in result.postings], ["2"])


if __name__ == "__main__":
    unittest.main()
