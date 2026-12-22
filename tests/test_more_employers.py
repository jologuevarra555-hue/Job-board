"""The readers added on 2026-12-14: CFSEU-BC, the Legislative Assembly of Alberta, Alberta Health Services, CAMH and GC
Jobs (Government of Canada), checked against their real pages saved that day (tests/fixtures/), and the saving rules
they share (pipeline/sources/listed_jobs.py). No network: every request is answered from the fixtures."""
import html
import os
import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from pipeline import board
from pipeline.fetch import FetchError, Fetched
from pipeline.sources import (ADAPTERS, ahs_careers, assembly_ab, camh_oracle, cfseu_wordpress, gc_jobs,
                              listed_jobs)

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
SOURCES = {s["id"]: s for s in json.loads((ROOT / "sources.json").read_text())["sources"]}


def fx(name) -> bytes:
    return (FIX / name).read_bytes()


def answer(body, url="https://x/", ctype="text/html"):
    return Fetched(url, url, 200, ctype, body, "sha", "2026-12-14T12:00:00+00:00")


class Cfseu(unittest.TestCase):
    def test_posts_give_full_text_deadline_and_salary(self):
        rows = cfseu_wordpress.parse_posts(fx("cfseu_posts.json"))
        self.assertEqual(len(rows), 2)
        info = next(r for r in rows if "Information Officer" in r["title"])
        self.assertEqual(info["title"], "Information Officer – CRRU")        # "Expires ..." moved out of the title
        self.assertEqual(info["closing_date"], "2026-12-26")
        self.assertIn("$80,964.00", info["salary_text"])
        self.assertGreater(len(info["text"]), 1000)
        self.assertTrue(info["url"].startswith("https://cfseu.bc.ca/"))

    def test_when_the_data_feed_is_unreadable_the_ordinary_pages_are_read(self):
        def fetch(url, **kw):
            if "wp-json" in url:
                return answer(b"<html>Just a moment...</html>", url)
            if "category" in url:
                return answer(fx("cfseu_category.html"), url)
            return answer(fx("cfseu_post.html"), url)
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"FIRECRAWL_API_KEY": ""}):
            r = cfseu_wordpress.fetch_source(SOURCES["cfseu"], d, fetch_fn=fetch, robots_fn=lambda u: True,
                                             sleep=lambda s: None)
            self.assertEqual(r.status, "ok", r.message)
            self.assertIn("ordinary pages", r.message)
            self.assertEqual(len(r.postings), 2)
            self.assertTrue(all(p["document_text"] for p in r.postings))

    def test_robot_check_then_firecrawl_reads_the_same_data(self):
        check = b'<html><head><meta http-equiv="refresh" content="0;/.well-known/sgcaptcha/?r=%2Fwp-json%2F"></head></html>'
        asked = []

        def scrape(url, raw=False):
            asked.append((url, raw))
            wrapped = b"<html><body><pre>" + html.escape(fx("cfseu_posts.json").decode()).encode() + b"</pre></body></html>"
            return answer(wrapped, url)
        with tempfile.TemporaryDirectory() as d:
            r = cfseu_wordpress.fetch_source(SOURCES["cfseu"], d, fetch_fn=lambda u, **k: answer(check, u),
                                             robots_fn=lambda u: True, sleep=lambda s: None, scrape_fn=scrape)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(len(r.postings), 2)
        self.assertEqual(len(asked), 1)
        self.assertTrue(asked[0][1] and "wp-json" in asked[0][0])

    def test_bad_data_is_a_parse_error(self):
        with self.assertRaises(listed_jobs.ParseError):
            cfseu_wordpress.parse_posts(b'{"code": "rest_no_route"}')


class Assembly(unittest.TestCase):
    URL = "https://www.assembly.ab.ca/about/careers/current-opportunities"

    def test_no_open_jobs_is_an_empty_list_not_an_error(self):
        self.assertEqual(assembly_ab.parse_listing(fx("assembly_current.html").decode(), self.URL), [])

    def test_a_job_link_is_read(self):
        html = fx("assembly_current.html").decode().replace(
            "However, there are no open job opportunities at the LAO at this time.",
            '<a href="/docs/default-source/careers/research-officer.pdf">Research Officer</a>')
        rows = assembly_ab.parse_listing(html, self.URL)
        self.assertEqual([r["title"] for r in rows], ["Research Officer"])
        self.assertEqual(rows[0]["url"], "https://www.assembly.ab.ca/docs/default-source/careers/research-officer.pdf")

    def test_an_unknown_layout_stops_the_run(self):
        html = fx("assembly_current.html").decode().replace("there are no open job opportunities", "see below")
        with self.assertRaises(listed_jobs.ParseError):
            assembly_ab.parse_listing(html, self.URL)


class Ahs(unittest.TestCase):
    def test_list_page(self):
        rows, total = ahs_careers.parse_listing(fx("ahs_search.html").decode(), SOURCES["ahs"]["url"])
        self.assertEqual(total, 1160)
        self.assertEqual(len(rows), 10)
        self.assertEqual(rows[0]["title"], "Physiotherapist II")
        self.assertEqual(rows[0]["location"], "Mayerthorpe, AB")
        self.assertEqual(rows[0]["department"], "Mayerthorpe Health Centre")

    def test_job_page(self):
        job = ahs_careers.parse_job_page(fx("ahs_job.html").decode(), "x")
        self.assertEqual(job["closing_date"], "2027-01-07")
        self.assertEqual(job["employment_status"], "Regular Full Time")
        self.assertEqual(job["salary_text"], "$44.93 to $59.68 per hour")
        self.assertIn("Required Qualifications", job["text"])

    def test_read_as_a_browser_by_owner_decision(self):
        self.assertIs(SOURCES["ahs"]["enabled"], True)
        self.assertIs(SOURCES["ahs"]["browser_identity"], True)
        self.assertIn("robots.txt is still honoured", SOURCES["ahs"]["browser_identity_note"])


class Camh(unittest.TestCase):
    def test_list_and_details(self):
        rows, total = camh_oracle.parse_list(fx("camh_list.json"), lambda j: f"https://h/job/{j}")
        self.assertEqual((total, len(rows)), (48, 48))
        self.assertEqual(rows[0]["location"], "Toronto, ON")
        job = camh_oracle.parse_detail(fx("camh_job.json"))
        self.assertEqual(job["closing_date"], "2026-12-31")
        self.assertEqual(job["employment_status"], "Full Time Contract No Benefits")
        self.assertIn("Qualifications", job["text"])

    def test_the_whole_run_reads_every_job_once(self):
        calls = []

        def fetch(url, **kw):
            calls.append(url)
            return answer(fx("camh_list.json") if "JobRequisitions?" in url else fx("camh_job.json"), url, "application/json")
        with tempfile.TemporaryDirectory() as d:
            r = camh_oracle.fetch_source(SOURCES["camh"], d, fetch_fn=fetch, robots_fn=lambda u: True,
                                         sleep=lambda s: None)
            self.assertEqual(r.status, "ok", r.message)
            self.assertEqual(len(calls), 49)
            again = camh_oracle.fetch_source(SOURCES["camh"], d, fetch_fn=fetch, robots_fn=lambda u: True,
                                             sleep=lambda s: None)
            self.assertEqual(again.status, "ok")
            self.assertEqual(len(calls), 50)              # second run: the list only, every job page is still fresh


class GcJobs(unittest.TestCase):
    def test_results_page(self):
        rows, total = gc_jobs.parse_results(fx("gcjobs_results.html").decode())
        self.assertEqual((total, len(rows)), (461, 20))
        r = rows[0]
        self.assertEqual(r["url"], "https://emploisfp-psjobs.cfp-psc.gc.ca/psrs-srfp/applicant/page1800?poster=2487776")
        self.assertEqual((r["closing_date"], r["department"], r["location"]),
                         ("2026-12-13", "Defence Construction Canada", "Ottawa (Ontario)"))
        self.assertEqual(r["salary_text"], "$51,566 to $67,035")

    def test_poster(self):
        job = gc_jobs.parse_poster(fx("gcjobs_poster.html").decode())
        self.assertEqual(job["title"], "Intermediate Engineer, Operations & Training")
        self.assertEqual(job["classification"], "EN-ENG-04")
        self.assertIn("Reference number: CSA26J-174308-000137", job["text"])
        self.assertIn("Hiring organization contact", job["text"])
        self.assertNotIn("On this page", job["text"])

    def test_a_job_advertised_elsewhere_is_followed(self):
        self.assertEqual(gc_jobs.parse_poster(fx("gcjobs_poster_external.html").decode()),
                         {"external_url": "https://phh.tbe.taleo.net/phh04/ats/careers/v2/viewRequisition"
                                          "?org=DEFENCECONSTRUCTIONCANADA&cws=47&rid=8453"})
        outside = "<html><body><main><h1>Administrative Assistant</h1><p>" + "Duties and requirements. " * 30 + \
                  "</p></main></body></html>"

        def fetch(url, **kw):
            if "taleo" in url:
                return answer(outside.encode(), url)
            if "poster=" in url:
                return answer(fx("gcjobs_poster_external.html"), url)
            return answer(fx("gcjobs_results.html"), url)
        src = dict(SOURCES["gcjobs"], max_pages_per_run=1)
        with tempfile.TemporaryDirectory() as d:
            r = gc_jobs.fetch_source(src, d, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            self.assertEqual(r.status, "ok", r.message)
            saved = json.loads((Path(d) / "raw" / "gcjobs" / "postings.json").read_text())["postings"]
            read = [p for p in saved if p["document_text"]]
            self.assertEqual(len(read), 1)
            self.assertIn("advertised on the department's own site", read[0]["document_text"])
            self.assertIn("taleo.net", read[0]["application_url"])
            self.assertIn("waiting for the next run", r.message)
            self.assertIn("could not be read", r.message)        # page 2 of the list was the same page: incomplete

    def test_no_robots_file_means_no_rules(self):
        def robots(url):
            raise FetchError("Remote end closed connection without response")
        with tempfile.TemporaryDirectory() as d:
            r = gc_jobs.fetch_source(dict(SOURCES["gcjobs"], max_pages_per_run=0), d,
                                     fetch_fn=lambda u, **k: answer(fx("gcjobs_results.html"), u),
                                     robots_fn=robots, sleep=lambda s: None)
            self.assertEqual(r.status, "ok", r.message)


class SavingRules(unittest.TestCase):
    SRC = {"id": "t", "company": "T", "url": "https://t/", "max_pages_per_run": 2}

    def rows(self, n):
        return [{"url": f"https://t/{i}", "job_id": str(i), "title": f"Job {i}"} for i in range(n)]

    def test_a_large_site_fills_in_over_runs_and_closed_jobs_are_kept(self):
        read = lambda r: {"text": f"text of {r['title']}"}       # noqa: E731
        with tempfile.TemporaryDirectory() as d:
            listed_jobs.save(self.SRC, d, self.rows(5), read=read)
            listed_jobs.save(self.SRC, d, self.rows(5), read=read)
            r = listed_jobs.save(self.SRC, d, self.rows(5), read=read)
            self.assertEqual(r.message.split(",")[2].strip(), "0 still without text")
            r = listed_jobs.save(self.SRC, d, self.rows(4), read=read)
            gone = [p for p in r.postings if not p["listed_now"]]
            self.assertEqual([p["title"] for p in gone], ["Job 4"])
            self.assertTrue(gone[0]["document_text"])

    def test_jobs_to_leave_out_are_never_opened_and_come_off_the_board(self):
        opened = []
        with tempfile.TemporaryDirectory() as d:
            listed_jobs.save(self.SRC, d, self.rows(3))
            r = listed_jobs.save(dict(self.SRC, skip_titles="JOB [12]"), d, self.rows(3), read=lambda r: opened.append(r["title"]) or {})
        self.assertEqual([p["title"] for p in r.postings if p["listed_now"]], ["Job 0"])
        self.assertEqual(opened, ["Job 0"])

    def test_an_incomplete_list_marks_nothing_gone(self):
        with tempfile.TemporaryDirectory() as d:
            listed_jobs.save(self.SRC, d, self.rows(3))
            r = listed_jobs.save(self.SRC, d, self.rows(1), complete=False)
            self.assertTrue(all(p["listed_now"] for p in r.postings))

    def test_a_failed_page_keeps_the_old_text(self):
        def fail(r):
            raise FetchError("HTTP 500")
        with tempfile.TemporaryDirectory() as d:
            listed_jobs.save(self.SRC, d, [dict(self.rows(1)[0], text="the posting")])
            src = dict(self.SRC, refresh_hours=0)
            r = listed_jobs.save(src, d, self.rows(1), read=fail)
            self.assertEqual(r.postings[0]["document_text"], "the posting")
            self.assertEqual(r.postings[0]["retrieval_error"], "HTTP 500")


class Registered(unittest.TestCase):
    def test_every_new_source_has_a_reader_and_a_board_name(self):
        for sid in ("cfseu", "assembly", "ahs", "camh", "gcjobs"):
            self.assertIn(SOURCES[sid]["adapter"], ADAPTERS)
            self.assertIn(sid, board.NAMES)

    def test_places(self):
        self.assertEqual(board.split_places("Ottawa (Ontario); Gatineau (Québec)", "gcjobs"), ["Ottawa", "Gatineau"])
        self.assertEqual(board.split_places("Toronto, ON", "camh"), ["Toronto"])
        self.assertEqual(board.split_places("Mayerthorpe, AB", "ahs"), ["Mayerthorpe"])


if __name__ == "__main__":
    unittest.main()
