"""HiBob careers sites (pipeline/sources/hibob.py). The list is a shortened copy of Xanadu's of 2026-12-25."""
import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from urllib.error import HTTPError

from pipeline.fetch import Fetched, FetchError
from pipeline.run import run_source
from pipeline.sources import hibob

SRC = {"id": "x", "company": "X", "adapter": "hibob", "url": "https://x.careers.hibob.com/jobs"}


def ad(n, site, country, **more):
    return dict({"id": f"ce50ce64-{n}", "title": f"Engineer {n} ", "department": "Hardware", "employmentType": "Full Time", "site": site,
                 "country": country, "description": "<strong>About X:</strong><br>" + "We build quantum computers for people. " * 10,
                 "requirements": None, "responsibilities": None, "benefits": None, "publishedAt": "2026-08-24T18:56:02.533796Z"}, **more)


def run(body):
    asked = []

    def fetch(url, expect=None):
        asked.append(url)
        return Fetched(url, url, 200, "application/json", body, "sha", "2026-12-25T00:00:00Z")

    with tempfile.TemporaryDirectory() as out:
        r = hibob.fetch_source(SRC, out, ads_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
        file = Path(out) / "raw" / "x" / "postings.json"
        return r, json.loads(file.read_text(encoding="utf-8"))["postings"] if file.exists() else [], asked


class HiBob(unittest.TestCase):
    def test_one_answer_holds_every_job_and_jobs_abroad_are_left_out(self):
        ads = [ad(1, "Toronto", "Canada", requirements="<ul><li>Five years of chip design</li></ul>", payTransparencyMinSalary=90000,
                  payTransparencyMaxSalary="110000", payTransparencySalaryCurrency="CAD", payTransparencySalaryPayPeriod="Annual"),
               ad(2, "United States", "United States"), ad(3, "Remote", "Canada"), ad(4, "Montréal", None)]
        r, saved, asked = run(json.dumps({"jobAdDetails": ads}).encode())
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(asked, ["https://x.careers.hibob.com/api/job-ad"])
        self.assertEqual([p["posting_url"] for p in saved], [f"https://x.careers.hibob.com/jobs/ce50ce64-{n}" for n in (1, 3, 4)])
        self.assertEqual([p["structured"]["location"] for p in saved], ["Toronto, Canada", "Remote, Canada", "Montréal"])
        self.assertIn("Requirements\n", saved[0]["document_text"])
        self.assertIn("chip design", saved[0]["document_text"])
        self.assertEqual(saved[0]["structured"]["salary_text"], "$90,000 - $110,000 CAD annual")
        self.assertEqual(saved[0]["structured"]["posted_date"], "2026-08-24")

    def test_the_question_names_the_company_as_the_page_does(self):
        seen = []

        def opener(req, timeout):
            seen.append({k.lower(): v for k, v in req.header_items()})
            raise HTTPError(req.full_url, 401, "Unauthorized", {}, None)

        with self.assertRaises(FetchError) as e:
            hibob.download("https://xanadu.careers.hibob.com/api/job-ad", opener=opener, sleep=lambda s: None)
        self.assertEqual(e.exception.status, 401)
        self.assertEqual([h["companyidentifier"] for h in seen], ["xanadu"])          # a refusal is not asked again

    def test_a_run_uses_that_download_and_not_the_plain_one(self):
        def plain(url, **kw):
            raise AssertionError("the plain download cannot name the company")

        with tempfile.TemporaryDirectory() as out, unittest.mock.patch.dict(hibob.fetch_source.__kwdefaults__, ads_fn=lambda url, **kw: Fetched(
                url, url, 200, "application/json", json.dumps({"jobAdDetails": [ad(1, "Toronto", "Canada")]}).encode(), "sha", "2026-12-25T00:00:00Z")):
            r = run_source(dict(SRC, id="x"), out, fetch_fn=plain, robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual(r.status, "ok", r.message)

    def test_an_empty_or_changed_answer_closes_nothing(self):
        self.assertEqual(run(b"<html>One moment</html>")[0].status, "parse_failed")
        self.assertEqual(run(b'{"jobAdDetails": null}')[0].status, "parse_failed")
        self.assertEqual(run(b'{"jobAdDetails": []}')[0].status, "no_postings_found")


if __name__ == "__main__":
    unittest.main()
