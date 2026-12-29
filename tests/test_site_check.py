"""Dangerous job sites are left out and reported (pipeline/site_check.py). Nothing here goes on the internet."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import fetch, firecrawl, own_scraper, run, scrapling_fetch, site_check
from pipeline.fetch import FetchError, Fetched

CITY = {"id": "city", "url": "https://careers.city.ca/jobs", "also_official": ["cityjobs.example"], "board": "https://jobs.partner.org/city"}


class Base(unittest.TestCase):
    def setUp(self):
        site_check.reset()
        self.addCleanup(site_check.reset)

    def arrive(self, final, *, source=CITY, url=CITY["url"], body=b"<html>"):
        with site_check.reading(source):
            site_check.arrived(url, final, body)


class StrangeAddresses(Base):
    def test_the_employers_own_addresses_are_fine(self):
        for final in (CITY["url"], "https://www.city.ca/x", "https://city.wd3.myworkdayjobs.com/x", "https://a.cityjobs.example/x",
                      "https://jobs.partner.org/other", ""):
            self.arrive(final)

    def test_someone_elses_is_refused(self):
        for final in ("https://prize.example/win", "https://city.ca.prize.example/", "https://notcity.ca/", "https://myworkdayjobs.com.bad.example/"):
            with self.assertRaisesRegex(FetchError, "unsafe site.*Not read"):
                self.arrive(final)

    def test_two_owners_under_a_shared_name_are_not_one(self):
        with self.assertRaises(FetchError):
            self.arrive("https://b.co.uk/", url="https://a.co.uk/", source={"id": "a", "url": "https://a.co.uk/", "official_domain": "a.co.uk"})

    def test_a_document_may_come_from_a_file_service_but_a_page_may_not(self):
        for body in (b"%PDF-1.7", b"PK\x03\x04", b"\xd0\xcf\x11\xe0"):                   # 2026-12-27: Wix keeps employers' files there
            self.arrive("https://7bd9.filesusr.com/ugd/a.doc", body=body)
        with self.assertRaises(FetchError):
            self.arrive("https://7bd9.filesusr.com/ugd/a.html", body=b"<html>")
        self.arrive("https://x.cloudfront.net/job.pdf", body=b"%PDF-1.7")
        with self.assertRaises(FetchError):
            self.arrive("https://x.cloudfront.net/job")
        with self.assertRaises(FetchError):
            self.arrive("https://prize.example/job.pdf", body=b"%PDF-1.7")

    def test_robots_txt_and_vetted_boards_and_no_employer(self):
        self.arrive("https://elsewhere.example/robots.txt", url="https://careers.city.ca/robots.txt")
        self.arrive("https://elsewhere.example/", source={**CITY, "links_vetted_by_source": True})
        site_check.arrived(CITY["url"], "https://elsewhere.example/")

    def test_every_reader_asks(self):
        strange = "https://prize.example/win"
        got = Fetched(CITY["url"], strange, 200, "text/html", b"<html>", "0" * 64, "2026-12-27")
        page = mock.Mock(url=strange, status=200, html_content="<h2>x</h2>")
        page.markdown = "x"
        with site_check.reading(CITY):
            with mock.patch.object(fetch, "_fetch_direct", return_value=got), self.assertRaisesRegex(FetchError, "unsafe site"):
                fetch.fetch(CITY["url"])
            with mock.patch.object(own_scraper, "on", return_value=True), mock.patch.object(own_scraper, "fetch", return_value=got), \
                    self.assertRaisesRegex(FetchError, "unsafe site"):
                fetch.fetch(CITY["url"])
            tool = mock.Mock(fetch=mock.Mock(return_value=page))
            with self.assertRaisesRegex(FetchError, "unsafe site"):
                scrapling_fetch.scrape(CITY["url"], fetcher=tool, raw=True)
        self.assertEqual(tool.fetch.call_args.kwargs["additional_args"], {"ignore_https_errors": False})       # certificates count
        self.assertIn("site_check.arrived(url, final)", Path(firecrawl.__file__).read_text())
        self.assertEqual(Path(fetch.__file__).with_name("browser.py").read_text().count("site_check.arrived(url, page.url)"), 2)

    def test_the_employer_is_known_while_it_is_read(self):
        with mock.patch.object(run, "_run_source", side_effect=lambda s, out, **kw: site_check._source.get()):
            self.assertIs(run.run_source(CITY, "x"), CITY)
        self.assertIsNone(site_check._source.get())


class ReportedSites(Base):
    def test_a_reported_site_is_not_read_and_asked_about_once(self):
        site_check.turn_on()
        ask = mock.Mock(side_effect=lambda host: host == "bad.example")
        for _ in range(2):
            with self.assertRaisesRegex(FetchError, "reported for viruses or phishing"):
                site_check.known_bad("https://bad.example/a", ask=ask)
            site_check.known_bad("https://good.example/a", ask=ask)
        self.assertEqual(ask.call_count, 2)

    def test_nothing_is_looked_up_outside_a_collection(self):
        ask = mock.Mock()
        site_check.known_bad("https://bad.example/", ask=ask)
        ask.assert_not_called()

    def test_reading_goes_on_when_the_list_cannot_be_reached(self):
        site_check.turn_on()
        ask = mock.Mock(side_effect=OSError("down"))
        with mock.patch("builtins.print") as said:
            for i in range(20):
                site_check.known_bad(f"https://s{i}.example/", ask=ask)
        self.assertEqual(ask.call_count, site_check.GIVE_UP)
        self.assertEqual(said.call_count, 1)

    def test_the_answer(self):
        def opener(answer):
            r = mock.MagicMock()
            r.__enter__.return_value.read.return_value = json.dumps(answer).encode()
            return mock.Mock(return_value=r)
        self.assertTrue(site_check._ask("x.example", opener({"Status": 0, "Answer": [{"type": 1, "data": "0.0.0.0"}]})))
        self.assertFalse(site_check._ask("x.example", opener({"Status": 0, "Answer": [{"type": 5, "data": "y."}, {"type": 1, "data": "1.2.3.4"}]})))
        self.assertFalse(site_check._ask("x.example", opener({"Status": 3})))

    def test_the_real_reader_asks_before_connecting_and_the_backup_does_not_try_again(self):
        site_check.turn_on()
        with mock.patch.object(site_check, "_ask", return_value=True), mock.patch.object(fetch, "urlopen") as net, \
                self.assertRaises(FetchError) as e:
            fetch.fetch("https://bad.example/jobs")
        net.assert_not_called()
        self.assertFalse(scrapling_fetch.worth_backing_up(e.exception))


class TellingTheOwner(Base):
    def test_noted_kept_and_taken_off_again(self):
        with tempfile.TemporaryDirectory() as root:
            why = "https://x/: unsafe site (it sends the reader on to prize.example). Not read"
            site_check.note(root, [("a", False, why), ("b", False, "HTTP 500"), ("c", False, "[SSL: CERTIFICATE_VERIFY_FAILED]")])
            saved = json.loads((Path(root) / site_check.NOTES).read_text())
            self.assertEqual({k: v["why"] for k, v in saved.items()},
                             {"a": "it sends the reader on to prize.example", "c": "its security certificate is broken"})
            site_check.note(root, [("a", False, "HTTP 500"), ("c", True, "")])             # a is still unknown, c was read well
            note, = site_check.to_review(root)
            self.assertIn("a: it sends the reader on to prize.example", note["why"])
            self.assertNotIn("c:", note["why"])
            site_check.note(root, [("a", True, "")])
            self.assertEqual(site_check.to_review(root), [])

    def test_one_dangerous_page_of_an_employer_that_was_read_is_told_too(self):
        with self.assertRaises(FetchError):
            self.arrive("https://prize.example/win")
        with tempfile.TemporaryDirectory() as root:
            site_check.note(root, [("city", True, "")])
            self.assertIn("prize.example", site_check.to_review(root)[0]["why"])

    def test_a_damaged_or_missing_file_never_stops_publishing(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(site_check.to_review(root), [])
            (Path(root) / "data").mkdir()
            for text in ("{", "[1]", '{"a": 1}'):
                (Path(root) / site_check.NOTES).write_text(text)
                self.assertEqual(site_check.to_review(root), [])


if __name__ == "__main__":
    unittest.main()
