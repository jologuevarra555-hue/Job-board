"""robots.txt is read the way its standard says (RFC 9309)."""
import gzip
import unittest
import zlib
from email.message import Message
from unittest import mock

from pipeline import fetch
from pipeline.fetch import Fetched, FetchError, crawl_delay, robots_allows, unpacked
from pipeline.robots import Robots

ATB = """User-agent: *
Disallow: /
Allow: /$
Allow: /careers
Allow: /api/apply
"""


def ok(text, path, agent="job-pipeline"):
    return Robots(text).can_fetch(agent, "https://x.ca" + path)


class Rules(unittest.TestCase):
    def test_the_most_specific_rule_wins_not_the_first(self):
        self.assertTrue(ok(ATB, "/careers/job/1"))
        self.assertTrue(ok(ATB, "/"))
        self.assertFalse(ok(ATB, "/admin"))
        self.assertTrue(ok("User-agent: *\nAllow: /a\nDisallow: /a", "/a/1"))             # a tie: Allow

    def test_what_is_forbidden_stays_forbidden(self):
        self.assertFalse(ok("User-agent: *\nDisallow: /", "/jobs"))
        self.assertFalse(ok("User-agent: *\nAllow: /\nDisallow: /jobs", "/jobs/1"))
        self.assertFalse(ok("User-Agent: *\nDisallow: /\nUser-agent: Googlebot\nAllow: /", "/postings/search"))
        self.assertFalse(ok("User-agent: a\nUser-agent: *\nDisallow: /x", "/x"))

    def test_stars_and_dollar(self):
        t = "User-agent: *\nDisallow: */JobBoardView\nDisallow: /*.pdf$\nDisallow: /*?sort="
        self.assertFalse(ok(t, "/JobBoard/1/JobBoardView/Load"))
        self.assertFalse(ok(t, "/a/b.pdf"))
        self.assertTrue(ok(t, "/a/b.pdf.html"))
        self.assertFalse(ok(t, "/jobs?sort=1"))
        self.assertTrue(ok(t, "/jobs?page=1"))

    def test_a_group_naming_us_replaces_the_general_one(self):
        t = "User-agent: *\nDisallow: /\n\nUser-agent: job-pipeline\nDisallow: /private"
        self.assertTrue(ok(t, "/jobs"))
        self.assertFalse(ok(t, "/private/1"))
        self.assertFalse(ok(t, "/jobs", agent="other"))

    def test_groups_for_the_same_robot_are_one(self):
        self.assertFalse(ok("User-agent: *\nDisallow: /a\n\nUser-agent: *\nDisallow: /b", "/a"))
        self.assertFalse(ok("User-agent: *\nDisallow: /a\n\nUser-agent: *\nDisallow: /b", "/b"))

    def test_empty_missing_and_odd_files(self):
        for t in ("", "User-agent: *\nDisallow:", "<html>not found</html>", "Disallow: /"):
            self.assertTrue(ok(t, "/jobs"))
        self.assertTrue(ok("User-agent: *\nDisallow: /", "/robots.txt"))
        self.assertFalse(ok("\ufeffUser-agent: *   # all\nDisallow: jobs  # list", "/jobs/1"))

    def test_same_address_in_another_spelling(self):
        self.assertFalse(ok("User-agent: *\nDisallow: /carri%C3%A8res", "/carrières/1"))
        self.assertFalse(ok("User-agent: *\nDisallow: /~hr", "/%7Ehr/jobs"))

    def test_crawl_delay(self):
        self.assertEqual(Robots("User-agent: *\nCrawl-delay: 5").crawl_delay("job-pipeline"), 5)

    def test_a_site_already_asked_gives_its_delay(self):
        site, answer = "https://delay.example.ca", Fetched("", "", 200, "text/plain", b"User-agent: *\nCrawl-Delay: 10", "", "")
        self.assertEqual(crawl_delay(site + "/jobs"), 0)                 # not asked yet: nothing is fetched to find out
        self.assertTrue(robots_allows(site + "/jobs", fetch_fn=lambda url, **kw: answer))
        self.assertEqual(crawl_delay(site + "/jobs"), 10)


class Compressed(unittest.TestCase):
    """Rise People sends a compressed robots.txt although nobody asked for one (2026-12-22)."""
    RULES = b"User-agent: *\nDisallow: /\n"

    def answer(self, body, encoding):
        head = Message()
        head["Content-Type"] = "text/plain"
        if encoding:
            head["Content-Encoding"] = encoding

        class R:
            status, headers = 200, head
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n): return body
            def geturl(self): return "https://zipped.test/robots.txt"
        return mock.patch.object(fetch, "urlopen", lambda req, timeout: R())

    def test_compressed_rules_are_followed(self):
        for i, (body, encoding) in enumerate(((gzip.compress(self.RULES), "gzip"), (zlib.compress(self.RULES), "deflate"),
                                              (self.RULES, None), (self.RULES, "none"))):
            with self.answer(body, encoding):
                self.assertFalse(robots_allows(f"https://zipped{i}.test/jobs"), encoding)

    def test_rules_that_cannot_be_read_mean_stop(self):
        for i, (body, encoding) in enumerate(((b"\x0b\x02\x80", "br"), (gzip.compress(self.RULES), None), (b"broken", "gzip"))):
            with self.answer(body, encoding), self.assertRaises(FetchError):
                robots_allows(f"https://unread{i}.test/jobs")

    def test_a_small_answer_that_unpacks_to_a_huge_one_is_refused(self):
        with self.assertRaises(FetchError):
            unpacked(gzip.compress(b"a" * 100_000), "gzip", 50_000, "https://x.test/")


if __name__ == "__main__":
    unittest.main()
