"""The Teamtailor reader. The feed has the form of careers.brownsshoes.com/jobs.rss of 2026-12-22, with the texts cut short."""
import tempfile
import unittest

from pipeline.fetch import Fetched
from pipeline.sources import ADAPTERS, teamtailor as tt
from pipeline.sources.listed_jobs import ParseError


def item(n, title, places, remote="none"):
    spots = "".join(f"<tt:location><tt:name>{a}</tt:name><tt:address>1 Main St</tt:address><tt:zip>{z}</tt:zip><tt:city>{c}</tt:city>"
                    f"<tt:country>{k}</tt:country></tt:location>" for a, z, c, k in places)
    return (f"<item><title>{title}</title><description>&lt;p&gt;Serve our &lt;strong&gt;customers&lt;/strong&gt;.&lt;/p&gt;</description>"
            f"<pubDate>Tue, 22 Dec 2026 16:21:41 -0500</pubDate><link>https://careers.example.ca/jobs/{n}-x</link>"
            f"<remoteStatus>{remote}</remoteStatus><tt:locations>{spots}</tt:locations><tt:department>Stores</tt:department><tt:role/></item>")


FEED = ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel><title>Example</title>'
        + item(1, "Stock Associate", [("25 - Hillcrest Mall", "L4C 5G2", "Richmond Hill", "Canada")])
        + item(2, "Cashier", [("Quartier DIX30", "", "Brossard", "Canada"), ("New York", "10001", "New York", "United States")])
        + item(3, "Clerk", [("Boston", "02101", "Boston", "United States")])
        + item(4, "Developer", [], "fully") + "</channel></rss>").encode()
SOURCE = {"id": "example", "company": "Example", "adapter": "teamtailor", "url": "https://careers.example.ca/jobs"}


class Teamtailor(unittest.TestCase):
    def test_jobs_in_canada_with_town_and_province(self):
        rows = tt.parse_feed(FEED)
        self.assertEqual([(r["job_id"], r["title"], r["location"]) for r in rows],
                         [("1", "Stock Associate", "Richmond Hill, ON"), ("2", "Cashier", "Brossard, Canada"), ("4", "Developer", "Remote")])
        self.assertEqual((rows[0]["posted_date"], rows[0]["department"], rows[0]["text"]), ("2026-12-22", "Stores", "Serve our customers."))

    def test_something_else_is_reported(self):
        for body in (b"<html><p>Sign in", b"<html></html>"):
            with self.assertRaises(ParseError):
                tt.parse_feed(body)

    def test_fetch(self):
        asked = []

        def get(url, **kw):
            asked.append(url)
            return Fetched(url, url, 200, "application/rss+xml", FEED, "x", "2026-12-23T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            got = tt.fetch_source(SOURCE, tmp, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None)
            self.assertEqual((got.status, len(got.postings), asked), ("ok", 3, ["https://careers.example.ca/jobs.rss"]))
            self.assertEqual(tt.fetch_source(SOURCE, tmp, fetch_fn=get, robots_fn=lambda u: False, sleep=lambda s: None).status, "blocked_by_robots")
        self.assertIs(ADAPTERS["teamtailor"], tt)


if __name__ == "__main__":
    unittest.main()
