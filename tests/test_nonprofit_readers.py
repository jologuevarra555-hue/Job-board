"""Readers written for the non-profits: EasyApply, organizations' own pages, and JazzHR pages without job data
(real pages of 2026-12-22, trimmed)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import FetchError, Fetched
from pipeline.sources import ADAPTERS, beaumont_jazzhr, easyapply, own_pages

FIX = Path(__file__).parent / "fixtures"
LONG = "<p>" + "Provides care and support to residents. " * 8 + "</p>"


def run(module, source, pages):
    """Runs a reader on {address: page or HTTP status}; any other address fails the test."""
    asked = []

    def fetch(url, **_):
        asked.append(url)
        page = pages[url]
        if isinstance(page, int):
            raise FetchError(f"{url}: HTTP {page}", status=page)
        return Fetched(url, url, 200, "text/html", page.encode(), "sha", "2026-12-22T00:00:00+00:00")

    with tempfile.TemporaryDirectory() as tmp:
        r = module.fetch_source(source, Path(tmp), fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
        f = Path(tmp) / "raw" / source["id"] / "postings.json"
        saved = json.loads(f.read_text())["postings"] if f.exists() else []
    return r, saved, asked


class EasyApply(unittest.TestCase):
    LIST, JOB = ((FIX / f"easyapply_{n}.html").read_text(encoding="utf-8") for n in ("list", "job"))
    HOME = "https://ywcahamilton.easyapply.co/"
    SRC = {"id": "ywcahamilton", "company": "YWCA Hamilton", "url": HOME}

    def test_list(self):
        rows, nxt = easyapply.parse_list(self.LIST, self.HOME)
        self.assertEqual([r["title"] for r in rows], ["RESIDENTIAL SUPPORT WORKER (HEG)", "SHELTER SERVICE COORDINATOR"])
        self.assertEqual(rows[0]["url"], "https://easyapply.co/job/residential-support-worker-heg-14")
        self.assertEqual((rows[0]["location"], rows[0]["employment_status"]), ("Hamilton, ON", "Part-time"))
        self.assertIsNone(nxt)
        with self.assertRaises(easyapply.ParseError):
            easyapply.parse_list("<html>Not found</html>", self.HOME)

    def test_job_has_no_made_up_deadline(self):
        j = easyapply.parse_job(self.JOB)
        self.assertIn("Support Coordinator", j["title"])
        self.assertEqual((j["location"], j["salary_text"], j["posted_date"]), ("Edmonton, AB", "$18 per hour", "2026-11-20"))
        self.assertIsNone(j["closing_date"])             # validThrough is the system's own 30 days, not a deadline

    def test_every_page_of_a_longer_list_is_read(self):
        nxt = '<ul class="pagination"><li><a aria-label="Next" href="/2?companyslug=ywcahamilton">&raquo;</a></li></ul>'
        first = self.LIST.split('<ul class="pagination">')[0] + nxt
        second = self.LIST.replace("residential-support-worker-heg-14", "cook-2").replace("shelter-worker", "cleaner")
        pages = {self.HOME: first, self.HOME + "2?companyslug=ywcahamilton": second}
        jobs = {u: self.JOB for p in (first, second) for u in (r["url"] for r in easyapply.parse_list(p, self.HOME)[0])}
        r, saved, _ = run(easyapply, self.SRC, {**pages, **jobs})
        self.assertEqual((r.status, len(saved)), ("ok", 4))
        r, saved, _ = run(easyapply, self.SRC, {**pages, **jobs, self.HOME + "2?companyslug=ywcahamilton": 500})
        self.assertEqual(len(saved), 2)
        self.assertIn("nothing was marked", r.message)


class OwnPages(unittest.TestCase):
    HOME = "https://care.example.org/careers/"
    SRC = {"id": "care", "company": "Care Society", "url": HOME, "job_path": "^/careers/[a-z0-9-]+/?$", "skip_titles": "board member"}
    LIST = ('<h2>Careers</h2><p>Health Care Aide</p><a href="/careers/health-care-aide/">Learn More</a>'
            '<a href="https://care.example.org/careers/cook/#top">Cook</a><a href="/careers/board/">Board member</a>'
            '<a href="/careers/apply/">Apply</a><a href="/careers/">Careers</a><a href="/about/">About us</a>'
            '<a href="https://other.example.com/careers/driver/">Driver</a>')
    AIDE = ("<title>Health Care Aide | Care Society</title><nav>Menu</nav><main><p>Status: Open</p><p>Department: Clinical</p>"
            "<p>Type: Part-Time</p><p>Location: Calgary, AB</p><p>Closing Date: January 8, 2027</p>"
            f"<p>Wage: $24.10 per hour</p>{LONG}<form>Your name</form></main>")

    def test_only_job_pages_of_the_same_site(self):
        rows = own_pages.parse_listing(self.LIST, self.HOME, self.SRC)
        self.assertEqual([(r["url"].rstrip("/"), r["title"]) for r in rows],
                         [("https://care.example.org/careers/health-care-aide", "Health care aide"),
                          ("https://care.example.org/careers/cook", "Cook")])

    def test_job_page(self):
        j = own_pages.parse_job_page(self.AIDE, self.HOME, self.SRC)
        self.assertEqual(j["title"], "Health Care Aide")
        self.assertEqual((j["employment_status"], j["department"], j["location"]), ("Part-Time", "Clinical", "Calgary, AB"))
        self.assertEqual(j["closing_date"], "2027-01-08")
        self.assertIn("$24.10", j["salary_text"])
        self.assertNotIn("Menu", j["text"])
        self.assertNotIn("Your name", j["text"])
        other = own_pages.parse_job_page(self.AIDE.replace("Calgary, AB", "In person."), self.HOME, self.SRC)
        self.assertIsNone(other["location"])
        shown = own_pages.parse_job_page('<h6 class="town">Victoria</h6>' + self.AIDE.replace("Location: Calgary, AB", ""), self.HOME,
                                         {**self.SRC, "location_selector": "h6.town"})
        self.assertEqual(shown["location"], "Victoria")
        province = own_pages.parse_job_page(self.AIDE.replace("Location: Calgary, AB", "Province</p><p>British Columbia"),
                                            self.HOME, self.SRC)
        self.assertEqual(province["location"], "British Columbia")
        with self.assertRaises(own_pages.ParseError):
            own_pages.parse_job_page("<main>Page moved</main>", self.HOME, self.SRC)

    def test_a_dead_link_is_not_a_job(self):
        urls = [r["url"] for r in own_pages.parse_listing(self.LIST, self.HOME, self.SRC)]
        r, saved, asked = run(own_pages, self.SRC, {self.HOME: self.LIST, urls[0]: self.AIDE, urls[1]: 404})
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual([p["title"] for p in saved], ["Health Care Aide"])
        self.assertEqual(len(asked), 3)


class JazzHrWithoutJobData(unittest.TestCase):
    def test_the_page_itself_is_read(self):
        html = (FIX / "jazzhr_job_without_data.html").read_text(encoding="utf-8")
        self.assertNotIn("JobPosting", html)
        j = beaumont_jazzhr.parse_job_page(html, "https://x.applytojob.com/apply/W5b6ZYFHVi/Client-Support-Worker")
        self.assertEqual(j["title"], "Client Support Worker (2026-445-CC)")
        self.assertEqual((j["location"], j["employment_status"]), ("Toronto, ON", "Part Time"))
        self.assertEqual(j["closing_date"], "2026-12-23")
        self.assertIn("seniors who have experienced homelessness", j["text"])
        with self.assertRaises(beaumont_jazzhr.ParseError):
            beaumont_jazzhr.parse_job_page("<html>Gone</html>", "https://x.applytojob.com/apply/W5b6ZYFHVi/x")


class Registered(unittest.TestCase):
    def test_in_the_list_of_readers(self):
        self.assertIs(ADAPTERS["easyapply"], easyapply)
        self.assertIs(ADAPTERS["own_pages"], own_pages)


if __name__ == "__main__":
    unittest.main()
