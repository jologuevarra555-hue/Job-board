"""pipeline/sources/peoplesoft_cg.py: PeopleSoft Candidate Gateway "View All Jobs" list + job pages (Winnipeg, Surrey,
Metro Vancouver, CBE, EPSB). The job page is the City of Calgary's saved real page (same PeopleSoft layout)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import locations
from pipeline.fetch import FetchError, Fetched
from pipeline.sources import ADAPTERS, peoplesoft_cg as ps

FIX = Path(__file__).parent / "fixtures"
JOB_PAGE = (FIX / "calgary_job_315418.html").read_text(encoding="utf-8")
SRC = {"id": "winnipeg", "company": "City of Winnipeg", "adapter": "peoplesoft_cg", "host": "careers.winnipeg.ca",
       "site": "cgext", "node": "HRMS", "site_id": "1", "url": "https://careers.winnipeg.ca/x",
       "official_domain": "winnipeg.ca"}


def row(i, jid, title, opened="12/18/2026", closes=""):
    return (f'<span id="SCH_JOB_TITLE${i}">{title}</span><span id="HRS_APP_JBSCH_I_HRS_JOB_OPENING_ID${i}">{jid}</span>'
            f'<span id="LOCATION${i}">Winnipeg Fleet Mgmt Agency</span>'
            f'<span id="HRS_APP_JBSCH_I_HRS_DEPT_DESCR${i}">FM-Manufacturing Shop</span>'
            f'<span id="JOB_FAMILY_LABEL${i}">Trades</span><span id="SCH_OPENED${i}">{opened}</span>'
            f'<span id="HRS_CLS_DT_DESCR${i}">{closes}</span>')


LIST = ("<html><body><div>2 jobs found.</div>" + row(0, "315418", "Capital Grant Consultant", closes="01/14/2027")
        + row(1, "999", "Welder") + "</body></html>")


class PeopleSoftCG(unittest.TestCase):
    def test_registered(self):
        self.assertIs(ADAPTERS["peoplesoft_cg"], ps)

    def test_addresses(self):
        self.assertEqual(ps.list_url(SRC), "https://careers.winnipeg.ca/psc/cgext/EMPLOYEE/HRMS/c/HRS_HRAM_FL."
                                           "HRS_CG_SEARCH_FL.GBL?Page=HRS_APP_SCHJOB_FL&Action=U&FOCUS=Applicant&SiteId=1")
        self.assertTrue(ps.job_url(SRC, "7").endswith("Page=HRS_APP_JBPST_FL&Action=U&FOCUS=Applicant&SiteId=1"
                                                      "&JobOpeningId=7&PostingSeq=1"))

    def test_listing(self):
        rows, total = ps.parse_listing(LIST, lambda j: "u" + j)
        self.assertEqual(total, 2)
        r = rows[0]
        self.assertEqual((r["job_id"], r["title"], r["department"], r["category"], r["posted_date"], r["closing_date"]),
                         ("315418", "Capital Grant Consultant", "FM-Manufacturing Shop", "Trades", "2026-12-18",
                          "2027-01-14"))
        self.assertIsNone(rows[1]["closing_date"])

    def test_changed_page_is_an_error_not_an_empty_list(self):
        with self.assertRaises(ps.ParseError):
            ps.parse_listing("<html>An error has occurred</html>", str)

    def test_fetch_source_reads_only_the_list_and_job_pages(self):
        asked = []

        def get(url, **kw):
            asked.append(url)
            if "Page=HRS_APP_SCHJOB_FL" in url:
                body = LIST
            elif "JobOpeningId=315418&PostingSeq=2" in url:
                body = JOB_PAGE                       # posted again: posting 1 is the search page, not the job
            elif "JobOpeningId=315418" in url:
                body = "<html>Search Jobs</html>"
            else:
                raise FetchError(f"{url}: HTTP 500", status=500)
            return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-21T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = ps.fetch_source(SRC, tmp, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None)
            self.assertEqual(r.status, "ok", r.message)
            saved = {p["source_job_id"]: p for p in
                     json.loads((Path(tmp) / "raw" / "winnipeg" / "postings.json").read_text())["postings"]}
        self.assertEqual(saved["315418"]["title"], "Capital Grant Consultant")
        self.assertIn("As a Grant Consultant", saved["315418"]["document_text"])
        self.assertEqual(saved["315418"]["structured"]["closing_date"], "2026-10-26")      # the page's own Apply By
        self.assertTrue(saved["315418"]["application_url"].endswith("JobOpeningId=315418&PostingSeq=2"))
        self.assertTrue(saved["999"]["retrieval_error"])                                   # kept, error recorded
        self.assertTrue(all("Page=HRS_APP_SCHJOB_FL" in u or "Page=HRS_APP_JBPST_FL" in u for u in asked))

    def test_school_boards_are_placed_in_their_city(self):
        self.assertEqual(locations.resolve("epsb", "Bannerman", ""), ({"AB": ["Edmonton"]}, False))
        self.assertEqual(locations.resolve("cbe", "Highfield Building", ""), ({"AB": ["Calgary"]}, False))

    def test_year_first_dates(self):
        self.assertEqual(ps.us_date("2027/01/24"), "2027-01-24")
        self.assertEqual(ps.us_date("01/24/2027"), "2027-01-24")
        self.assertIsNone(ps.us_date("Open Until Filled"))


WESTERN = {**SRC, "id": "western", "company": "Western University", "host": "recruit.uwo.ca", "site": "hrprdwebER",
           "node": "HRMS", "official_domain": "uwo.ca", "browser_list": True,
           "list_fields": {"department": "WHR_JO_POST_WRK_WHR_DEPT_DESCR",
                           "category": "WHR_JO_POST_WRK_WHR_EMPL_GROUP"},
           "job_fields": {"position_type": "UWO_TYPE", "salary": ["UWO_LO", "UWO_HI"]}}


def wrow(i, jid):
    return (f'<span id="SCH_JOB_TITLE${i}">Job {jid}</span><span id="HRS_APP_JBSCH_I_HRS_JOB_OPENING_ID${i}">{jid}</span>'
            f'<span id="WHR_JO_POST_WRK_WHR_DEPT_DESCR${i}">Library</span>'
            f'<span id="WHR_JO_POST_WRK_WHR_EMPL_GROUP${i}">Non Union</span>'
            f'<span id="HRS_CLS_DT_DESCR${i}">2027/01/24</span>')


class SitesWithTheirOwnFields(unittest.TestCase):
    """Western University: its own field names, and a list that loads more rows as you scroll (read with the browser)."""

    def run_western(self, render):
        short = "<html><div>3 jobs found.</div>" + wrow(0, "315418") + "</html>"
        job = JOB_PAGE.replace("</body>", '<div id="win0divUWO_LOlbl">Hourly Rate</div><span id="UWO_LO">$32.70</span>'
                                          '<span id="UWO_HI">$42.70</span><span id="UWO_TYPE">Contract</span></body>')

        def get(url, **kw):
            body = short if "Page=HRS_APP_SCHJOB_FL" in url else (job if "315418" in url else JOB_PAGE)
            return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-21T00:00:00+00:00")
        tmp = tempfile.mkdtemp()
        r = ps.fetch_source(WESTERN, tmp, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None, render=render)
        saved = json.loads((Path(tmp) / "raw" / "western" / "postings.json").read_text())["postings"]
        return r, {p["source_job_id"]: p for p in saved}

    def test_browser_reads_the_whole_list(self):
        asked = []

        def render(url, **kw):
            asked.append((url, kw))
            return ["<html><div>3 jobs found.</div>" + wrow(0, "315418") + wrow(1, "2") + wrow(2, "3") + "</html>"]
        r, saved = self.run_western(render)
        self.assertEqual(set(saved), {"315418", "2", "3"})
        self.assertEqual(asked[0][0], ps.list_url(WESTERN))
        self.assertIn("scroll_rows", asked[0][1])
        s = saved["315418"]["structured"]
        self.assertEqual(s["category"], "Non Union")
        rows, _ = ps.parse_listing(wrow(0, "7"), str, WESTERN["list_fields"])
        self.assertEqual((rows[0]["department"], rows[0]["closing_date"]), ("Library", "2027-01-24"))
        self.assertEqual(s["position_type"], "Contract")
        extras = ps._job_extras('<div id="win0divUWO_LOlbl">Hourly Rate</div><span id="UWO_LO">$32.70</span>'
                                '<span id="UWO_HI">$42.70</span>', WESTERN["job_fields"])
        self.assertEqual(extras, {"salary_text": "Hourly Rate: $32.70 to $42.70"})

    def test_without_the_browser_the_short_list_is_kept_and_nothing_closed(self):
        def render(url, **kw):
            raise FetchError("the browser reader is not installed")
        r, saved = self.run_western(render)
        self.assertEqual(set(saved), {"315418"})
        self.assertIn("1 of the 3", r.message)
        self.assertIn("browser could not read", r.message)

    def test_western_is_in_london(self):
        self.assertEqual(locations.LOCAL["western"], "London ON")


class JobsOpenedFromTheList(unittest.TestCase):
    """TransLink: some jobs' own addresses answer with the job list again; the owner allowed pressing them (2026-12-22)."""
    SOURCE = {**SRC, "id": "translink", "company": "TransLink", "browser_jobs": True, "max_posting_seq": 1}
    LIST = "<html><div>4 jobs found.</div>" + "".join(wrow(i, str(j)) for i, j in enumerate((11, 12, 13, 14))) + "</html>"

    @staticmethod
    def job(jid):
        return JOB_PAGE.replace("315418", str(jid))

    def go(self, walk, direct=()):
        test, self.asked, self.closed = self, [], []

        class Visit:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                test.closed.append(1)

            def open_each(self, url, **kw):
                test.asked.append(kw["row"])
                yield from walk(int(kw["row"].rstrip('"]').rpartition("_")[2]))

        def get(url, **kw):
            jid = url.partition("JobOpeningId=")[2].partition("&")[0]
            body = self.job(jid) if jid in direct else self.LIST
            return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-22T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as d:
            r = ps.fetch_source(self.SOURCE, d, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None, visit=Visit)
            saved = json.loads((Path(d) / "raw" / "translink" / "postings.json").read_text())["postings"]
        return r, {p["source_job_id"]: p for p in saved}

    def test_one_walk_reads_the_jobs_that_do_not_open_by_address(self):
        steps = []

        def walk(first):
            for jid in (11, 12, 13, 14)[first:]:
                steps.append(jid)
                yield self.job(jid)
        r, saved = self.go(walk, direct=("11", "14"))
        self.assertTrue(all(p["document_text"] for p in saved.values()), r.message)
        self.assertEqual((self.asked, steps, self.closed), (['[id="HRS_AGNT_RSLT_I$0_row_1"]'], [12, 13], [1]))

    def test_no_browser_when_every_job_opens(self):
        self.go(lambda first: iter(()), direct=("11", "12", "13", "14"))
        self.assertEqual((self.asked, self.closed), ([], []))

    def test_a_walk_that_ends_early_keeps_the_rest_for_the_next_run(self):
        r, saved = self.go(lambda first: iter([self.job(11), self.job(12)]))
        self.assertEqual([bool(saved[j]["document_text"]) for j in ("11", "12", "13", "14")], [True, True, False, False])
        self.assertIn("Next Job", saved["13"]["retrieval_error"])
        self.assertTrue(all(p["listed_now"] for p in saved.values()))
        self.assertEqual(self.closed, [1])



class PeelPolice(unittest.TestCase):
    """The job pages do not show the job ID in its own field: it stands in a table inside the text, with the pay (2026-12-23)."""
    PAGE = ('<span id="HRS_SCH_WRK2_POSTING_TITLE">Recruiter</span><span id="HRS_SCH_PSTDSC_DESCRLONG$0"><table>'
            '<tr><td><strong>Posting Title:</strong></td><td>Recruiter</td><td><strong>Department:</strong></td><td>Recruitment</td></tr>'
            '<tr><td><strong>Status:</strong></td><td>Temporary, Full-Time</td><td><strong>Hourly Range</strong></td><td>$35.46 - $55.61</td></tr>'
            '<tr><td><strong>Job Id:</strong></td><td>501178</td><td><strong>Additional Info:</strong></td><td></td></tr></table></span>'
            '<span id="HRS_SCH_PSTDSC_DESCRLONG$1"><p>Run the whole recruitment.</p></span>')

    def test_the_table_of_facts(self):
        job = ps.read_job(self.PAGE, "501178", None, "Recruiter")
        self.assertEqual({k: job[k] for k in ("source_job_id", "title", "employment_status", "salary_text")}, {
            "source_job_id": "501178", "title": "Recruiter", "employment_status": "Temporary, Full-Time",
            "salary_text": "Hourly Range: $35.46 - $55.61"})
        self.assertEqual(job["text"].split("\n"), ["Posting Title: Recruiter", "Department: Recruitment", "Status: Temporary, Full-Time",
                                                   "Hourly Range: $35.46 - $55.61", "Job Id: 501178", "Run the whole recruitment."])

    def test_it_must_be_the_right_job(self):
        with self.assertRaises(ps.ParseError):                                          # another job's page
            ps.read_job(self.PAGE, "501094", None, "Recruiter")
        plain = self.PAGE.replace("Job Id:", "Grade:")                                  # no job ID anywhere: the title decides
        self.assertEqual(ps.read_job(plain, "501178", None, "Recruiter")["source_job_id"], "501178")
        with self.assertRaises(ps.ParseError):
            ps.read_job(plain, "501178", None, "Architect")
        with self.assertRaises(ps.calgary_peoplesoft.ParseError):                       # every other site still has to show it
            ps.read_job(self.PAGE, "501178")

    def test_the_department_is_not_a_place(self):
        rows, _ = ps.parse_listing(LIST, str, {"location": "NO_TOWN_IN_THE_LIST"})
        self.assertIsNone(rows[0]["location"])


if __name__ == "__main__":
    unittest.main()
