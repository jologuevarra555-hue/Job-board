"""The site checker (pipeline.check_site): which result each kind of site gets, and that "supported" is only ever
claimed after sample job pages were actually read.

REAL pages: the public careers pages saved in tests/fixtures (Government of Alberta / SAP SuccessFactors, City of
Edmonton / Phenom, City of Calgary / Oracle PeopleSoft). Most tests serve them through a FAKE downloader, so nothing
goes to the internet; the last class runs the real safe downloader against a local test server. No profile is used."""
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from bs4 import BeautifulSoup

from pipeline import check_site as cs
from pipeline.fetch import Fetched
from pipeline.safefetch import SafeFetchError, Step, redact_url
from pipeline.sources import calgary_peoplesoft, edmonton_phenom, goa_successfactors
from tests.test_safefetch import ROUTES, Base, html

FIX = Path(__file__).parent / "fixtures"


def page(name):
    return (FIX / name).read_bytes()


class FakeSession:
    """Serves {url: bytes | SafeFetchError | (final_url, bytes)}; anything else is a 404."""

    def __init__(self, pages):
        self.pages, self.steps, self.requested = pages, [], []

    def fetch(self, url, expect=None, **_):
        self.requested.append(url)
        self.steps.append(Step(redact_url(url)))
        got = self.pages.get(url)
        if isinstance(got, SafeFetchError):
            self.steps[-1].error = got.kind
            raise got
        if got is None:
            raise SafeFetchError("http_error", "The site answered 404.", url, status=404)
        final, body = got if isinstance(got, tuple) else (url, got)
        self.steps[-1].status, self.steps[-1].size = 200, len(body)
        return Fetched(url, final, 200, "text/html", body, "", "")


SF = "https://jobpostings.alberta.ca/search/"
SF_ROWS = [r["url"] for r in goa_successfactors.parse_search_page(page("alberta_search_1.html").decode(), SF)["rows"]]
SF_JOBS = ["alberta_job_606490017.html", "alberta_job_606697817.html", "alberta_job_606704617.html"]
PH = "https://recruitment.edmonton.ca/search-results"
PH_ROWS = [u for u, _, _ in edmonton_phenom.parse_sitemap(page("edmonton_sitemap.xml").decode())]
PH_JOBS = ["edmonton_job_55777.html", "edmonton_job_56236.html", "edmonton_job_56240.html"]
PS = "https://www.calgary.ca/careers.html"
PS_ROWS = [r["url"] for r in calgary_peoplesoft.parse_listing(page("calgary_listing.html").decode(), PS)]
JUNK = b"<html><head><title>Job</title></head><body><h1>Some job</h1><p>Apply now.</p></body></html>"
REFUSED = SafeFetchError("not_allowed", "robots.txt does not allow automated reading of this page.")
DENIED = SafeFetchError("access_denied", "The site refused access (403).", status=403)
TIMEOUT = SafeFetchError("temporary", "The site did not answer in time. Try again later.")


def successfactors(jobs=None):
    pages = {SF: page("alberta_search_1.html")}
    pages.update(dict(zip(SF_ROWS, jobs or [page(n) for n in SF_JOBS])))
    return pages


def phenom(jobs=None, sitemap=None):
    pages = {PH: page("edmonton_job_55777.html"), "https://recruitment.edmonton.ca/sitemap.xml": sitemap or page("edmonton_sitemap.xml")}
    pages.update(dict(zip(PH_ROWS, jobs or [page(n) for n in PH_JOBS])))
    return pages


def peoplesoft(jobs=None):
    pages = {PS: page("calgary_listing.html")}
    pages.update(dict(zip(PS_ROWS, jobs or [page("calgary_job_315418.html")] * 3)))
    return pages


def check(pages, url, name="Test source"):
    s = FakeSession(pages)
    return cs.check_site(url, name, session=s), s


class FullPostings(unittest.TestCase):
    def assert_full(self, r, platform):
        self.assertEqual(r["result"], "full", r["problems"])
        self.assertEqual(r["label"], "Full postings supported")
        self.assertEqual(r["platform"], platform)
        self.assertEqual(len(r["samples"]), 3)
        for x in r["samples"]:
            self.assertTrue(x["read"] and x["title"], x)
            self.assertGreater(x["essential"] + x["assets"], 0, x)          # requirements were actually read

    def test_successfactors(self):
        r, s = check(successfactors(), SF)
        self.assert_full(r, "successfactors")
        self.assertEqual(r["jobs_listed"], 25)
        self.assertTrue(all(x["closing_date"] for x in r["samples"]))
        self.assertEqual(len(s.requested), 4)                                  # the list, then three jobs

    def test_phenom(self):
        r, s = check(phenom(), PH)
        self.assert_full(r, "phenom")
        self.assertEqual(r["jobs_listed"], len(PH_ROWS))
        self.assertIn("https://recruitment.edmonton.ca/sitemap.xml", s.requested)

    def test_peoplesoft_job_pages_on_another_host(self):
        r, s = check(peoplesoft(), PS)
        self.assert_full(r, "peoplesoft")
        self.assertEqual(r["jobs_listed"], len(PS_ROWS))
        self.assertTrue(all(u.startswith("https://recruiting.calgary.ca/") for u in s.requested[1:]))

    def test_the_preview_never_uses_a_profile(self):
        code = ("import sys; from tests.test_check_site import *; r, _ = check(successfactors(), SF); "
                "assert r['result'] == 'full'; bad = [m for m in sys.modules if m.startswith(('pipeline.qual', 'pipeline.web'))]; "
                "print(bad); sys.exit(1 if bad else 0)")
        p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=Path(__file__).parent.parent)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_nothing_is_written_to_disk(self):
        with mock.patch("pipeline.storage.write_bytes_atomic", side_effect=AssertionError("wrote a file")), \
             mock.patch("pipeline.storage.write_json_atomic", side_effect=AssertionError("wrote a file")), \
             mock.patch.object(goa_successfactors, "write_bytes_atomic", side_effect=AssertionError("wrote a file")):
            self.assertEqual(check(successfactors(), SF)[0]["result"], "full")


class RecognisingIsNotEnough(unittest.TestCase):
    def test_job_pages_the_reader_cannot_read_are_pending(self):
        r, _ = check(successfactors([JUNK] * 3), SF)
        self.assertEqual(r["platform"], "successfactors")
        self.assertEqual(r["result"], "pending")
        self.assertEqual(r["message"], cs.UNSUPPORTED)
        self.assertTrue(all("could not be read" in x["problem"] for x in r["samples"]))

    def test_one_unreadable_sample_is_enough_to_be_pending(self):
        jobs = [page(SF_JOBS[0]), page(SF_JOBS[1]), JUNK]
        self.assertEqual(check(successfactors(jobs), SF)[0]["result"], "pending")

    def test_a_platform_page_with_no_job_list_is_pending(self):
        empty = b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
        r, _ = check(phenom(sitemap=empty), PH)
        self.assertEqual((r["platform"], r["result"], r["jobs_listed"]), ("phenom", "pending", 0))
        self.assertEqual(r["samples"], [])

    def test_a_missing_job_list_is_pending_not_an_invalid_address(self):
        pages = phenom()
        del pages["https://recruitment.edmonton.ca/sitemap.xml"]
        self.assertEqual(check(pages, PH)[0]["result"], "pending")

    def test_a_job_page_with_no_posting_text_is_not_read(self):
        real = page("calgary_job_315418.html")
        other = real.replace(b"HRS_SCH_PSTDSC_DESCRLONG$", b"SOMETHING_ELSE$")       # Durham and Toronto police: in the employer's own fields
        self.assertEqual(calgary_peoplesoft.parse_job_page(other.decode())["text"], calgary_peoplesoft.parse_job_page(real.decode())["text"])
        self.assertEqual(check(peoplesoft([other] * 3), PS)[0]["result"], "full")
        nowhere = other.replace(b"win0divHRS_SCH_PSTDSC_row$", b"SOMETHING_ELSE_TOO$")
        soup = BeautifulSoup(real, "html.parser")
        for box in soup.find_all(id=re.compile(r"^HRS_SCH_PSTDSC_DESCRLONG\$")):
            box.clear()
        for empty in (nowhere, str(soup).encode()):
            self.assertEqual(check(peoplesoft([empty] * 3), PS)[0]["result"], "pending")

    def test_an_unknown_site_is_pending_even_with_job_data(self):
        ld = (b'<html><script type="application/ld+json">{"@type": "JobPosting", "title": "Clerk"}</script>'
              b'<a href="/job/1">Clerk</a></html>')
        r, s = check({"https://jobs.example.org/": ld}, "https://jobs.example.org/")
        self.assertEqual((r["result"], r["platform"], r["job_posting_data"]), ("pending", None, 1))
        # the job page it links to is tried as a sample (standard job data reader); it can't be read, so still pending
        self.assertEqual(s.requested, ["https://jobs.example.org/", "https://jobs.example.org/job/1"])
        self.assertIn(cs.UNSUPPORTED, cs.render(r))

    def test_conflicting_signals_are_not_a_platform(self):
        both = b"<html>phApp.ddo = {} <a class='jobTitle-link' href='/job/x/1/'>x</a></html>"
        self.assertEqual(cs.recognise(both.decode())[0], None)
        self.assertEqual(cs.recognise("<a href='/psc/x'>x</a>")[0], None)        # one weak signal is not enough


class ConnectionProblems(unittest.TestCase):
    def test_a_timeout_on_the_address_is_couldnt_connect(self):
        for kind in ("temporary", "limit"):
            r, _ = check({SF: SafeFetchError(kind, "Something went wrong.")}, SF)
            self.assertEqual(r["result"], "connect_failed", kind)
            self.assertEqual(r["label"], "Couldn't connect")

    def test_a_timeout_on_a_job_page_is_couldnt_connect_never_unsupported(self):
        r, s = check(successfactors([page(SF_JOBS[0]), TIMEOUT, page(SF_JOBS[2])]), SF)
        self.assertEqual(r["result"], "connect_failed")
        self.assertEqual(len(s.requested), 3)                                   # stops asking once the site struggles

    def test_a_timeout_reading_the_job_list_is_couldnt_connect(self):
        pages = phenom()
        pages["https://recruitment.edmonton.ca/sitemap.xml"] = TIMEOUT
        self.assertEqual(check(pages, PH)[0]["result"], "connect_failed")


class NotAllowed(unittest.TestCase):
    def test_robots_or_403_on_the_address(self):
        for err in (REFUSED, DENIED):
            r, _ = check({SF: err}, SF)
            self.assertEqual((r["result"], r["label"]), ("not_allowed", "Automated reading not allowed"))

    def test_listings_with_titles_but_refused_job_pages_are_listings_only(self):
        r, _ = check(successfactors([REFUSED, DENIED, REFUSED]), SF)
        self.assertEqual(r["result"], "listings_only")
        self.assertIn("automatic qualification matching is unavailable", r["message"])
        self.assertTrue(all(x["title"] and not x["read"] for x in r["samples"]))

    def test_refused_job_pages_without_titles_are_not_allowed(self):
        r, _ = check(phenom([REFUSED] * 3), PH)                                 # the sitemap has addresses, no titles
        self.assertEqual(r["result"], "not_allowed")

    def test_some_refused_and_some_unreadable_is_pending(self):
        self.assertEqual(check(successfactors([REFUSED, JUNK, REFUSED]), SF)[0]["result"], "pending")


class Addresses(unittest.TestCase):
    def test_unsafe_addresses_are_refused_without_any_request(self):
        for url in ("http://127.0.0.1/careers", "ftp://jobs.example.org/", "http://intranet.local/", "not a url",
                    "http://user:pw@jobs.example.org/"):
            r, s = check({}, url)
            self.assertEqual((r["result"], r["label"]), ("invalid_address", "Invalid or unsafe address"), url)
            self.assertEqual(s.requested, [], url)

    def test_a_page_that_is_not_there_is_an_invalid_address(self):
        r, _ = check({}, "https://jobs.example.org/careers")
        self.assertEqual(r["result"], "invalid_address")
        self.assertIn("404", r["message"])

    def test_the_report_masks_tokens(self):
        url = SF + "?token=SECRETVALUE"
        pages = successfactors()
        pages[url] = pages.pop(SF)
        r, _ = check(pages, url)
        self.assertNotIn("SECRETVALUE", cs.render(r))
        self.assertNotIn("SECRETVALUE", str(r))


class ReviewFindings(unittest.TestCase):
    """Regression tests for the independent review of 443ed18."""

    def test_deeply_nested_page_data_does_not_crash_the_check(self):
        bomb = (b"<html><script type='application/ld+json'>" + b"[" * 200_000 + b"]" * 200_000 + b"</script></html>")
        r, _ = check({"https://jobs.example.org/": bomb}, "https://jobs.example.org/")
        self.assertEqual(r["result"], "pending")

    def test_any_unexpected_error_still_gives_a_result(self):
        with mock.patch.object(cs, "recognise", side_effect=RecursionError("deep")):
            r, _ = check(successfactors(), SF)
        self.assertEqual(r["result"], "pending")
        self.assertIn("RecursionError", r["problems"][-1])

    def test_a_page_linking_to_another_organisations_jobs_is_not_supported(self):
        blog = "https://blog.example.com/jobs-we-like"
        links = "".join(f'<a href="{u}">Job {n}</a>' for n, u in enumerate(PS_ROWS[:3])).encode()
        pages = {blog: b"<html><body>" + links + b"</body></html>"}
        pages.update(dict(zip(PS_ROWS, [page("calgary_job_315418.html")] * 3)))
        r, s = check(pages, blog)
        self.assertEqual(r["result"], "pending")
        self.assertEqual(r["other_sites"], ["recruiting.calgary.ca"])
        self.assertEqual(s.requested, [blog])                                   # no job page was even requested
        self.assertIn("recruiting.calgary.ca", cs.render(r))

    def test_a_fake_phenom_page_with_another_sites_sitemap_is_not_supported(self):
        fake = "https://evil.example.com/careers"
        pages = {fake: b"<html><script>phApp.ddo = {}</script></html>",
                 "https://evil.example.com/sitemap.xml": page("edmonton_sitemap.xml")}
        pages.update(dict(zip(PH_ROWS, [page(n) for n in PH_JOBS])))
        r, _ = check(pages, fake)
        self.assertEqual((r["platform"], r["result"]), ("phenom", "pending"))

    def test_organisation_domains(self):
        same = [("https://www.calgary.ca/careers.html", "https://recruiting.calgary.ca/psc/x"),
                ("https://jobpostings.alberta.ca/search/", "https://jobpostings.alberta.ca/job/x/1/")]
        different = [("https://blog.example.com/", "https://recruiting.calgary.ca/"),
                     ("https://a.example.co.uk/", "https://b.other.co.uk/"),
                     ("https://city.ab.ca/", "https://town.ab.ca/"),
                     ("https://jobs.canada.gc.ca/", "https://jobs.other.gc.ca/")]
        same += [("https://bücher.example/", "https://jobs.xn--bcher-kva.example/"),
                 ("https://careers.calgary.ca./", "https://recruiting.calgary.ca/")]
        different += [("http://93.184.216.34/", "http://1.184.216.34/"),
                      ("https://evil.github.io/", "https://city.github.io/"),
                      ("https://a.s3.amazonaws.com/", "https://b.s3.amazonaws.com/")]
        for a, b in same:
            self.assertEqual(cs.organisation(a), cs.organisation(b), (a, b))
        for a, b in different:
            self.assertNotEqual(cs.organisation(a), cs.organisation(b), (a, b))

    def test_a_redirect_to_another_organisation_is_pointed_out(self):
        pages = peoplesoft()
        pages["https://blog.example.com/go"] = (PS, pages[PS])
        r, _ = check(pages, "https://blog.example.com/go")
        self.assertEqual(r["result"], "full")                                   # it describes the site it ended on ...
        self.assertIn("leads to another site, calgary.ca", r["problems"][0])     # ... and says so
        self.assertIn("calgary.ca", cs.render(r))

    def test_two_complete_samples_then_the_request_limit_is_supported_with_a_note(self):
        limit = SafeFetchError("limit", "The check reached its limit of 8 requests.")
        r, _ = check(successfactors([page(SF_JOBS[0]), page(SF_JOBS[1]), limit]), SF)
        self.assertEqual(r["result"], "full")
        self.assertIn("request limit", r["problems"][-1])

    def test_running_out_of_requests_is_not_try_again_later(self):
        limit = SafeFetchError("limit", "The check reached its limit of 8 requests.")
        for pages in (successfactors([page(SF_JOBS[0]), limit, limit]), {SF: limit}):
            r, _ = check(pages, SF)
            self.assertEqual(r["result"], "connect_failed")
            self.assertEqual(r["message"], cs.LIMIT_MESSAGE)
            self.assertNotIn("Try again later", r["message"])

    def test_a_bad_certificate_is_unsafe_not_try_again(self):
        r, _ = check({SF: SafeFetchError("certificate", "The certificate could not be verified.")}, SF)
        self.assertEqual(r["result"], "invalid_address")
        self.assertIn("certificate", r["message"])


class Report(unittest.TestCase):
    def test_render_lists_the_preview_and_the_requests(self):
        r, _ = check(successfactors(), SF, name="Government of Alberta")
        text = cs.render(r)
        for want in ("Result: Full postings supported", "Name: Government of Alberta", "Platform recognised: SAP SuccessFactors",
                     "Jobs listed: 25", "requirements read:", "essential", "Requests:", "Work needed:"):
            self.assertIn(want, text)
        self.assertEqual(text.count("\n- https://jobpostings.alberta.ca/"), 4)

    def test_every_result_has_a_label_message_and_work(self):
        self.assertEqual(set(cs.RESULTS), {"full", "listings_only", "pending", "connect_failed", "not_allowed",
                                           "invalid_address"})
        self.assertEqual(cs.RESULTS["pending"][1], "This careers site isn't supported yet. Claude needs to build and test "
                                                   "an integration, then add it through a GitHub pull request.")
        self.assertEqual(set(cs.WORK), set(cs.RESULTS))


class CollectorsUnchanged(unittest.TestCase):
    """The two settings added for the checker keep their old values for the existing sources."""

    def test_alberta_apply_links_still_use_the_alberta_site(self):
        for name in SF_JOBS:
            a = goa_successfactors.parse_job_page(page(name).decode())
            self.assertTrue(a["application_url"] is None or a["application_url"].startswith("https://jobpostings.alberta.ca/"))
            self.assertEqual(a, goa_successfactors.parse_job_page(page(name).decode(), site="https://jobpostings.alberta.ca/"))

    def test_calgary_links_still_need_the_calgary_job_host(self):
        self.assertIsNone(calgary_peoplesoft.job_link(
            "https://recruiting.example.org/psc/x?Page=HRS_APP_JBPST_FL&JobOpeningId=1", PS))
        self.assertIsNotNone(calgary_peoplesoft.job_link(
            "https://recruiting.calgary.ca/psc/x?Page=HRS_APP_JBPST_FL&JobOpeningId=1", PS))


class WithTheRealDownloader(Base):
    """The same checker through pipeline.safefetch, against a local test server."""

    def run_check(self, url="http://jobs.example.com/careers"):
        return cs.check_site(url, "Example", session=self.session())

    def test_robots_txt_refusing_everything(self):
        ROUTES["/robots.txt"] = (200, {"Content-Type": "text/plain"}, b"User-agent: *\nDisallow: /\n")
        ROUTES["/careers"] = html()
        self.assertEqual(self.run_check()["result"], "not_allowed")

    def test_a_plain_page_is_pending_and_the_requests_are_reported(self):
        ROUTES["/careers"] = html()
        r = self.run_check()
        self.assertEqual(r["result"], "pending")
        self.assertEqual([st["url"] for st in r["steps"]], ["http://jobs.example.com/robots.txt",
                                                            "http://jobs.example.com/careers",
                                                            "http://jobs.example.com/sitemap.xml"])   # looked for job pages

    def test_successfactors_through_the_real_downloader(self):
        ROUTES["/search/"] = html(page("alberta_search_1.html"))
        for url, name in zip(SF_ROWS, SF_JOBS):
            ROUTES[url.removeprefix("https://jobpostings.alberta.ca")] = html(page(name))
        r = self.run_check("http://jobs.example.com/search/")
        self.assertEqual(r["result"], "full", r["problems"])
        self.assertLessEqual(len(r["steps"]), 8)

    def test_a_redirect_chain_uses_requests_but_still_gets_a_result(self):
        self.extra_names = {"a.example.com": "93.184.216.40", "b.example.com": "93.184.216.41", "c.example.com": "93.184.216.42"}
        def by_host(h):
            host = h.headers.get("Host")
            if host == "a.example.com":
                to = "http://b.example.com/"
            elif host == "b.example.com":
                to = "http://c.example.com/search/"
            else:
                return h.send_error(404)
            h.send_response(301)
            h.send_header("Location", to)
            h.send_header("Content-Length", "0")
            h.end_headers()
        ROUTES["/"] = by_host
        ROUTES["/search/"] = html(page("alberta_search_1.html"))
        for url, name in zip(SF_ROWS, SF_JOBS):
            ROUTES[url.removeprefix("https://jobpostings.alberta.ca")] = html(page(name))
        r = self.run_check("http://a.example.com/")
        self.assertEqual(len(r["steps"]), 8)
        self.assertEqual(r["result"], "full", r["problems"])                   # two complete samples, then the limit
        self.assertEqual([x["read"] for x in r["samples"]], [True, True, False])

    def test_a_name_that_points_inside_the_network(self):
        self.extra_names = {"intranet.example.com": "10.0.0.5"}
        self.assertEqual(self.run_check("http://intranet.example.com/")["result"], "invalid_address")


if __name__ == "__main__":
    unittest.main()
