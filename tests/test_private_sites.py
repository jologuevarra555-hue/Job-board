"""Private employers read by the readers that exist already: what each entry in sources.json relies on (chat 4)."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pipeline.sources import own_pages, schema_jobs, sobeys_jobs
from scripts import find_sites


def json_ld(value, until):
    return ('<script type="application/ld+json">{"@type":"JobPosting","title":"Account Manager","datePosted":"2026-12-01",'
            f'"validThrough":"{until}","jobLocation":{{"address":{{"addressLocality":"Montreal"}}}},"baseSalary":{{"currency":"CAD",'
            f'"value":{{"value":"{value}","unitText":"HOUR"}}}},"description":"<p>Sell golf software.</p>"}}</script>')


class Lightspeed(unittest.TestCase):
    def test_pay_without_a_number_is_no_pay(self):
        self.assertIsNone(schema_jobs.parse_job_page(json_ld("TBD", "2026-12-08"))["salary_text"])
        self.assertEqual(schema_jobs.parse_job_page(json_ld("25", "2026-12-08"))["salary_text"], "25 per hour")

    def test_a_closing_date_the_system_made_up_is_not_shown(self):
        self.assertIsNone(schema_jobs.parse_job_page(json_ld("TBD", "2026-12-08"), None, 7)["closing_date"])
        self.assertEqual(schema_jobs.parse_job_page(json_ld("TBD", "2026-12-20"), None, 7)["closing_date"], "2026-12-20")


class RemotePlaces(unittest.TestCase):
    def test_shopify_names_no_town(self):
        page = '<main><article><header><h1>Engineering Manager</h1><p>{}</p></header><section class="copy">' + "Lead, coach and grow a team of senior engineers, with a high bar for craft and ownership. " * 5 + '</section></article></main>'
        entry = {"text_selector": ".copy", "location_selector": "header h1 + p"}
        at = "https://www.shopify.com/careers/engineering-manager_1"
        self.assertEqual(own_pages.parse_job_page(page.format("Remote - Americas"), at, entry)["location"], "Remote - Americas")
        self.assertIsNone(own_pages.parse_job_page(page.format("In person."), at, entry)["location"])


class Sobeys(unittest.TestCase):
    """The real answer of 2026-12-22, five of its hundred rows, texts cut short."""
    BODY = (Path(__file__).parent / "fixtures" / "sobeys_list.json").read_bytes()

    def test_a_job_open_in_three_towns_is_one_posting(self):
        rows, pages, total = sobeys_jobs.parse_list(self.BODY)
        self.assertEqual((len(rows), pages, total), (5, 2, 8))
        jobs = sobeys_jobs.one_per_job(rows)
        self.assertEqual(len(jobs), 3)
        self.assertEqual(jobs[0]["location"], "Montreal, QC; Mississauga, ON; Stellarton, NS")
        self.assertEqual((jobs[0]["url"], jobs[0]["title"], jobs[0]["posted_date"]),
                         ("https://jobs.sobeyscareers.com/?jobid=df-28698-en", "Finance - Head of Taxation", "2026-12-21"))
        self.assertEqual(jobs[1]["department"], "Lawtons")
        self.assertNotIn("<br", jobs[0]["text"])

    def test_a_changed_answer_is_an_error_not_an_empty_list(self):
        for body in (b"0", b"<html>", b'{"success":false,"data":null}'):
            with self.assertRaises(sobeys_jobs.ParseError):
                sobeys_jobs.parse_list(body)
        with self.assertRaises(sobeys_jobs.ParseError):
            sobeys_jobs.nonce_of("<html></html>")

    def collect(self, answers, robots=lambda u: True):
        home = SimpleNamespace(body=b'var Ajax = {"url":"x","nonce":"7697a8c242"}')
        sent, waits = [], []

        def post(url, form):
            sent.append(form)
            got = answers[len(sent) - 1]
            if isinstance(got, Exception):
                raise got
            return SimpleNamespace(body=got, sha256="s")
        with tempfile.TemporaryDirectory() as d:
            result = sobeys_jobs.fetch_source({"id": "sobeys", "company": "Sobeys", "url": "https://jobs.sobeyscareers.com/"}, d,
                                              fetch_fn=lambda u, **k: home, robots_fn=robots, post_fn=post, sleep=waits.append)
            f = Path(d) / "raw" / "sobeys" / "postings.json"
            return result, json.loads(f.read_text())["postings"] if f.exists() else [], sent, waits

    def test_every_page_at_the_pace_the_site_asks_for(self):
        result, saved, sent, waits = self.collect([self.BODY, self.BODY])
        self.assertEqual((result.status, len(saved), waits), ("ok", 3, [10, 10]))
        self.assertIn("nonce=7697a8c242&current=2&", sent[1])
        self.assertNotIn("nothing was marked", result.message)

    def test_a_page_that_fails_closes_nothing_and_a_refusal_reads_nothing(self):
        result, saved, _, _ = self.collect([self.BODY, sobeys_jobs.FetchError("HTTP 503", status=503)])
        self.assertEqual((result.status, len(saved)), ("ok", 3))
        self.assertIn("nothing was marked", result.message)
        self.assertEqual(self.collect([sobeys_jobs.FetchError("HTTP 403", status=403)])[0].status, "fetch_failed")
        result, _, sent, _ = self.collect([], robots=lambda u: "admin-ajax" not in u)
        self.assertEqual((result.status, sent), ("fetch_failed", []))


class SamplesOfAForm(unittest.TestCase):
    def test_the_form_carries_the_visitors_number_of_the_page_before(self):
        sent = []
        page = SimpleNamespace(body=b'var Ajax = {"nonce":"abc123"}', final_url="https://jobs.example.ca/")
        with tempfile.TemporaryDirectory() as d, patch.object(find_sites, "fetch", lambda *a, **k: page), \
                patch.object(find_sites, "robots_allows", lambda u: True), patch.object(find_sites, "crawl_delay", lambda u: 0), \
                patch.object(find_sites.time, "sleep", lambda s: None), \
                patch.object(sobeys_jobs, "post_form", lambda url, form: sent.append((url, form)) or SimpleNamespace(body=b"{}", final_url=url)):
            f = Path(d) / "list.txt"
            f.write_text("https://jobs.example.ca/\nPOST https://jobs.example.ca/ajax action=List&nonce={nonce}&current=1\n")
            find_sites.dump_pages(f)
        self.assertEqual(sent, [("https://jobs.example.ca/ajax", "action=List&nonce=abc123&current=1")])


if __name__ == "__main__":
    unittest.main()
