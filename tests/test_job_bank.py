"""Job Bank, the Government of Canada's job board (fixtures cut from the real pages, 2026-12-22)."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pipeline import board, normalize, trust, validate
from pipeline.fetch import FetchError
from pipeline.sources import job_bank as jb

FIX = Path(__file__).parent / "fixtures"
LIST = (FIX / "job_bank_list.html").read_text(encoding="utf-8")
DIRECT = (FIX / "job_bank_job_direct.html").read_text(encoding="utf-8")
CIVIC = (FIX / "job_bank_job_civicjobs.html").read_text(encoding="utf-8")
SOURCES = {s["id"]: s for s in json.loads((Path(__file__).parent.parent / "sources.json").read_text())["sources"]}
# Durham's entry as it was until 2026-12-25; since then its own job site is read (PeopleSoft), so the sample is kept here.
SOURCES["durham"] = {"id": "durham",
                     "company": "Regional Municipality of Durham",
                     "adapter": "job_bank",
                     "url": "https://www.jobbank.gc.ca/jobsearch/jobsearch?empl=Region+of+Durham&fprov=ON",
                     "employer": "(?:The )?(?:Regional Municipality|Region) of Durham",
                     "official_domain": "durham.ca",
                     "also_official": ["jobbank.gc.ca", "civicjobs.ca"],
                     "found_on": "https://www.jobbank.gc.ca/jobsearch/jobsearch?empl=Region+of+Durham&fprov=ON",
                     "enabled": False,
                     "default_location": "Whitby, ON",
                     "lane": "jobbank",
                     "crawl_delay": 5,
                     "min_hours": 22,
                     "max_pages_per_run": 10,
                     "refresh_hours": 720}


def run(src, tmp, listing=LIST, job=DIRECT, **kw):
    asked, waits = [], []

    def fetch(url, **_):
        asked.append(url)
        return SimpleNamespace(body=(listing if "jobsearch?" in url else job).encode(), final_url=url, sha256="x")
    res = jb.fetch_source(src, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=waits.append, **kw)
    f = Path(tmp) / "raw" / src["id"] / "postings.json"
    return res, json.loads(f.read_text()) if f.exists() else None, asked, waits


class NotUsed(unittest.TestCase):
    """The owner's rule of 2026-12-22 ("Where jobs may come from" in docs/HANDOFF.md). Only the owner changes it."""

    def test_no_open_job_board_is_switched_on(self):
        on = [s["id"] for s in SOURCES.values() if s.get("enabled", True)
              and (s["adapter"] == "job_bank" or board.from_open_board(s["url"]))]
        self.assertEqual(on, [], "collect from the employer's own job site, not from Job Bank, LinkedIn or Indeed")

    def test_saved_jobs_from_job_bank_are_not_shown(self):
        base = dict(listed_now=True, closing_date=None, title="Planner", company="City of Victoria", source_id="victoria")
        urls = [jb.job_url(1), "https://www.guichetemplois.gc.ca/jobsearch/offredemploi/2", "https://ca.indeed.com/viewjob?jk=3",
                "https://careers.victoria.ca/jobs/4", "https://jobs.notindeed.com/5"]
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "jobs.json"
            f.write_text(json.dumps({"jobs": [dict(base, job_key=u, posting_url=u) for u in urls]}))
            shown = [j["posting_url"] for j in board.load_jobs(Path(tmp), date(2026, 12, 22), f)]
        self.assertEqual(shown, urls[3:])


class Parse(unittest.TestCase):
    def test_list(self):
        rows, total = jb.parse_listing(LIST)
        self.assertEqual((len(rows), total), (2, 2))
        r = rows[1]
        self.assertEqual((r["url"], r["title"], r["employer"], r["location"], r["posted_date"], r["partner"]),
                         ("https://www.jobbank.gc.ca/jobsearch/jobposting/50973865", "Indigenous affairs officer",
                          "The Regional Municipality of Durham", "Whitby (ON)", "2026-12-21", "Job Bank"))

    def test_job_posted_on_job_bank(self):
        d = jb.parse_job_page(DIRECT)
        self.assertEqual((d["title"], d["location"], d["closing_date"]),
                         ("Indigenous affairs officer", "Whitby, ON", "2027-01-11"))
        self.assertEqual(d["salary_text"], "$109,894 to $137,367 annually (To be negotiated)")
        self.assertIn("\nWork setting\nGovernment department and/or agency\n", d["text"])
        self.assertIsNone(d["application_url"])          # its "Learn more" link is only the Region's home page

    def test_learn_more_link_to_the_employers_own_posting(self):
        own = "https://careers.thunderbay.ca/careers-home/jobs?keywords=Planner"
        page = DIRECT.replace("http://www.durham.ca/", own)
        d = jb.parse_job_page(page)
        self.assertEqual((d["application_url"], d["closing_date"]), (own, "2027-01-11"))
        listing = LIST.replace("The Regional Municipality of Durham", "City of Thunder Bay")
        for link, kept in ((own, own), ("https://unknown.example/apply", None)):
            with tempfile.TemporaryDirectory() as tmp:
                _, saved, _, _ = run(SOURCES["thunderbay"], tmp, listing=listing, job=page.replace(own, link))
            self.assertEqual(saved["postings"][0]["application_url"], kept)

    def test_republished_job_keeps_the_employers_title_and_link_but_no_made_up_deadline(self):
        d = jb.parse_job_page(CIVIC)
        self.assertEqual((d["title"], d["application_url"], d["closing_date"]),
                         ("Chief Building Official", "https://www.civicjobs.ca/jobs?id=117727", None))
        self.assertIn("BC Building Code", d["text"])

    def test_a_text_job_bank_cut_says_where_the_rest_is(self):
        self.assertNotIn("first part", jb.parse_job_page(CIVIC)["text"])
        long = CIVIC.replace("BC Building Code,", "BC Building Code, " + "and more " * 60).replace("December 4, 2026", "Salary is under r")
        text = jb.parse_job_page(long)["text"]
        self.assertTrue(text.endswith("Salary is under r…\n\nJob Bank shows only the first part of this posting. "
                                      "The full posting: https://www.civicjobs.ca/jobs?id=117727"), text[-300:])

    def test_changed_layout_is_an_error_not_an_empty_board(self):
        for html in ("<html>Welcome</html>", '<span id="results-count">3</span>'):
            with self.assertRaises(jb.ParseError):
                jb.parse_listing(html)
        with self.assertRaises(jb.ParseError):
            jb.parse_job_page("<main>Welcome</main>")


class Fetch(unittest.TestCase):
    def test_only_this_employers_own_postings(self):
        with tempfile.TemporaryDirectory() as tmp:
            res, saved, asked, waits = run(SOURCES["durham"], tmp)
        self.assertEqual(res.status, "ok")
        self.assertEqual([p["title"] for p in saved["postings"]], ["Indigenous affairs officer"])   # not indeed.com's copy
        self.assertEqual((len(asked), waits), (2, [5.0]))
        with tempfile.TemporaryDirectory() as tmp:       # another employer with a similar search result
            res, saved, _, _ = run(SOURCES["thunderbay"], tmp)
        self.assertEqual((res.status, saved["postings"]), ("ok", []))

    def test_read_once_a_day_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            run(SOURCES["durham"], tmp)
            res, saved, asked, _ = run(SOURCES["durham"], tmp)
            self.assertEqual((res.status, asked, len(res.postings)), ("ok", [], 1))
            _, _, asked, _ = run(SOURCES["durham"], tmp, now="2099-01-01T00:00:00+00:00")
            self.assertEqual(len(asked), 1)              # the list again; the job page is still fresh or re-read later

    def test_a_failed_list_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            res, saved, _, _ = run(SOURCES["durham"], tmp, listing="<html></html>")
        self.assertEqual((res.status, saved), ("parse_failed", None))

    def test_without_a_firecrawl_key_nothing_is_read(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(jb.firecrawl, "api_key", return_value=""), \
                mock.patch.object(jb.firecrawl, "scrape", side_effect=AssertionError("must not be called")):
            from pipeline import fetch
            fetch._robots_cache.clear()
            res = jb.fetch_source(SOURCES["durham"], tmp, sleep=lambda s: None)
        self.assertEqual(res.status, "fetch_failed")
        self.assertIn("FIRECRAWL_API_KEY", res.message)

    def test_new_employers_run_without_a_key_leaves_them_to_collect_jobs(self):
        from pipeline import cli
        with tempfile.TemporaryDirectory() as tmp:
            for key, want in (("", ["regina"]), ("k", ["durham", "regina"])):
                with mock.patch.object(jb.firecrawl, "api_key", return_value=key):
                    got = cli.new_sources(tmp, [dict(SOURCES["durham"], enabled=True), SOURCES["regina"]])
                self.assertEqual([s["id"] for s in got], want)

    def test_robots_txt_is_followed(self):
        def fetch(url, **_):
            raise FetchError("must not be called")
        with tempfile.TemporaryDirectory() as tmp:
            res = jb.fetch_source(SOURCES["durham"], tmp, fetch_fn=fetch, robots_fn=lambda u: False, sleep=lambda s: None)
        self.assertIn("robots.txt", res.message)

    def test_jobs_are_valid_and_shown(self):
        for sid, page in (("durham", DIRECT), ("cnv", CIVIC)):
            src = SOURCES[sid]
            listing = LIST if sid == "durham" else LIST.replace("The Regional Municipality of Durham", "City of North Vancouver")
            self.assertEqual(trust.check_source(src), [])
            with tempfile.TemporaryDirectory() as tmp:
                _, saved, _, _ = run(src, tmp, listing=listing, job=page)
            self.assertEqual(len(saved["postings"]), 1)
            job = normalize.build_job(saved["postings"][0], src, saved)
            self.assertEqual(validate.validate_job(job), [])
            self.assertEqual(trust.check_job(job, src)[0], "ok")


if __name__ == "__main__":
    unittest.main()
