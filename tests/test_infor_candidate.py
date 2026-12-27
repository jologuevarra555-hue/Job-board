import contextlib
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import browser
from pipeline.fetch import FetchError
from pipeline.locations import resolve
from pipeline.sources import infor_candidate as infor

JOB = (Path(__file__).parent / "fixtures" / "infor_candidate_job.json").read_text(encoding="utf-8")
PAGE = "https://css.example/hcm/CandidateSelfService/controller.servlet"
SOURCE = {"id": "unityhealth", "company": "Unity Health Toronto", "url": PAGE + "?context.dataarea=x_prd_hcm&webappname=CandidateSelfService",
          "default_location": "Toronto, ON", "skip_titles": "^indigenous candidates$"}
ASKED_LIST = "https://css.example/hcm/soapExt/ldrest/JobPosting/JobPostingListWebServices_ListOperation?_limit=-1"
ASKED_JOB = "https://css.example/hcm/soapExt/ldrest/JobPosting/Find_PostingDisplay_FormOperation?JobRequisition=17806"


def listed(*jobs):
    name = "JobPostingListWebServices_ListOperationResponse"
    return [(ASKED_LIST, json.dumps({name + "Array": [{name: {
        "JobRequisition": number, "JobPosting": posting, "__Description_translation___": title, "PostingDateRange.Begin": "20261102",
        "PostingDateRange.End": "20261229", "LocationOfJob": "CA:ON:Toronto:St. Joseph's HealthCentre"}} for number, posting, title in jobs]}))]


class InforCandidate(unittest.TestCase):
    def test_list(self):
        rows = infor.parse_list(listed(("17806", "2", "Registered Nurse  ICU"), ("17806", "1", "Registered Nurse"), ("9116", "1", "Clerk")), SOURCE)
        self.assertEqual([r["job_id"] for r in rows], ["17806", "9116"])            # posted twice: the newest one, once
        self.assertEqual(rows[0], {
            "url": PAGE + "#17806", "job_id": "17806", "title": "Registered Nurse ICU", "location": "St. Joseph's Health Centre, Toronto, ON",
            "posted_date": "2026-11-02", "closing_date": "2026-12-29", "closing_text": "2026-12-29",
            "posting_url": PAGE + "?context.dataarea=hcm&webappname=CandidateSelfService&context.session.key.HROrganization=1"
                           "&context.session.key.JobBoard=EXTERNAL&_saveKeys=true&JobPost=2&JobReq=17806&context.session.key.noheader=true"})
        self.assertEqual(resolve("unityhealth", rows[0]["location"], ""), ({"ON": ["Toronto"]}, False))
        self.assertEqual(infor.parse_list(listed(), SOURCE), [])
        for odd in ([], [(ASKED_LIST, "<html>Sign in</html>")], [(ASKED_LIST, '{"error": "x"}')], listed(("", "1", "Clerk")), listed(("7", "1", ""))):
            with self.assertRaises(infor.ParseError):
                infor.parse_list(odd, SOURCE)

    def test_job(self):
        job = infor.parse_job([(ASKED_JOB, JOB)], "17806")
        self.assertEqual((job["salary_text"], job["employment_status"]), ("$41.15 to $58.98 an hour", "Part-Time Permanent"))
        self.assertTrue(job["text"].startswith("St. Joseph's Health Centre currently has an exciting opportunity"))
        self.assertTrue(job["text"].endswith("Shift/hours of work: 12h shifts, days and nights\nUnion affiliation: Ontario Nurses Association (ONA)"))
        with self.assertRaises(infor.ParseError):
            infor.parse_job([(ASKED_JOB, JOB)], "9116")                              # another job's page is never taken for it
        for low, high, said in (("0.000", "0.000", None), ("57.140", "57.140", "$57.14 an hour"), ("85000.000", "102000.000", "$85,000.00 to $102,000.00"),
                                ("", "", None), ("60.000", "50.000", None)):
            self.assertEqual(infor._pay({"SalaryRange.BeginningPay": low, "SalaryRange.EndingPay": high}), said)

    def test_run(self):
        opened = []

        class Visit:
            def answers(self, url, part):
                opened.append((url, part))
                if part == infor.LIST:
                    return page
                if "JobReq=17806" not in url:
                    raise FetchError(f"{url}: HTTP 500")
                return [(ASKED_JOB, JOB)]
        with tempfile.TemporaryDirectory() as tmp:
            run = lambda ok=True: infor.fetch_source(SOURCE, tmp, robots_fn=lambda u: ok, visit=lambda: contextlib.nullcontext(Visit()))
            page = listed(("9116", "1", "Indigenous Candidates"), ("17806", "2", "Registered Nurse ICU"), ("18498", "1", "Advisor"))
            result = run()
            self.assertEqual((result.status, [p["source_job_id"] for p in result.postings]), ("ok", ["17806", "18498"]))
            self.assertEqual(len(opened), 3)                                          # the list and one page for each job, nothing else
            first, second = result.postings
            self.assertEqual(first["structured"]["salary_text"], "$41.15 to $58.98 an hour")
            self.assertIn("JobPost=2&JobReq=17806", first["posting_url"])
            self.assertIn("HTTP 500", second["retrieval_error"])
            page = listed(("17806", "3", "Registered Nurse ICU"))                     # posted again: the same job, with its new address
            again = {p["source_job_id"]: p for p in run().postings}
            self.assertEqual((len(again), again["18498"]["listed_now"]), (2, False))
            self.assertEqual(again["17806"]["first_seen"], first["first_seen"])
            self.assertIn("JobPost=3&JobReq=17806", again["17806"]["posting_url"])
            page = listed()
            self.assertEqual(run().status, "no_postings_found")
            page = []
            self.assertEqual(run().status, "parse_failed")
            before = len(opened)
            self.assertEqual((run(ok=False).status, len(opened)), ("blocked_by_robots", before))


class Answers(unittest.TestCase):
    """browser.Visit.answers: only what the page itself asks for, and only the addresses wanted."""
    def test_answers(self):
        class Stopped(Exception):
            pass

        class Response:
            def __init__(self, url, status=200):
                self.url, self.status = url, status

            def text(self):
                return "data of " + self.url

        class Page:
            def __init__(self):
                self.closed, self.hear = False, None

            def route(self, *a):
                pass

            def on(self, event, hear):
                self.hear = hear

            def goto(self, url, **kw):
                self.url = url
                if url == "about:blank":
                    return None
                if "gone" in url:
                    return Response(url, 404)
                for r in (Response("https://a.example/list?1"), Response("https://a.example/list?2", 400), Response("https://a.example/menu")):
                    self.hear(r)
                return Response(url)

            def wait_for_timeout(self, ms):
                if ms > 1500:
                    raise Stopped("too long")

            def close(self):
                self.closed = True
        pages = []

        class Context:
            def new_page(self):
                pages.append(Page())
                return pages[-1]
        visit = browser.Visit(Context(), Stopped)
        self.assertEqual(visit.answers("https://a.example/", "/list"), [("https://a.example/list?1", "data of https://a.example/list?1")])
        self.assertEqual(visit.answers("https://a.example/", "/nothing"), [])
        with self.assertRaises(FetchError):
            visit.answers("https://a.example/gone", "/list")
        with self.assertRaises(FetchError):
            visit.answers("https://a.example/", "/list", settle_ms=9000)
        self.assertTrue(all(p.closed for p in pages))


if __name__ == "__main__":
    unittest.main()
