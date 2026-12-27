"""Readers stay on the public web (pipeline/public_web.py): a hostile job site can put any address on its pages."""
import socket
import tempfile
import threading
import unittest
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock
from urllib.request import Request

from pipeline import anyway, fetch, public_web, scrapling_fetch as sf
from pipeline.fetch import FetchError

BAD = ("file:///etc/passwd", "file:///proc/self/environ", "FILE:///etc/passwd", "ftp://files.example.com/a", "data:text/html,x", "javascript:x()",
       "/careers", "", None, "http://127.0.0.1/", "http://localhost/", "http://localhost./", "http://[::1]/", "http://169.254.169.254/metadata",
       "http://10.0.0.5/", "http://2130706433/", "http://runner.internal/", "https://[::ffff:10.0.0.1]/")


class Addresses(unittest.TestCase):
    def test_only_public_web_addresses(self):
        for url in BAD:
            with self.subTest(url=url), self.assertRaisesRegex(FetchError, public_web.NOT_PUBLIC):
                public_web.web_address(url)
        for url in ("https://jobs.example.ca/a?b=c", "http://careers.example.ca:8080/", "https://93.184.216.34/"):
            self.assertEqual(public_web.web_address(url), url)

    def test_no_way_in_opens_a_file_on_this_computer(self):
        """An employer with "read_anyway" skips robots.txt, which stopped such an address for the others by accident."""
        with tempfile.NamedTemporaryFile() as f:
            f.write(b"a key")
            f.flush()
            url = Path(f.name).as_uri()
            read, may = anyway.reader({"id": "x", "url": "https://jobs.example.ca/", "official_domain": "example.ca"})
            for ask in (read, may, fetch.fetch, fetch.browser_fetch, fetch.cookie_session(), fetch.robots_allows, sf.backup_fetch, sf.scrape):
                with self.subTest(ask=ask), self.assertRaisesRegex(FetchError, public_web.NOT_PUBLIC):
                    ask(url)

    def test_such_an_address_is_not_tried_again_in_a_browser(self):
        with self.assertRaises(FetchError) as e:
            public_web.web_address("file:///etc/passwd")
        self.assertFalse(sf.worth_backing_up(e.exception))

    def test_a_backup_read_that_ends_somewhere_internal_is_dropped(self):
        page = mock.Mock(status=200, body=b"<html>secret</html>", html_content="<html>secret</html>", headers={}, url="http://169.254.169.254/")
        with self.assertRaisesRegex(FetchError, public_web.NOT_PUBLIC):
            sf.scrape("https://jobs.example.ca/", fetcher=mock.Mock(fetch=mock.Mock(return_value=page)))


class Connections(unittest.TestCase):
    def setUp(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                pass
        self.asked = asked = []
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_port

    def test_a_public_name_that_leads_to_an_internal_computer(self):
        real = socket.create_connection
        for scheme in ("http", "https"):
            with self.subTest(scheme), mock.patch.object(public_web, "getproxies", return_value={}), \
                    mock.patch("urllib.request.getproxies", return_value={}), \
                    mock.patch.object(public_web.socket, "create_connection", lambda a, *r, **k: real(("127.0.0.1", self.port), *r, **k)), \
                    self.assertRaisesRegex(FetchError, "loopback"):
                fetch.fetch(f"{scheme}://jobs.example.ca/", retries=0)
        self.assertEqual(self.asked, [])                    # nothing was even asked there

    def test_redirects_are_checked(self):
        go = public_web._Redirect().redirect_request
        req = Request("https://jobs.example.ca/")
        for url in ("http://169.254.169.254/", "ftp://x.example.ca/a", "http://localhost/"):
            with self.subTest(url), self.assertRaisesRegex(FetchError, public_web.NOT_PUBLIC):
                go(req, None, 302, "", {}, url)
        self.assertEqual(go(req, None, 302, "", {}, "https://www.example.ca/").full_url, "https://www.example.ca/")


class Answers(unittest.TestCase):
    class Slow:
        length = None

        def __init__(self, parts):
            self.parts = list(parts)

        def read1(self, n):
            return self.parts.pop(0)[:n] if self.parts else b""

    def test_size_time_and_cut_off_pages(self):
        self.assertEqual(public_web.read_body(self.Slow([b"ab", b"c"]), 10), b"abc")
        self.assertEqual(len(public_web.read_body(self.Slow([b"x" * 50] * 9), 100)), 101)
        ticks = iter(range(0, 10_000, 100))
        with self.assertRaises(TimeoutError):
            public_web.read_body(self.Slow([b"x"] * 50), 100, clock=lambda: next(ticks))
        cut = self.Slow([b"abc"])
        cut.length = 7
        with self.assertRaises(IncompleteRead):
            public_web.read_body(cut, 100)


if __name__ == "__main__":
    unittest.main()
