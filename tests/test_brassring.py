"""pipeline/sources/brassring.py: Halifax's BrassRing careers site, read in one browser visit (a fake visit stands in
for the browser here), and browser.Visit's press_first option."""
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from pipeline import locations
from pipeline.sources import ADAPTERS, brassring as br

URL = "https://sjobs.brassring.com/TGnewUI/Search/Home/Home?partnerid=25749&siteid=5764#home"
SRC = {"id": "halifax", "company": "Halifax Regional Municipality", "adapter": "brassring", "url": URL,
       "official_domain": "halifax.ca", "press_first": "#clearResumeJobsBtn"}
JOB = "https://sjobs.brassring.com/TGnewUI/Search/home/HomeWithPreLoad?partnerid=25749&siteid=5764&PageType=JobDetails&jobid="


def row(jid, req, title):
    return (f'<li class="job"><p class="jobProperty position1">{req}</p>'
            f'<a class="jobProperty jobtitle" href="{JOB}{jid}">{title}</a></li>')


def job(req, title, body):
    return (f'<div class="mainDetails"><p class="answer position1InJobDetails">{req}</p>'
            f'<h1 class="answer jobtitleInJobDetails">{title}</h1>'
            '<p class="question jobdescriptionInJobDetails">Job Posting</p>'
            f'<div class="answer jobdescriptionInJobDetails">{body}</div></div>')


BODY = ("<p>Halifax Regional Municipality is inviting applications for the position of Storesperson.</p>"
        "<p>WORK STATUS: Permanent, full-time.</p><p>HOURS OF WORK: Monday to Friday.</p>"
        "<p>SALARY: $26.47/hour; Level 3 as per NSGEU Local 222 Collective Agreement.</p>"
        "<p>CLOSING DATE: Applications will be received up to 11:59 pm on Monday, December 21, 2026.</p>")


class FakeVisit:
    def __init__(self, stated=3):
        self.asked, self.stated = [], stated

    def pages(self, url, **kw):
        self.asked.append(("list", url, kw))
        return [f"<span>{self.stated} results</span><ul>" + row(1, "12074BR", "Storesperson")
                + row(2, "12129BR", "Customer Support Coordinator") + row(3, "12200BR", "Lifeguard") + "</ul>"]

    def html(self, url, **kw):
        self.asked.append(("job", url, kw))
        jid = url.rsplit("=", 1)[1]
        if jid == "1":
            return job("12074BR", "Storesperson", BODY)
        if jid == "2":
            return job("99999BR", "Something else", "<p>x</p>")        # a different job: refused
        return "<html></html>"


def run(v, **kw):
    @contextmanager
    def opener():
        yield v
    with tempfile.TemporaryDirectory() as tmp:
        r = br.fetch_source(SRC, tmp, robots_fn=kw.pop("robots", lambda u: True), sleep=lambda s: None,
                            visit=opener)
        f = Path(tmp) / "raw" / "halifax" / "postings.json"
        saved = {p["source_job_id"]: p for p in json.loads(f.read_text())["postings"]} if f.exists() else {}
    return r, saved


class BrassRing(unittest.TestCase):
    def test_registered(self):
        self.assertIs(ADAPTERS["brassring"], br)
        self.assertEqual(locations.LOCAL["halifax"], "Halifax NS")

    def test_source_entry(self):
        src = next(s for s in json.loads(Path("sources.json").read_text())["sources"] if s["id"] == "halifax")
        self.assertEqual(src["adapter"], "brassring")
        self.assertEqual(src["press_first"], "#clearResumeJobsBtn")

    def test_one_visit(self):
        v = FakeVisit()
        r, saved = run(v)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(set(saved), {"1", "2", "3"})
        one = saved["1"]
        self.assertEqual(one["posting_url"], JOB + "1")
        self.assertIn("Storesperson", one["document_text"])
        s = one["structured"]
        self.assertEqual(s["closing_date"], "2026-12-21")
        self.assertEqual(s["salary_text"], "$26.47/hour")
        self.assertEqual(s["employment_status"], "Permanent, full-time")
        self.assertTrue(saved["2"]["retrieval_error"])                 # the page was for another job
        self.assertTrue(saved["3"]["retrieval_error"])                 # empty page
        kw = v.asked[0][2]
        self.assertEqual(kw["press_first"], "#clearResumeJobsBtn")     # the owner-approved button, nothing else
        self.assertEqual(kw["next_button"], br.MORE_BUTTON)

    def test_short_list_is_not_trusted(self):
        r, saved = run(FakeVisit(stated=27))
        self.assertEqual(r.status, "parse_failed")
        self.assertIn("27", r.message)
        self.assertEqual(saved, {})

    def test_robots_refusal_opens_nothing(self):
        v = FakeVisit()
        r, _ = run(v, robots=lambda u: False)
        self.assertEqual(r.status, "blocked_by_robots")
        self.assertEqual(v.asked, [])


class PressFirst(unittest.TestCase):
    def test_pressed_once_before_reading(self):
        from pipeline import browser

        class Page:
            def __init__(self):
                self.log = []

            def route(self, *a):
                pass

            def goto(self, url, **kw):
                self.url = url
                self.log.append("goto")

            def wait_for_selector(self, sel, **kw):
                self.log.append(("wait", sel))

            def wait_for_load_state(self, *a, **kw):
                pass

            def wait_for_timeout(self, ms):
                pass

            def click(self, sel):
                self.log.append(("click", sel))

            def content(self):
                self.log.append("read")
                return "<a class='jobtitle' href='?jobid=1'>x</a>"

            def close(self):
                pass

        page = Page()

        class Ctx:
            def new_page(self):
                return page
        out = browser.Visit(Ctx(), RuntimeError).pages(URL, wait_for="a", press_first="#clearResumeJobsBtn")
        self.assertEqual(len(out), 1)
        self.assertEqual(page.log[:3], ["goto", ("wait", "#clearResumeJobsBtn"), ("click", "#clearResumeJobsBtn")])
        self.assertEqual(page.log.count(("click", "#clearResumeJobsBtn")), 1)


if __name__ == "__main__":
    unittest.main()
