"""The Municipal Information Network's boards, English and French (pages cut from the real ones, 2026-12-22)."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pipeline import normalize, trust, validate
from pipeline.sources import municipal_network as mn

FIX = Path(__file__).parent / "fixtures"
JOB = (FIX / "municipal_network_job.html").read_text(encoding="utf-8")
FRENCH_JOB = (FIX / "municipal_network_job_fr.html").read_text(encoding="utf-8")
PDF_JOB = (FIX / "municipal_network_job_pdf.html").read_text(encoding="utf-8")
HOST = "https://municipalinfonet.com"
LIST = HOST + "/sitemap_jobs_MS.xml"
KAMLOOPS = HOST + "/job/opportunity/municipal/496764/city-of-kamloops/office-administration/british-columbia/rms-clerk-ii.html"
WEST = HOST + "/job/opportunity/municipal/494449/city-of-west-kelowna/office-administration/british-columbia/assistant.html"
KELOWNA = HOST + "/job/opportunity/municipal/495651/city-of-kelowna/police-services/british-columbia/records-clerk.html"
PDF = HOST + "/job_doc/job_doc_500370_6b1851af6072a.pdf"


def sitemap(*urls):
    return '<urlset xmlns="https://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(
        f"<url>\n<loc>{u}</loc><lastmod>2026-12-21T17:31:37-05:00</lastmod></url>" for u in urls) + "</urlset>"


def source(city="kelowna", place="Kelowna, BC"):
    return {"id": city, "company": f"City of {city.title()}", "adapter": "municipal_network", "url": LIST,
            "employer": f"city-of-{city}", "official_domain": f"{city}.ca", "also_official": ["municipalinfonet.com"],
            "default_location": place, "crawl_delay": 20}


class Municipal(unittest.TestCase):
    def setUp(self):
        self.pages = {LIST: sitemap(KAMLOOPS, WEST, KELOWNA), KELOWNA: JOB, KAMLOOPS: PDF_JOB, PDF: "%PDF-"}
        self.asked, self.waits = [], []

    def run_once(self, src):
        def fetch(url, **kw):
            self.asked.append(url)
            return SimpleNamespace(body=self.pages[url].encode(), final_url=url, sha256="x")
        with tempfile.TemporaryDirectory() as tmp:
            r = mn.fetch_source(src, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=self.waits.append)
            f = Path(tmp) / "raw" / src["id"] / "postings.json"
            return r, json.loads(f.read_text()) if f.exists() else None

    def test_only_this_citys_jobs_at_the_boards_pace(self):
        r, saved = self.run_once(source())
        self.assertEqual((r.status, self.asked, self.waits), ("ok", [LIST, KELOWNA], [20.0]))     # not West Kelowna
        st = saved["postings"][0]["structured"]
        self.assertEqual((st["closing_date"], st["closing_date_text"], st["posted_date"], st["employment_status"]),
                         ("2027-01-11", "January 11, 2027 before 12:00", "2026-12-15", "Full-time Permanent"))
        text = saved["postings"][0]["document_text"]
        for part in ("strategic leader", "Requirements\n", "Salary & Benefits\n", "$129,402", "Contact\n"):
            self.assertIn(part, text)
        self.assertNotIn("From the same category", text)

    def test_a_posting_that_is_only_a_pdf(self):
        with mock.patch.object(mn, "pdf_to_text", return_value=("The town is looking for a GIS coordinator.", 2)):
            _, saved = self.run_once(source("kamloops", "Kamloops, BC"))
        self.assertEqual(self.asked, [LIST, KAMLOOPS, PDF])
        text = saved["postings"][0]["document_text"]
        self.assertTrue(text.startswith("The town is looking for a GIS coordinator.\n\nContact\n"), text[:80])

    def test_a_scanned_pdf_is_linked(self):
        with mock.patch.object(mn, "pdf_to_text", return_value=(None, 2)):
            _, saved = self.run_once(source("kamloops", "Kamloops, BC"))
        self.assertTrue(saved["postings"][0]["document_text"].startswith(f"The full posting is a scanned PDF: {PDF}\n\nContact"))

    def test_a_broken_pdf_is_reported_not_hidden(self):
        r, saved = self.run_once(source("kamloops", "Kamloops, BC"))
        self.assertIn("1 failed", r.message)
        self.assertIn("could not read PDF", saved["postings"][0]["retrieval_error"])

    def test_none_right_now_and_a_changed_list(self):
        r, saved = self.run_once(source("kingston", "Kingston, ON"))
        self.assertEqual((r.status, saved["postings"]), ("ok", []))
        self.pages[LIST] = "<html>Welcome</html>"
        r, saved = self.run_once(source())
        self.assertEqual((r.status, saved), ("parse_failed", None))

    def test_french_board(self):
        url = "https://rimq.qc.ca/offre/emplois/municipal/495274/ville-de-longueuil/postes-techniques/monteregie/cadet-policier.html"
        rows = mn.parse_list(sitemap(url, KELOWNA), "https://rimq.qc.ca/sitemap_jobs_FM.xml")
        self.assertEqual([(r["job_id"], r["employer"], r["title"]) for r in rows],
                         [("495274", "ville-de-longueuil", "Cadet policier")])
        self.assertEqual(mn._day("1er février 2027 avant 16:30"), "2027-02-01")
        self.assertEqual(mn._day("Le dimanche 10 janvier 2027 avant 23:30"), "2027-01-10")
        self.assertIsNone(mn._day("Concours ouvert"))
        job = mn.parse_job_page(FRENCH_JOB, url)
        self.assertEqual((job["title"], job["location"], job["closing_date"], job["closing_date_text"], job["pdf"]),
                         ("Technicien(ne) en bibliothèque - Banque de candidature", "Laval, QC", "2026-12-31",
                          "Le jeudi 31 décembre 2026", None))
        self.assertIn("Exigences\n", job["text"])

    def test_untidy_facts(self):                                   # as Kamloops writes them
        page = JOB.replace('"addressLocality": "Summerside"', '"addressLocality": "Kamloops,"').replace(
            "Full-time Permanent </div>", "(Permanent, Full-Time)</div>")
        job = mn.parse_job_page(page, KAMLOOPS)
        self.assertEqual((job["location"], job["employment_status"]), ("Kamloops, PE", "Permanent, Full-Time"))

    def test_jobs_are_valid_and_shown(self):
        src = source()
        self.assertEqual(trust.check_source(src), [])
        _, saved = self.run_once(src)
        job = normalize.build_job(saved["postings"][0], src, saved)
        self.assertEqual(validate.validate_job(job), [])
        self.assertNotEqual(trust.check_job(job, src)[0], "hide")


if __name__ == "__main__":
    unittest.main()
