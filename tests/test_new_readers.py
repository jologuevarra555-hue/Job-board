"""The readers that need no per-site code: job boards with public job lists (Greenhouse, Lever, Ashby) and any site whose
job pages carry standard job data (schema.org JobPosting); the site check for them; and adding a site to sources.json.

The board answers below follow each service's published format (fields this app does not use are left out). Nothing
goes to the internet: every download is served by a fake."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from pipeline import storage
from pipeline import add_source, check_site as cs
from pipeline.cli import load_sources
from pipeline.fetch import FetchError, Fetched
from pipeline.normalize import normalize_all
from pipeline.sources import ADAPTERS, job_board_api as jb, schema_jobs as sj
from tests.test_check_site import FakeSession

ROOT = Path(__file__).resolve().parent.parent

GREENHOUSE = {"jobs": [
    {"id": 4001, "title": "Data Analyst", "absolute_url": "https://boards.greenhouse.io/acme/jobs/4001",
     "updated_at": "2026-12-01T10:00:00-05:00", "location": {"name": "Calgary, AB"},
     "departments": [{"name": "Analytics"}],
     "content": "&lt;p&gt;Join us.&lt;/p&gt;&lt;h3&gt;Qualifications&lt;/h3&gt;&lt;ul&gt;&lt;li&gt;A degree in statistics."
                "&lt;/li&gt;&lt;li&gt;2 years of experience with SQL.&lt;/li&gt;&lt;/ul&gt;"},
    {"id": 4002, "title": "Policy Researcher", "absolute_url": "https://boards.greenhouse.io/acme/jobs/4002",
     "location": {"name": "Remote"}, "departments": [], "content": "&lt;p&gt;Research policy.&lt;/p&gt;"},
], "meta": {"total": 2}}
LEVER = [
    {"id": "aaa-111", "text": "Crime Analyst", "hostedUrl": "https://jobs.lever.co/acme/aaa-111",
     "applyUrl": "https://jobs.lever.co/acme/aaa-111/apply", "createdAt": 1764547200000,
     "categories": {"location": "Edmonton, AB", "team": "Intelligence", "commitment": "Full-time"},
     "description": "<div>Analyse crime data.</div>", "descriptionPlain": "Analyse crime data.",
     "lists": [{"text": "Requirements", "content": "<li>3 years of analysis experience</li><li>Valid driver's licence</li>"}],
     "additional": "<div>We value diversity.</div>",
     "salaryRange": {"min": 70000, "max": 85000, "currency": "CAD", "interval": "per-year-salary"}},
    {"id": "bbb-222", "text": "Community Coordinator", "hostedUrl": "https://jobs.lever.co/acme/bbb-222",
     "categories": {"location": "Calgary, AB"}, "descriptionPlain": "Coordinate community programs.", "lists": []},
]
ASHBY = {"jobs": [
    {"id": "u-1", "title": "Research Associate", "jobUrl": "https://jobs.ashbyhq.com/acme/u-1",
     "applyUrl": "https://jobs.ashbyhq.com/acme/u-1/application", "location": "Vancouver, BC", "department": "Research",
     "employmentType": "FullTime", "isListed": True, "publishedAt": "2026-12-02T00:00:00Z",
     "descriptionHtml": "<p>Do research.</p><ul><li>Master's degree</li></ul>",
     "compensation": {"compensationTierSummary": "CA$60K – CA$75K"}},
    {"id": "u-2", "title": "Hidden job", "jobUrl": "https://jobs.ashbyhq.com/acme/u-2", "isListed": False,
     "descriptionPlain": "x"},
]}

JOB_PAGE = """<html><head><title>Policy Analyst</title>
<script type="application/ld+json">{"@context": "https://schema.org", "@type": "JobPosting",
 "title": "Policy Analyst", "identifier": {"@type": "PropertyValue", "name": "Example", "value": "PA-77"},
 "datePosted": "2026-12-01", "validThrough": "2026-12-31T23:59:00-07:00", "employmentType": ["FULL_TIME", "PERMANENT"],
 "hiringOrganization": {"@type": "Organization", "name": "Town of Example"},
 "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": "Red Deer", "addressRegion": "AB"}},
 "baseSalary": {"@type": "MonetaryAmount", "currency": "CAD", "value": {"@type": "QuantitativeValue", "minValue": 70000,
   "maxValue": 90000, "unitText": "YEAR"}},
 "description": "<p>Lead policy work.</p><p><strong>Qualifications</strong></p><ul><li>A degree in public policy.</li>
   <li>3 years of policy experience.</li></ul>"}</script></head><body><h1>Policy Analyst</h1></body></html>"""
NO_DATA_PAGE = "<html><body><h1>Some job</h1><p>Apply now.</p></body></html>"
CAREERS = """<html><body><h1>Careers</h1><a href="/about">About</a>
<a href="/jobs/policy-analyst-77">Policy Analyst</a><a href="/jobs/clerk-78?utm_source=x">Clerk</a>
<a href="/jobs/">All jobs</a><a href="/jobs/clerk-78/apply">Apply</a><a href="https://other.example.com/jobs/1">Elsewhere</a>
</body></html>"""
SITEMAP = """<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://careers.example.ca/</loc></url><url><loc>https://careers.example.ca/about</loc></url>
<url><loc>https://careers.example.ca/jobs/policy-analyst-77</loc><lastmod>2026-12-01</lastmod></url>
<url><loc>https://careers.example.ca/jobs/clerk-78</loc><lastmod>2026-12-02</lastmod></url></urlset>"""


def got(url, body, ctype="application/json"):
    body = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()
    return Fetched(url, url, 200, ctype, body, "sha", "2026-12-12T00:00:00+00:00")


class FakeFetch:
    def __init__(self, pages):
        self.pages, self.requested = pages, []

    def __call__(self, url, expect=None, **_):
        self.requested.append(url)
        if url not in self.pages:
            raise FetchError(f"{url}: HTTP 404", status=404)
        body = self.pages[url]
        if isinstance(body, Exception):
            raise body
        return got(url, body, "text/html" if expect == "html" else "application/json")


def allow(_url):
    return True


class TempData(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)


# ------------------------------------------------------------------ job boards
class BoardAddresses(unittest.TestCase):
    def test_board_addresses(self):
        self.assertEqual(jb.board_from_url("https://boards.greenhouse.io/acme"), ("greenhouse", "acme"))
        self.assertEqual(jb.board_from_url("https://job-boards.greenhouse.io/acme/jobs/123"), ("greenhouse", "acme"))
        self.assertEqual(jb.board_from_url("https://boards.greenhouse.io/embed/job_board?for=acme"), ("greenhouse", "acme"))
        self.assertEqual(jb.board_from_url("https://jobs.lever.co/acme/aaa-111"), ("lever", "acme"))
        self.assertEqual(jb.board_from_url("https://jobs.ashbyhq.com/acme"), ("ashby", "acme"))
        self.assertIsNone(jb.board_from_url("https://www.acme.com/careers"))
        self.assertEqual(jb.board_from_url("https://acme-inc.hirehive.com/cook-x1"), ("hirehive", "acme-inc"))
        self.assertIsNone(jb.board_from_url("https://cdn1.hirehive.com/web-components/x.js"))
        self.assertIsNone(jb.board_from_url("https://jobs.lever.co/"))

    def test_boards_embedded_in_a_careers_page(self):
        page = ('<script src="https://boards.greenhouse.io/embed/job_board/js?for=acme"></script>'
                '<a href="https://jobs.lever.co/other">x</a>')
        self.assertEqual(jb.boards_in_page(page)[0], ("greenhouse", "acme"))
        self.assertIn(("lever", "other"), jb.boards_in_page(page))

    def test_hirehive(self):
        page = ('<script src="https://cdn1.hirehive.com/web-components/x.js"></script>'
                '<hirehive-job-listing subdomain="acme-inc" take="500"></hirehive-job-listing>')
        self.assertEqual(jb.boards_in_page(page), [("hirehive", "acme-inc")])
        self.assertEqual(jb.api_url("hirehive", "acme-inc"), "https://acme-inc.hirehive.com/api/v1/jobs")
        data = {"jobs": [{"id": 7, "title": "Peer Worker", "location": "Kitchener, ON", "country": {"name": "Canada", "code": "CA"},
                          "salary": None, "description": {"html": "<p>Help out.</p><p>Closing Date: January 9, 2027</p>"},
                          "category": "Addictions", "type": {"name": "Full Time"}, "publishedDate": 1797283380,
                          "hostedUrl": "https://acme-inc.hirehive.com/peer-worker-x1"}], "nextPage": None}
        [job] = jb.parse_board("hirehive", json.dumps(data).encode())
        self.assertEqual((job["title"], job["location"], job["department"], job["employment_status"], job["posted_date"], job["closing_date"]),
                         ("Peer Worker", "Kitchener, ON", "Addictions", "Full Time", "2026-12-14", "2027-01-09"))
        with self.assertRaises(jb.ParseError):                         # a list with more pages is not taken for the whole list
            jb.parse_board("hirehive", json.dumps({**data, "nextPage": "/api/v1/jobs?page=2"}).encode())

    def test_api_addresses(self):
        self.assertEqual(jb.api_url("greenhouse", "acme"), "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true")
        self.assertEqual(jb.api_url("lever", "acme"), "https://api.lever.co/v0/postings/acme?mode=json")
        self.assertEqual(jb.api_url("ashby", "acme"),
                         "https://api.ashbyhq.com/posting-api/job-board/acme?includeCompensation=true")


class BoardData(unittest.TestCase):
    def test_greenhouse(self):
        jobs = jb.parse_board("greenhouse", json.dumps(GREENHOUSE).encode())
        self.assertEqual([j["title"] for j in jobs], ["Data Analyst", "Policy Researcher"])
        j = jobs[0]
        self.assertEqual((j["source_job_id"], j["location"], j["department"]), ("4001", "Calgary, AB", "Analytics"))
        self.assertIn("2 years of experience with SQL.", j["text"])
        self.assertNotIn("<p>", j["text"])
        self.assertIsNone(j["closing_date"])

    def test_lever(self):
        jobs = jb.parse_board("lever", json.dumps(LEVER).encode())
        j = jobs[0]
        self.assertEqual((j["title"], j["location"], j["employment_status"], j["department"]),
                         ("Crime Analyst", "Edmonton, AB", "Full-time", "Intelligence"))
        self.assertIn("Requirements\n3 years of analysis experience", j["text"])
        self.assertIn("CAD 70000 to 85000 per year", j["salary_text"])
        self.assertEqual(j["posted_date"], "2025-12-01")
        self.assertEqual(jobs[1]["text"], "Coordinate community programs.")

    def test_workable(self):
        body = (Path(__file__).parent / "fixtures" / "workable_altalink.json").read_bytes()
        first, second = jb.parse_board("workable", body)
        self.assertEqual((first["title"], first["location"], first["employment_status"], first["posted_date"], first["url"]),
                         ("Advanced Specialist - IP Networks", "Calgary, Alberta", "Full-time", "2026-12-10",
                          "https://apply.workable.com/j/4B655CEDB2"))
        self.assertIn("Job Level: ENG D", first["text"])
        self.assertIsNone(second["employment_status"])       # "Other" says nothing

    def test_french_copies_and_deadlines_in_the_text(self):                    # Export Development Canada, 2026-12-22
        def job(n, title, text):
            return {"title": title, "shortcode": str(n), "url": f"https://apply.workable.com/j/{n}", "description": text}
        jobs = jb.parse_board("workable", json.dumps({"jobs": [
            job(1, "Administrator, Corporate Communications (18 month contract) - EN 386", "Application deadline: January 4, 2027 at 12:00PM ET"),
            job(2, "Administrateur(-trice), Communications d’entreprise - FR386", "Date limite pour postuler : le 4 janvier 2027 à 12 h"),
            job(3, "696 FR - Analyste (principal(e)) des risques", "Date limite pour postuler : 14 septembre 2026"),
            job(4, "Financing Manager - EN 999", "Application Deadline: January 12th, 2027"),
            {**job(5, "Director, Mid-Market Lending - EN 220", "Application deadline: January 6, 2026"), "published_on": "2026-12-08"}]}).encode())
        self.assertEqual([j["closing_date"] for j in jobs], ["2027-01-04", "2027-01-04", "2026-09-14", "2027-01-12", None])
        self.assertEqual([j["source_job_id"] for j in jb.without_french_copies(jobs)], ["1", "3", "4", "5"])

    def test_workable_addresses(self):
        self.assertEqual(jb.board_from_url("https://apply.workable.com/altalink/?lng=en"), ("workable", "altalink"))
        self.assertIsNone(jb.board_from_url("https://apply.workable.com/j/4B655CEDB2"))     # one job, not a board

    def test_ashby_skips_unlisted_jobs(self):
        jobs = jb.parse_board("ashby", json.dumps(ASHBY).encode())
        self.assertEqual([j["title"] for j in jobs], ["Research Associate"])
        self.assertEqual(jobs[0]["salary_text"], "CA$60K – CA$75K")

    def test_changed_formats_are_errors_not_empty_lists(self):
        for platform, body in (("greenhouse", b"[]"), ("lever", b"{}"), ("ashby", b"not json"),
                               ("lever", json.dumps([{"id": "1"}]).encode())):
            with self.assertRaises(jb.ParseError, msg=platform):
                jb.parse_board(platform, body)


class BoardCollection(TempData):
    SRC = {"id": "acme", "company": "Acme", "adapter": "job_board_api", "platform": "lever", "board": "acme",
           "url": "https://jobs.lever.co/acme", "enabled": True}

    def run_with(self, body):
        return ADAPTERS["job_board_api"].fetch_source(self.SRC, self.dir, fetch_fn=FakeFetch({jb.api_url("lever", "acme"): body}),
                                                      robots_fn=allow, sleep=lambda s: None)

    def test_jobs_at_offices_abroad_are_left_out(self):                        # Export Development Canada: Seoul
        src = {**self.SRC, "platform": "workable", "canada_only": True}
        job = lambda n, city, country: {"title": f"Job {n}", "shortcode": str(n), "url": f"https://apply.workable.com/j/{n}",
                                        "description": "<p>text</p>", "city": city, "country": country}
        body = json.dumps({"jobs": [job(1, "Ottawa", "Canada"), job(2, "Seoul", "South Korea"), job(3, "", "")]}).encode()
        r = ADAPTERS["job_board_api"].fetch_source(src, self.dir, fetch_fn=FakeFetch({jb.api_url("workable", "acme"): body}),
                                                   robots_fn=allow, sleep=lambda s: None)
        self.assertTrue(r.ok, r.message)
        self.assertEqual(sorted(p["title"] for p in r.postings), ["Job 1", "Job 3"])
        self.assertNotIn("countries", json.dumps(r.postings))

    def test_collects_then_keeps_jobs_that_left(self):
        r = self.run_with(LEVER)
        self.assertTrue(r.ok, r.message)
        raw = json.loads((self.dir / "raw" / "acme" / "postings.json").read_text())
        self.assertEqual(len(raw["postings"]), 2)
        r = self.run_with(LEVER[:1])
        raw = json.loads((self.dir / "raw" / "acme" / "postings.json").read_text())
        gone = [p for p in raw["postings"] if not p["listed_now"]]
        self.assertEqual([p["title"] for p in gone], ["Community Coordinator"])

    def test_a_failed_download_changes_nothing(self):
        self.run_with(LEVER)
        before = (self.dir / "raw" / "acme" / "postings.json").read_text()
        for body in (FetchError("down", status=503), b"<html>maintenance</html>", []):
            r = self.run_with(body)
            self.assertFalse(r.ok)
            self.assertEqual((self.dir / "raw" / "acme" / "postings.json").read_text(), before)

    def test_normalizes_like_the_other_sources(self):
        self.run_with(LEVER)
        res = normalize_all(self.dir, [self.SRC])
        self.assertEqual(res.rejected, [])
        jobs = storage.read_jobs(self.dir / "normalized" / "jobs.json")["jobs"]
        j = next(x for x in jobs if x["title"] == "Crime Analyst")
        self.assertEqual((j["company"], j["location"], j["employment_status"], j["division"]),
                         ("Acme", "Edmonton, AB", "Full-time", "Intelligence"))
        self.assertIn("3 years of analysis experience", j["description"])

    def test_missing_settings_are_reported(self):
        src = dict(self.SRC, platform="workday")
        r = ADAPTERS["job_board_api"].fetch_source(src, self.dir, fetch_fn=FakeFetch({}), robots_fn=allow)
        self.assertEqual(r.status, "parse_failed")


# ------------------------------------------------------------------ standard job data (JobPosting)
class StandardJobData(unittest.TestCase):
    def test_job_page(self):
        j = sj.parse_job_page(JOB_PAGE)
        self.assertEqual((j["title"], j["source_job_id"], j["location"], j["closing_date"]),
                         ("Policy Analyst", "PA-77", "Red Deer, AB", "2026-12-31"))
        self.assertEqual(j["employment_status"], "Full Time, Permanent")
        self.assertEqual(j["salary_text"], "$70,000 to $90,000 per year")
        self.assertIn("3 years of policy experience.", j["text"])

    def test_page_without_job_data_is_an_error(self):
        with self.assertRaises(sj.ParseError):
            sj.parse_job_page(NO_DATA_PAGE)

    def test_job_links_on_a_careers_page(self):
        links = sj.job_links(CAREERS, "https://careers.example.ca/", "/jobs/")
        self.assertEqual(links, ["https://careers.example.ca/jobs/policy-analyst-77", "https://careers.example.ca/jobs/clerk-78"])
        self.assertEqual(sj.guess_job_path(sj.job_links(CAREERS, "https://careers.example.ca/", "/")), "/jobs/")

    def test_sitemap_and_index(self):
        pages, children = sj.parse_sitemap(SITEMAP)
        self.assertEqual(len(pages), 4)
        self.assertEqual(children, [])
        idx = ('<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap>'
               '<loc>https://careers.example.ca/sitemap-jobs.xml</loc></sitemap></sitemapindex>')
        self.assertEqual(sj.parse_sitemap(idx), ([], ["https://careers.example.ca/sitemap-jobs.xml"]))


class StandardJobDataCollection(TempData):
    SRC = {"id": "example", "company": "Town of Example", "adapter": "schema_jobs", "url": "https://careers.example.ca/",
           "sitemap_url": "https://careers.example.ca/sitemap.xml", "job_path": "/jobs/", "enabled": True}

    def pages(self, clerk=NO_DATA_PAGE):
        return {"https://careers.example.ca/sitemap.xml": SITEMAP,
                "https://careers.example.ca/jobs/policy-analyst-77": JOB_PAGE,
                "https://careers.example.ca/jobs/clerk-78": clerk}

    def test_reads_job_pages_once_until_they_change(self):
        f = FakeFetch(self.pages())
        r = sj.fetch_source(self.SRC, self.dir, fetch_fn=f, robots_fn=allow, sleep=lambda s: None)
        self.assertTrue(r.ok, r.message)
        raw = json.loads((self.dir / "raw" / "example" / "postings.json").read_text())
        self.assertEqual([p["title"] for p in raw["postings"]], ["Policy Analyst"])     # the clerk page had no data
        self.assertTrue((self.dir / "raw" / "example" / "failed").exists())
        f2 = FakeFetch(self.pages())
        sj.fetch_source(self.SRC, self.dir, fetch_fn=f2, robots_fn=allow, sleep=lambda s: None)
        self.assertNotIn("https://careers.example.ca/jobs/policy-analyst-77", f2.requested)   # unchanged: not re-read
        normalize_all(self.dir, [self.SRC])
        jobs = storage.read_jobs(self.dir / "normalized" / "jobs.json")["jobs"]
        self.assertEqual((jobs[0]["closing_date"], jobs[0]["location"]), ("2026-12-31", "Red Deer, AB"))

    def test_sitemap_that_stamps_every_job_with_its_own_time(self):
        # Walmart Canada's sitemap gives every job the time the sitemap was made, new each day
        src = {**self.SRC, "sitemap_lastmod_unreliable": True, "refresh_hours": 24 * 3650}   # the fake pages are dated 2026-12-12
        day1 = self.pages()
        sj.fetch_source(src, self.dir, fetch_fn=FakeFetch(day1), robots_fn=allow, sleep=lambda s: None)
        day2 = {**day1, src["sitemap_url"]: SITEMAP.replace("<lastmod>", "<lastmod>2027-01-0")}
        f2 = FakeFetch(day2)
        sj.fetch_source(src, self.dir, fetch_fn=f2, robots_fn=allow, sleep=lambda s: None)
        self.assertNotIn("https://careers.example.ca/jobs/policy-analyst-77", f2.requested)   # read within refresh_hours: kept
        f3 = FakeFetch(day2)
        sj.fetch_source(self.SRC, self.dir, fetch_fn=f3, robots_fn=allow, sleep=lambda s: None)
        self.assertIn("https://careers.example.ca/jobs/policy-analyst-77", f3.requested)      # default: trusts the times

    def test_safety_limit_can_be_raised(self):
        r = sj.fetch_source({**self.SRC, "max_jobs": 1}, self.dir, fetch_fn=FakeFetch(self.pages()), robots_fn=allow,
                            sleep=lambda s: None)
        self.assertEqual(r.status, "parse_failed")
        self.assertIn("safety limit of 1", r.message)

    def test_from_links_on_the_careers_page(self):
        src = {k: v for k, v in self.SRC.items() if k != "sitemap_url"}
        f = FakeFetch({**self.pages(clerk=JOB_PAGE.replace("PA-77", "CL-78")), "https://careers.example.ca/": CAREERS})
        r = sj.fetch_source(src, self.dir, fetch_fn=f, robots_fn=allow, sleep=lambda s: None)
        self.assertTrue(r.ok, r.message)
        self.assertNotIn("https://careers.example.ca/jobs/clerk-78/apply", f.requested)

    def test_no_readable_job_data_changes_nothing(self):
        f = FakeFetch({**self.pages(), "https://careers.example.ca/jobs/policy-analyst-77": NO_DATA_PAGE})
        r = sj.fetch_source(self.SRC, self.dir, fetch_fn=f, robots_fn=allow, sleep=lambda s: None)
        self.assertEqual(r.status, "parse_failed")
        self.assertFalse((self.dir / "raw" / "example" / "postings.json").exists())


# ------------------------------------------------------------------ the site check
def bytes_pages(pages):
    return {u: (b if isinstance(b, bytes) else (b if isinstance(b, str) else json.dumps(b)).encode()) for u, b in pages.items()}


class CheckNewKinds(unittest.TestCase):
    def test_lever_board_is_full_with_an_entry(self):
        s = FakeSession(bytes_pages({"https://jobs.lever.co/acme": "<html>Acme jobs</html>",
                                     jb.api_url("lever", "acme"): LEVER}))
        r = cs.check_site("https://jobs.lever.co/acme", "Acme", session=s)
        self.assertEqual(r["result"], "full", r["problems"])
        self.assertEqual(r["source_entry"]["adapter"], "job_board_api")
        self.assertEqual((r["source_entry"]["platform"], r["source_entry"]["board"]), ("lever", "acme"))
        self.assertEqual(r["jobs_listed"], 2)
        self.assertIn("sources.json entry", cs.render(r))

    def test_board_embedded_in_an_employer_page(self):
        page = '<html><script src="https://boards.greenhouse.io/embed/job_board/js?for=acme"></script></html>'
        s = FakeSession(bytes_pages({"https://www.acme.com/careers": page, jb.api_url("greenhouse", "acme"): GREENHOUSE}))
        r = cs.check_site("https://www.acme.com/careers", "Acme", session=s)
        self.assertEqual((r["result"], r["platform"]), ("full", "greenhouse"))

    def test_unknown_board_name(self):
        s = FakeSession(bytes_pages({"https://jobs.lever.co/nobody": "<html></html>"}))
        r = cs.check_site("https://jobs.lever.co/nobody", "", session=s)
        self.assertNotEqual(r["result"], "full")
        self.assertNotIn("source_entry", r)

    def test_site_with_standard_job_data(self):
        s = FakeSession(bytes_pages({"https://careers.example.ca/": CAREERS,
                                     "https://careers.example.ca/jobs/policy-analyst-77": JOB_PAGE,
                                     "https://careers.example.ca/jobs/clerk-78": JOB_PAGE.replace("PA-77", "CL-78")}))
        r = cs.check_site("https://careers.example.ca/", "Town of Example", session=s)
        self.assertEqual((r["result"], r["platform"]), ("full", "schema"), r["problems"])
        self.assertEqual(r["source_entry"]["job_path"], "/jobs/")
        self.assertEqual(r["source_entry"]["id"], "town-of-example")

    def test_job_data_found_through_the_sitemap(self):
        s = FakeSession(bytes_pages({"https://careers.example.ca/": "<html><div id=app></div></html>",
                                     "https://careers.example.ca/sitemap.xml": SITEMAP,
                                     "https://careers.example.ca/jobs/policy-analyst-77": JOB_PAGE,
                                     "https://careers.example.ca/jobs/clerk-78": JOB_PAGE}))
        r = cs.check_site("https://careers.example.ca/", "Town of Example", session=s)
        self.assertEqual(r["result"], "full", r["problems"])
        self.assertEqual(r["source_entry"]["sitemap_url"], "https://careers.example.ca/sitemap.xml")

    def test_job_pages_without_data_are_not_supported(self):
        s = FakeSession(bytes_pages({"https://careers.example.ca/": CAREERS,
                                     "https://careers.example.ca/jobs/policy-analyst-77": NO_DATA_PAGE,
                                     "https://careers.example.ca/jobs/clerk-78": NO_DATA_PAGE}))
        r = cs.check_site("https://careers.example.ca/", "", session=s)
        self.assertEqual(r["result"], "pending")
        self.assertNotIn("source_entry", r)


# ------------------------------------------------------------------ adding to sources.json
class AddSource(TempData):
    def setUp(self):
        super().setUp()
        shutil.copy(ROOT / "sources.json", self.dir / "sources.json")

    def report(self, result="full", platform="lever", entry=None):
        return {"name": "Acme", "result": result, "label": cs.RESULTS[result][0], "message": cs.RESULTS[result][1], "platform": platform,
                "url": "https://jobs.lever.co/acme", "final_url": None, "checked_at": "x", "app_version": None,
                "signals": {}, "job_posting_data": 0, "jobs_listed": 2, "samples": [], "problems": [], "steps": [],
                "work_needed": "", **({"source_entry": entry} if entry else {})}

    def run_main(self, report, *args):
        out = []
        code = add_source.main(["https://jobs.lever.co/acme", "--name", "Acme", *args], root=self.dir,
                               check=lambda u, n: report, say=out.append)
        return code, "\n".join(out)

    def test_adds_a_checked_site(self):
        entry = jb.source_entry("lever", "acme", "Acme", "https://jobs.lever.co/acme")
        code, out = self.run_main(self.report(entry=entry), "--location", "Calgary, AB")
        self.assertEqual(code, 0, out)
        added = load_sources(self.dir)["acme"]
        self.assertEqual((added["adapter"], added["default_location"]), ("job_board_api", "Calgary, AB"))
        code, out = self.run_main(self.report(entry=dict(entry)))
        self.assertEqual(code, 2)
        self.assertIn("already in sources.json", out)

    def test_ids_never_clash(self):
        entry = {"id": "edmonton", "company": "Other", "adapter": "schema_jobs", "url": "https://x.example/", "job_path": "/job/"}
        code, _ = self.run_main(self.report(platform="schema", entry=entry))
        self.assertEqual(code, 0)
        self.assertIn("edmonton-2", load_sources(self.dir))

    def test_nothing_added_without_a_ready_reader(self):
        before = (self.dir / "sources.json").read_text()
        for rep in (self.report("pending", None), self.report("full", "phenom"), self.report("listings_only", "lever")):
            code, out = self.run_main(rep)
            self.assertEqual(code, 2, out)
        self.assertEqual((self.dir / "sources.json").read_text(), before)


if __name__ == "__main__":
    unittest.main()
