"""pipeline/trust.py: scam and spam checks. Real jobs pass; classic scam signs and off-site links are hidden."""
import json
import unittest
from pathlib import Path

from pipeline import trust

ROOT = Path(__file__).resolve().parent.parent
TORONTO = {"id": "toronto", "url": "https://jobs.toronto.ca/jobsatcity/", "official_domain": "toronto.ca"}


class Sites(unittest.TestCase):
    def test_every_source_passes(self):
        for s in json.loads((ROOT / "sources.json").read_text())["sources"]:
            self.assertEqual(trust.check_source(s), [], s["id"])

    def test_look_alike_and_plain_http_fail(self):
        self.assertTrue(trust.check_source({"url": "https://toronto-careers.com/", "official_domain": "toronto.ca"}))
        self.assertTrue(trust.check_source({"url": "http://jobs.toronto.ca/", "official_domain": "toronto.ca"}))
        self.assertEqual(trust.check_source({"url": "https://td.wd3.myworkdayjobs.com/TD", "official_domain": "td.com"}), [])
        self.assertTrue(trust.check_source({"url": "https://jobs.example.ca/"}))          # official_domain is required


class Jobs(unittest.TestCase):
    def check(self, **job):
        return trust.check_job(job, TORONTO)

    def test_ordinary_job(self):
        self.assertEqual(self.check(title="Clerk", description="Process wire transfers and payments. Investigate "
                                    "cryptocurrency fraud. You will need to pay attention to detail.",
                                    posting_url="https://jobs.toronto.ca/x"), ("ok", []))

    def test_scam_signs(self):
        for text in ("You must pay a $50 training fee to start.", "Contact us on Telegram.",
                     "We will send you a cheque to buy equipment.", "No interview required!",
                     "Buy gift cards for the office."):
            self.assertEqual(self.check(description=text)[0], "hide", text)

    def test_off_site_link(self):
        verdict, why = self.check(posting_url="https://toronto-jobs-hiring.com/apply")
        self.assertEqual(verdict, "hide")
        self.assertIn("toronto-jobs-hiring.com", why[0])
        self.assertEqual(self.check(application_url="https://toronto.taleo.net/x")[0], "ok")
        self.assertEqual(self.check(application_url="https://www.canada.ca/x")[0], "ok")
        vetted = dict(TORONTO, links_vetted_by_source=True)
        self.assertEqual(trust.check_job({"application_url": "https://www.mint.ca/x"}, vetted)[0], "ok")

    def test_warnings(self):
        self.assertEqual(self.check(application_email="jobs.team@gmail.com")[0], "warn")
        self.assertEqual(self.check(description="Earn $500 per day from home")[0], "warn")


if __name__ == "__main__":
    unittest.main()
