"""pipeline/trust.py: scam and spam checks. Real jobs pass; classic scam signs and off-site links are hidden."""
import json
import time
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

    def test_more_scam_signs(self):
        """2026-12-27: only 1 of 10 made-up scam postings was noticed before these."""
        for text, why in (
                ("To apply, send your Social Insurance Number and online banking login with your resume.", "SIN or bank"),
                ("Pour postuler, envoyez votre num\u00e9ro d\u2019assurance sociale.", "SIN or bank"),
                ("Work from home receiving packages and reshipping them to our overseas clients.", "parcels"),
                ("Clients pay into your personal bank account and you then forward the funds, keeping 10%.", "bank account"),
                ("Send an e-transfer of $75 to secure your position.", "to pay"),
                ("Do not miss out, send an e-transfer of $75 to secure your position.", "to pay"),
                ("S\u200bend an e-trans\u200bfer of $75 to secure your position.", "to pay"),
                ("Vous devez payer des frais de formation de 100 $ avant de commencer.", "to pay"),
                ("Interested? Add our recruiter @hr_hiring on Telegram.", "chat app"),
                ("Contactez-nous sur WhatsApp.", "chat app"),
                ("Like and rate products online, complete daily tasks and earn commission.", "likes"),
                ("Embauche imm\u00e9diate, aucune entrevue requise.", "interview")):
            verdict, reasons = self.check(description=text)
            self.assertEqual(verdict, "hide", text)
            self.assertIn(why, " ".join(reasons), text)

    def test_warnings_about_scams_and_ordinary_work_pass(self):
        for text in (
                "We will never ask you to send an e-transfer to secure your position.",
                "Do not include your Social Insurance Number with your application.",
                "Nous ne vous demanderons jamais votre num\u00e9ro d'assurance sociale pour postuler.",
                "Beware of scams: fake recruiters add you to our group on WhatsApp.",
                "Successful candidates must provide their Social Insurance Number before their first shift.",
                "Prepare and submit corporate credit card reconciliations and bank account information.",
                "Please forward your application package as a single PDF.", "Receive parcels at the loading dock and ship packages.",
                "Promote events on WhatsApp, WeChat and Instagram.", "Your pay goes into your bank account every second Friday.",
                "Pour en savoir plus sur nous : https://bit.ly/2ieqqxN."):
            self.assertEqual(self.check(description=text), ("ok", []), text)

    def test_links_and_addresses_that_hide_or_look_alike(self):
        for text, why in (("Apply here: https://bit.ly/3xyz", "shortened"), ("Send your resume to hr@toronto-careers.com", "toronto-careers.com"),
                          ("See https://jobs-toronto.top/apply", "jobs-toronto.top")):
            verdict, reasons = self.check(description=text)
            self.assertEqual(verdict, "warn", text)
            self.assertIn(why, reasons[0])
        self.assertEqual(self.check(description="Write to hr@toronto.ca or see https://jobs.toronto.ca/x")[0], "ok")

    def test_one_endless_word_does_not_stall_the_check(self):             # took 81 seconds until 2026-12-27
        start = time.perf_counter()
        self.check(description="a" * 200_000 + " bank transfer parcels home commission ://")
        self.assertLess(time.perf_counter() - start, 10)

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
