"""Private employers read by the readers that exist already: what each entry in sources.json relies on (chat 4)."""
import unittest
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


class SamplesOfAForm(unittest.TestCase):
    def test_the_form_carries_the_visitors_number_of_the_page_before(self):
        import tempfile
        from pathlib import Path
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
