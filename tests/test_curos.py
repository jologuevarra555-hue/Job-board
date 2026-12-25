"""Curos/Workzoom job sites (Amherstburg), as they were on 2026-12-25."""
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from pipeline.fetch import FetchError
from pipeline.sources import curos

SITE = "https://curos.ca/curos/TOA2206/V/TRBJO_PUBLIC"
ASKED = "https://curos.ca/w6.20.01/la/TOA2206?user_lang=en&desc=buildQueryTableData"


def listed(number=138, title="Summer Student-Tourism", town=None, province=None):
    return {"requisition_number": str(number), "job_title": title, "drv_posting_url": f"{SITE}?requisition_number={number}&view=detail&lang=en",
            "bws_id__address__ci": town, "bws_id__address__sb": province}


def table(*jobs, count=None):
    return ASKED, json.dumps({"rows": list(jobs), "row_count": len(jobs) if count is None else count})


def page(title="Summer Student-Tourism"):
    return f"""<div class="jobOpeningContainer"><h1 class="jobTitle">{title}</h1><h4 class="jobLocation"></h4><h5 class="closeDate">Closes: 2027-02-15</h5>
      <article class="jobOpeningDetails"><h3>Overview</h3><div class="overviewText text"><p>{'Welcomes visitors. ' * 10}</p></div></article></div>"""


class Curos(unittest.TestCase):
    def test_the_list(self):
        rows, whole = curos.parse_list([(ASKED, '{"rows": [{"bjd_id.working_conditions": ""}]}'), table(listed(town="Amherstburg", province="ON"))], SITE)
        self.assertEqual([(r["title"], r["location"], r["job_id"], whole) for r in rows], [("Summer Student-Tourism", "Amherstburg, ON", "138", True)])
        self.assertFalse(curos.parse_list([table(listed(), count=30)], SITE)[1])
        self.assertEqual(curos.parse_list([table()], SITE), ([], True))

    def test_a_changed_site_is_reported(self):
        for answers in ([], [(ASKED, "<html>")], [table({"drv_posting_url": "", "job_title": "Clerk"})],
                        [table(dict(listed(), drv_posting_url="https://elsewhere.example/?requisition_number=1"))]):
            with self.subTest(answers), self.assertRaises(curos.ParseError):
                curos.parse_list(answers, SITE)

    def test_a_job(self):
        job = curos.parse_job(page(), "Summer Student-Tourism")
        self.assertEqual((job["closing_date"], job["text"][:27], "location" in job), ("2027-02-15", "Overview\nWelcomes visitors.", False))
        for html, title in ((page(), "Clerk"), ("<p>Gone</p>", "Clerk")):
            with self.assertRaises(curos.ParseError):
                curos.parse_job(html, title)

    def run_it(self, answers, ok=True):
        class Visit:
            def answers(self, url, part, **kw):
                if isinstance(answers, Exception):
                    raise answers
                return answers

            def html(self, url, **kw):
                return page()

        @contextmanager
        def visit():
            yield Visit()
        with tempfile.TemporaryDirectory() as d:
            return curos.fetch_source({"id": "amherstburg", "company": "Town of Amherstburg", "url": SITE}, Path(d), robots_fn=lambda u: ok,
                                      sleep=lambda s: None, visit=visit)

    def test_a_run(self):
        done = self.run_it([table(listed(), listed(140, "Clerk"))])
        self.assertEqual((done.status, [bool(p["document_text"]) for p in done.postings]), ("ok", [True, False]))      # the second page is another job's
        self.assertEqual(self.run_it([table()]).status, "no_postings_found")
        self.assertEqual(self.run_it([]).status, "parse_failed")
        self.assertEqual(self.run_it(FetchError("no answer")).status, "fetch_failed")
        self.assertEqual(self.run_it([], ok=False).status, "blocked_by_robots")


if __name__ == "__main__":
    unittest.main()
