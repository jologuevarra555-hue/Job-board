"""Safe downloading for pasted careers-page addresses (pipeline/safefetch.py).

LOGIC only: small local web servers stand in for websites. A fake name lookup gives the made-up names public addresses,
and the connection step sends them to the local server, so the tests also see WHICH address the downloader connected
to. Nothing here touches the internet."""
import http.server
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from pipeline import safefetch as sf
from pipeline.safefetch import SafeFetchError, SafeSession, blocked_reason, check_url, redact_url, resolve_public

PUBLIC = {"jobs.example.com": "93.184.216.34", "careers.example.org": "93.184.216.35", "other.example.net": "93.184.216.36"}
ROUTES = {}                    # path -> (status, headers, body) or callable(handler)


class Handler(http.server.BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        Handler.seen.append((self.headers.get("Host"), self.path, dict(self.headers)))
        route = ROUTES.get(self.path)
        if route is None:
            self.send_response(404)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html>not found</html>")
            return
        if callable(route):
            return route(self)
        status, headers, body = route
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        if "Content-Length" not in headers and body is not None:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)


def html(body=b"<html><body>Jobs</body></html>", **extra):
    return (200, {"Content-Type": "text/html; charset=utf-8", **extra}, body)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        ROUTES.clear()
        Handler.seen.clear()
        ROUTES["/robots.txt"] = (404, {"Content-Type": "text/plain"}, b"")
        self.connected, self.lookups, self.pauses = [], [], []

    def resolver(self, host, port, **kw):
        self.lookups.append(host)
        ip = PUBLIC.get(host) or self.extra_names.get(host) if hasattr(self, "extra_names") else PUBLIC.get(host)
        if ip is None:
            raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
        fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(fam, socket.SOCK_STREAM, 6, "", (ip, port))]

    def opener(self, ip, port, timeout):
        self.connected.append(ip)
        return socket.create_connection(("127.0.0.1", self.port), timeout=timeout)

    def session(self, **kw):
        opts = dict(resolver=self.resolver, opener=self.opener, sleep=self.pauses.append)
        opts.update(kw)
        return SafeSession(**opts)


class Addresses(unittest.TestCase):
    def test_only_public_web_addresses_are_accepted(self):
        for url in ("ftp://jobs.example.com/", "file:///etc/passwd", "javascript:alert(1)", "data:text/html,x",
                    "https://user:pw@jobs.example.com/", "https://jobs.example.com:8443/", "http://localhost/",
                    "http://LOCALHOST./", "http://intranet/", "http://printer.local/", "http://db.internal/",
                    "http://127.0.0.1/", "http://[::1]/", "http://169.254.169.254/latest/meta-data/", "http://10.0.0.5/",
                    "http://192.168.1.1/", "http://172.16.0.1/", "http://100.64.0.1/", "http://0.0.0.0/",
                    "http://[fd00::1]/", "http://[fe80::1]/", "http://[::ffff:127.0.0.1]/", "http://2130706433/",
                    "http://0x7f000001/", "https://jobs.example.com/a b", "", "   ", None):
            with self.assertRaises(SafeFetchError, msg=url) as e:
                check_url(url)
            self.assertEqual(e.exception.kind, "invalid_address", url)
        self.assertEqual(check_url("https://jobs.example.com/careers?x=1"), ("https", "jobs.example.com", 443))
        self.assertEqual(check_url("http://jobs.example.com:80/"), ("http", "jobs.example.com", 80))

    def test_hidden_private_addresses_are_found(self):
        for ip in ("224.0.0.1", "239.1.1.1", "64:ff9b::a00:1", "64:ff9b::7f00:1", "2002:7f00:1::1", "2002:a00:1::1",
                   "::ffff:10.0.0.1", "2001::1", "64:ff9b:1::1", "198.18.0.1", "192.0.0.8", "240.0.0.1",
                   "255.255.255.255", "::", "100.127.255.254"):
            self.assertTrue(blocked_reason(ip), ip)
        for ip in ("8.8.8.8", "93.184.216.34", "2606:4700::1", "64:ff9b::808:808"):
            self.assertEqual(blocked_reason(ip), "", ip)

    def test_names_that_resolve_to_a_private_address_are_refused(self):
        def resolver(host, port, **kw):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
                    (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", port))]     # one public, one private
        with self.assertRaises(SafeFetchError) as e:
            resolve_public("jobs.example.com", 443, resolver)
        self.assertEqual(e.exception.kind, "invalid_address")
        for name in ("127.1", "017700000001"):                                          # real lookups of numeric forms
            with self.assertRaises(SafeFetchError):
                resolve_public(name, 80)

    def test_a_name_that_does_not_exist_is_a_temporary_problem_not_unsupported(self):
        def resolver(host, port, **kw):
            raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
        with self.assertRaises(SafeFetchError) as e:
            resolve_public("no-such-site.example", 443, resolver)
        self.assertEqual(e.exception.kind, "temporary")

    def test_reports_never_show_passwords_or_tokens(self):
        url = "https://me:secret@jobs.example.com/job?JobOpeningId=315418&token=abc&ptnbsid=" + "x" * 40 + "&SessionKey=1"
        out = redact_url(url)
        for leak in ("secret", "me:", "abc", "x" * 40):
            self.assertNotIn(leak, out)
        self.assertIn("JobOpeningId=315418", out)
        self.assertIn("token=hidden", out)


class Downloading(Base):
    def test_a_page_is_read_from_the_checked_address(self):
        ROUTES["/careers"] = html(b"<html>Careers</html>")
        got = self.session().fetch("http://jobs.example.com/careers", expect="html")
        self.assertEqual(got.body, b"<html>Careers</html>")
        self.assertEqual((got.status, got.content_type, got.final_url), (200, "text/html", "http://jobs.example.com/careers"))
        self.assertEqual(set(self.connected), {"93.184.216.34"})          # connected to the address that was checked
        host, path, headers = Handler.seen[-1]
        self.assertEqual((host, path), ("jobs.example.com", "/careers"))
        self.assertEqual(headers.get("Accept-Encoding"), "identity")
        self.assertIn("job-pipeline", headers.get("User-Agent"))

    def test_the_name_is_looked_up_once_per_request(self):
        ROUTES["/careers"] = html()
        s = self.session()
        s.fetch("http://jobs.example.com/careers")
        self.assertEqual(self.lookups.count("jobs.example.com"), 2)       # robots.txt, then the page: one lookup each
        self.assertEqual(len(self.connected), 2)

    def test_a_pause_between_requests(self):
        ROUTES["/careers"] = html()
        clock = [100.0]
        s = self.session(clock=lambda: clock[0])
        s.fetch("http://jobs.example.com/careers")
        self.assertEqual(self.pauses, [1.0])                              # robots.txt, pause, page

    def test_redirects_are_followed_and_every_hop_is_checked(self):
        ROUTES["/old"] = (301, {"Location": "/careers"}, b"")
        ROUTES["/careers"] = html()
        got = self.session().fetch("http://jobs.example.com/old")
        self.assertEqual(got.final_url, "http://jobs.example.com/careers")
        ROUTES["/to-private"] = (302, {"Location": "http://10.0.0.1/admin"}, b"")
        ROUTES["/to-metadata"] = (302, {"Location": "http://169.254.169.254/latest/meta-data/"}, b"")
        ROUTES["/to-localhost"] = (307, {"Location": "http://localhost/"}, b"")
        ROUTES["/to-file"] = (302, {"Location": "file:///etc/passwd"}, b"")
        for path in ("/to-private", "/to-metadata", "/to-localhost", "/to-file"):
            with self.assertRaises(SafeFetchError, msg=path) as e:
                self.session().fetch("http://jobs.example.com" + path)
            self.assertEqual(e.exception.kind, "invalid_address", path)
        self.assertNotIn("10.0.0.1", self.connected)
        self.assertNotIn("169.254.169.254", self.connected)

    def test_a_redirect_to_a_name_that_resolves_privately_is_refused(self):
        self.extra_names = {"evil.example.com": "192.168.0.10"}
        ROUTES["/go"] = (302, {"Location": "http://evil.example.com/"}, b"")
        with self.assertRaises(SafeFetchError) as e:
            self.session().fetch("http://jobs.example.com/go")
        self.assertEqual(e.exception.kind, "invalid_address")
        self.assertNotIn("192.168.0.10", self.connected)

    def test_too_many_redirects_and_loops(self):
        for i in range(8):
            ROUTES[f"/r{i}"] = (302, {"Location": f"/r{i + 1}"}, b"")
        ROUTES["/loop"] = (302, {"Location": "/loop"}, b"")
        for start in ("/r0", "/loop"):
            with self.assertRaises(SafeFetchError) as e:
                self.session(max_requests=20).fetch("http://jobs.example.com" + start)
            self.assertIn(e.exception.kind, ("http_error", "limit"), start)

    def test_status_codes_are_sorted_honestly(self):
        for status, kind in ((404, "http_error"), (410, "http_error"), (401, "access_denied"), (403, "access_denied"),
                             (429, "temporary"), (500, "temporary"), (503, "temporary")):
            ROUTES["/p"] = (status, {"Content-Type": "text/html"}, b"x")
            with self.assertRaises(SafeFetchError, msg=status) as e:
                self.session().fetch("http://jobs.example.com/p")
            self.assertEqual((e.exception.kind, e.exception.status), (kind, status))

    def test_size_limits(self):
        ROUTES["/big-declared"] = (200, {"Content-Type": "text/html", "Content-Length": str(10_000_000)}, b"")

        def streamed(h):                                   # no length announced: stopped while reading
            h.send_response(200)
            h.send_header("Content-Type", "text/html")
            h.end_headers()
            try:
                for _ in range(100):
                    h.wfile.write(b"x" * 65536)
            except (BrokenPipeError, ConnectionResetError):
                pass
        ROUTES["/big-streamed"] = streamed
        for path in ("/big-declared", "/big-streamed"):
            with self.assertRaises(SafeFetchError, msg=path) as e:
                self.session(max_bytes=1_000_000).fetch("http://jobs.example.com" + path)
            self.assertEqual(e.exception.kind, "too_large", path)

    def test_only_documents_are_accepted_and_nothing_compressed_is_unpacked(self):
        for path, headers in (("/img", {"Content-Type": "image/png"}), ("/bin", {"Content-Type": "application/octet-stream"}),
                              ("/js", {"Content-Type": "application/javascript"}),
                              ("/gz", {"Content-Type": "text/html", "Content-Encoding": "gzip"})):
            ROUTES[path] = (200, headers, b"\x1f\x8b....")
            with self.assertRaises(SafeFetchError, msg=path) as e:
                self.session().fetch("http://jobs.example.com" + path)
            self.assertEqual(e.exception.kind, "unsupported", path)
        ROUTES["/doc.pdf"] = (200, {"Content-Type": "application/pdf"}, b"%PDF-1.4")
        self.assertEqual(self.session().fetch("http://jobs.example.com/doc.pdf", expect="pdf").body, b"%PDF-1.4")
        with self.assertRaises(SafeFetchError):
            self.session().fetch("http://jobs.example.com/doc.pdf", expect="html")

    def test_a_slow_site_is_a_temporary_problem(self):
        def slow(h):
            time.sleep(2)
            h.send_response(200)
            h.end_headers()
        ROUTES["/slow"] = slow
        with self.assertRaises(SafeFetchError) as e:
            self.session(request_timeout=1.0).fetch("http://jobs.example.com/slow")
        self.assertEqual(e.exception.kind, "temporary")

    def test_a_dripping_site_hits_the_total_time_limit(self):
        def drip(h):
            h.send_response(200)
            h.send_header("Content-Type", "text/html")
            h.end_headers()
            try:
                for _ in range(40):
                    h.wfile.write(b"x")
                    h.wfile.flush()
                    time.sleep(0.1)
            except (BrokenPipeError, ConnectionResetError):
                pass
        ROUTES["/drip"] = drip
        t0 = time.monotonic()
        with self.assertRaises(SafeFetchError) as e:
            self.session(total_time=1.5, request_timeout=1.0).fetch("http://jobs.example.com/drip")
        self.assertIn(e.exception.kind, ("limit", "temporary"))
        self.assertLess(time.monotonic() - t0, 3.5)

    def test_request_budget(self):
        ROUTES["/careers"] = html()
        s = self.session(max_requests=3)
        s.fetch("http://jobs.example.com/careers")                       # robots.txt + page = 2
        s.fetch("http://jobs.example.com/careers")                       # page = 3 (robots.txt is remembered)
        with self.assertRaises(SafeFetchError) as e:
            s.fetch("http://jobs.example.com/careers")
        self.assertEqual(e.exception.kind, "limit")

    def test_connection_refused_is_temporary(self):
        def refuse(ip, port, timeout):
            raise ConnectionRefusedError(111, "Connection refused")
        with self.assertRaises(SafeFetchError) as e:
            self.session(opener=refuse).fetch("http://jobs.example.com/careers")
        self.assertEqual(e.exception.kind, "temporary")

    def test_international_names_and_unusual_characters_are_sent_safely(self):
        PUBLIC["xn--bcher-kva.example"] = "93.184.216.37"
        ROUTES["/jobs"] = html()
        ROUTES["/caf%C3%A9?q=r%C3%A9sum%C3%A9"] = html()
        ROUTES["/%E2%80%A8x"] = html()
        self.session().fetch("http://bücher.example/jobs")
        self.assertEqual(Handler.seen[-1][:2], ("xn--bcher-kva.example", "/jobs"))
        self.assertIn("xn--bcher-kva.example", self.lookups)                  # the encoded name is what gets checked
        self.session().fetch("http://jobs.example.com/café?q=résumé")
        self.assertEqual(Handler.seen[-1][1], "/caf%C3%A9?q=r%C3%A9sum%C3%A9")
        self.session().fetch("http://jobs.example.com/\u2028x")
        self.assertEqual(Handler.seen[-1][1], "/%E2%80%A8x")

    def test_unreadable_addresses_never_crash(self):
        for url in ("http://jobs.example.com:99999/", "http://[::1/", "http://exa mple.com/", "http://\udcff.example/x",
                    "http://" + "a" * 70 + ".example/"):
            with self.assertRaises(SafeFetchError, msg=url):
                self.session().fetch(url)

    def test_cookies_stay_with_their_site_and_in_memory(self):
        ROUTES["/set"] = html(**{"Set-Cookie": "PS_TOKEN=abc123; Path=/"})
        ROUTES["/again"] = html()
        s = self.session()
        s.fetch("http://jobs.example.com/set")
        s.fetch("http://jobs.example.com/again")
        self.assertEqual(Handler.seen[-1][2].get("Cookie"), "PS_TOKEN=abc123")
        s.fetch("http://careers.example.org/again")
        self.assertIsNone(Handler.seen[-1][2].get("Cookie"))             # never sent to another site
        self.assertIsNone(self.session().cookies._cookies.get("jobs.example.com"))   # a new check starts empty
        for step in s.steps:
            self.assertNotIn("abc123", repr(step))

    def test_steps_record_what_happened_without_secrets(self):
        ROUTES["/old"] = (302, {"Location": "/careers?token=xyz"}, b"")
        ROUTES["/careers?token=xyz"] = html()
        s = self.session()
        s.fetch("http://jobs.example.com/old")
        urls = [st.url for st in s.steps]
        self.assertEqual(urls, ["http://jobs.example.com/robots.txt", "http://jobs.example.com/old",
                                "http://jobs.example.com/careers?token=hidden"])
        self.assertEqual(s.steps[1].redirect_to, "http://jobs.example.com/careers?token=hidden")
        self.assertNotIn("xyz", repr(s.steps))


class ReviewFindings(Base):
    """Regression tests for the independent review of 916a40b."""

    def drip(self, lines, gap):
        def handler(h):
            try:
                h.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n")
                for line in lines():
                    h.wfile.write(line)
                    h.wfile.flush()
                    time.sleep(gap)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
        return handler

    def assert_stops_in_time(self, path, limit=2.0):
        t0 = time.monotonic()
        with self.assertRaises(SafeFetchError) as e:
            self.session(total_time=limit, request_timeout=1.0).fetch("http://jobs.example.com" + path)
        self.assertLess(time.monotonic() - t0, limit + 1.5, path)
        return e.exception

    def test_dripped_headers_cannot_outlast_the_total_time(self):
        ROUTES["/hdrs"] = self.drip(lambda: (f"X-{i}: y\r\n".encode() for i in range(1000)), 0.25)
        self.assertEqual(self.assert_stops_in_time("/hdrs").kind, "limit")

    def test_a_dripped_status_line_cannot_outlast_the_total_time(self):
        def handler(h):
            try:
                for ch in b"HTTP/1.1 200 OK" * 10:
                    h.wfile.write(bytes([ch]))
                    h.wfile.flush()
                    time.sleep(0.25)
            except OSError:
                pass
        ROUTES["/status"] = handler
        self.assertEqual(self.assert_stops_in_time("/status").kind, "limit")

    def test_endless_trailers_cannot_outlast_the_total_time(self):
        def lines():
            yield b"Transfer-Encoding: chunked\r\n\r\n2\r\nok\r\n0\r\n"
            while True:
                yield b"X-Trailer: y\r\n"
        ROUTES["/trailers-slow"] = self.drip(lines, 0.05)
        self.assertIn(self.assert_stops_in_time("/trailers-slow").kind, ("limit", "too_large"))

    def test_trailers_count_against_the_size_limit(self):
        def handler(h):
            try:
                h.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nTransfer-Encoding: chunked\r\n\r\n"
                              b"2\r\nok\r\n0\r\n")
                for _ in range(3000):
                    h.wfile.write(b"X-Trailer: " + b"y" * 1000 + b"\r\n")
                h.wfile.write(b"\r\n")
            except OSError:
                pass
        ROUTES["/trailers-big"] = handler
        with self.assertRaises(SafeFetchError) as e:
            self.session(max_bytes=1000).fetch("http://jobs.example.com/trailers-big")
        self.assertEqual(e.exception.kind, "too_large")

    def test_a_bad_redirect_address_is_an_invalid_address_not_a_crash(self):
        ROUTES["/bad"] = (302, {"Location": "http://[::1"}, b"")
        with self.assertRaises(SafeFetchError) as e:
            self.session().fetch("http://jobs.example.com/bad")
        self.assertEqual(e.exception.kind, "invalid_address")

    def test_bad_ascii_names_are_invalid_addresses_with_the_real_lookup(self):
        for url in ("http://a..example.com/", "http://" + "a" * 64 + ".com/", "http://-." + "b" * 300 + ".com/"):
            with self.assertRaises(SafeFetchError, msg=url) as e:
                SafeSession(sleep=lambda s: None).fetch(url)
            self.assertEqual(e.exception.kind, "invalid_address", url)

    def test_errors_never_carry_passwords_or_tokens(self):
        ROUTES["/go"] = (302, {"Location": "http://user:pw@jobs.example.com/x"}, b"")
        with self.assertRaises(SafeFetchError) as e:
            self.session().fetch("http://jobs.example.com/go")
        self.assertNotIn("pw", e.exception.url)
        with self.assertRaises(SafeFetchError) as e:
            self.session().fetch("http://jobs.example.com/missing?session=abc&token=SECRET")
        self.assertNotIn("SECRET", e.exception.url)
        self.assertNotIn("abc", e.exception.url)

    def test_semicolon_tokens_and_path_session_ids_are_masked(self):
        self.assertNotIn("SECRET", redact_url("https://jobs.example.com/a?a=1;token=SECRET"))
        out = redact_url("https://jobs.example.com/jobs;jsessionid=ABCDEF123/view?x=1")
        self.assertNotIn("ABCDEF123", out)
        self.assertIn("/jobs;jsessionid=hidden/view", out)

    def test_a_slow_name_lookup_is_temporary_and_counted(self):
        def slow(host, port, **kw):
            time.sleep(3)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
        t0 = time.monotonic()
        with self.assertRaises(SafeFetchError) as e:
            self.session(resolver=slow, request_timeout=1.0).fetch("http://jobs.example.com/careers")
        self.assertEqual(e.exception.kind, "temporary")
        self.assertLess(time.monotonic() - t0, 2.5)

    def test_no_lookup_once_the_request_budget_is_used(self):
        ROUTES["/careers"] = html()
        s = self.session(max_requests=2)
        s.fetch("http://jobs.example.com/careers")
        before = len(self.lookups)
        with self.assertRaises(SafeFetchError) as e:
            s.fetch("http://careers.example.org/careers")
        self.assertEqual(e.exception.kind, "limit")
        self.assertEqual(len(self.lookups), before)

    def test_look_alike_local_names_and_site_local_addresses(self):
        for url in ("http://x.\uff4c\uff4f\uff43\uff41\uff4c/", "http://[fec0::1]/"):
            with self.assertRaises(SafeFetchError, msg=url) as e:
                check_url(url)
            self.assertEqual(e.exception.kind, "invalid_address", url)
        self.assertTrue(blocked_reason("fec0::1"))

    def test_time_running_out_while_connecting_still_stops_the_check(self):
        ROUTES["/hdrs"] = self.drip(lambda: (f"X-{i}: y\r\n".encode() for i in range(1000)), 0.25)
        ROUTES["/careers"] = html()
        def slow_connect(ip, port, timeout):
            time.sleep(0.6)                              # the watchdog fires while this connection is being opened
            return self.opener(ip, port, timeout)
        s = self.session(total_time=10.0, request_timeout=1.0)
        s.fetch("http://jobs.example.com/careers")      # reads robots.txt; the page itself is fine
        s.opener = slow_connect
        s.started = time.monotonic() - 9.5              # 0.5 s left for the next request
        t0 = time.monotonic()
        with self.assertRaises(SafeFetchError) as e:
            s.fetch("http://jobs.example.com/hdrs")
        self.assertEqual(e.exception.kind, "limit")
        self.assertLess(time.monotonic() - t0, 2.0)

    def test_encoded_parameter_names_are_still_masked(self):
        for url in ("https://x.example.com/?%74oken=SECRET", "https://x.example.com/?%54OKEN=SECRET",
                    "https://x.example.com/?access%5Ftoken=SECRET", "https://x.example.com/a;%73ession=SECRET/b",
                    "https://x.example.com/?%2574oken=SECRET"):
            self.assertNotIn("SECRET", redact_url(url), url)
        self.assertEqual(redact_url("https://x.example.com/?q=nurse&page=2"), "https://x.example.com/?q=nurse&page=2")

    def test_stuck_lookups_do_not_pile_up(self):
        release = threading.Event()
        def stuck(host, port, **kw):
            release.wait(10)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
        try:
            kinds = []
            for _ in range(6):
                with self.assertRaises(SafeFetchError) as e:
                    resolve_public("jobs.example.com", 80, resolver=stuck, timeout=0.05)
                kinds.append(e.exception.kind)
                msgs = str(e.exception)
            self.assertEqual(set(kinds), {"temporary"})
            self.assertIn("still waiting", msgs)          # after four stuck lookups, no new thread is started
        finally:
            release.set()
            time.sleep(0.2)                              # the stuck lookups finish and free their places

    def test_a_lookup_that_cannot_start_gives_its_place_back(self):
        from unittest import mock
        from pipeline import safefetch
        before = safefetch._LOOKUPS._value
        with mock.patch.object(threading.Thread, "start", side_effect=RuntimeError("can't start new thread")):
            with self.assertRaises(SafeFetchError) as e:
                resolve_public("jobs.example.com", 80, resolver=self.resolver, timeout=1)
        self.assertEqual(e.exception.kind, "temporary")
        self.assertEqual(safefetch._LOOKUPS._value, before)

    def test_a_large_robots_txt_is_read_in_part(self):
        rules = b"User-agent: *\nDisallow: /private\n" + b"# padding\n" * 80_000          # about 800 KB
        ROUTES["/robots.txt"] = (200, {"Content-Type": "text/plain"}, rules)
        ROUTES["/careers"] = html()
        s = self.session()
        s.fetch("http://jobs.example.com/careers")                                        # allowed, not "too large"
        with self.assertRaises(SafeFetchError) as e:
            s.fetch("http://jobs.example.com/private")
        self.assertEqual(e.exception.kind, "not_allowed")


class Robots(Base):
    def test_disallowed_pages_are_not_requested(self):
        ROUTES["/robots.txt"] = (200, {"Content-Type": "text/plain"}, b"User-agent: *\nDisallow: /private-jobs\n")
        ROUTES["/private-jobs"] = html()
        with self.assertRaises(SafeFetchError) as e:
            self.session().fetch("http://jobs.example.com/private-jobs")
        self.assertEqual(e.exception.kind, "not_allowed")
        self.assertNotIn("/private-jobs", [p for _, p, _ in Handler.seen])

    def test_rules_for_our_agent(self):
        ROUTES["/robots.txt"] = (200, {"Content-Type": "text/plain"}, b"User-agent: job-pipeline\nDisallow: /\n")
        ROUTES["/careers"] = html()
        with self.assertRaises(SafeFetchError) as e:
            self.session().fetch("http://jobs.example.com/careers")
        self.assertEqual(e.exception.kind, "not_allowed")

    def test_missing_robots_allows_and_a_failing_one_stops_the_check(self):
        ROUTES["/careers"] = html()
        ROUTES["/robots.txt"] = (404, {"Content-Type": "text/plain"}, b"")
        self.session().fetch("http://jobs.example.com/careers")
        ROUTES["/robots.txt"] = (403, {"Content-Type": "text/plain"}, b"")             # RFC 9309: 4xx -> allowed
        self.session().fetch("http://jobs.example.com/careers")
        ROUTES["/robots.txt"] = (503, {"Content-Type": "text/plain"}, b"")             # 5xx -> try again later
        with self.assertRaises(SafeFetchError) as e:
            self.session().fetch("http://jobs.example.com/careers")
        self.assertEqual(e.exception.kind, "temporary")

    def test_robots_is_read_safely_too(self):
        ROUTES["/robots.txt"] = (302, {"Location": "http://10.0.0.1/robots.txt"}, b"")
        ROUTES["/careers"] = html()
        with self.assertRaises(SafeFetchError) as e:
            self.session().fetch("http://jobs.example.com/careers")
        self.assertEqual(e.exception.kind, "invalid_address")


@unittest.skipUnless(shutil.which("openssl"), "openssl is needed to make a test certificate")
class SecureConnections(unittest.TestCase):
    """HTTPS to the checked address, with the certificate still checked against the site NAME."""

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        key, cert = cls.dir / "key.pem", cls.dir / "cert.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(cert),
                        "-days", "1", "-subj", "/CN=jobs.example.com", "-addext", "subjectAltName=DNS:jobs.example.com"],
                       check=True, capture_output=True)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(str(cert), str(key))
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.socket = ctx.wrap_socket(cls.server.socket, server_side=True)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.cert = cert

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        ROUTES.clear()
        ROUTES["/robots.txt"] = (404, {"Content-Type": "text/plain"}, b"")
        ROUTES["/careers"] = html(b"<html>secure</html>")

    def session(self, trust):
        ctx = ssl.create_default_context(cafile=str(self.cert)) if trust else None

        def resolver(host, port, **kw):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
        return SafeSession(resolver=resolver, opener=lambda ip, port, t: socket.create_connection(("127.0.0.1", self.port), t),
                           sleep=lambda s: None, ssl_context=ctx)

    def test_a_trusted_certificate_for_the_name_works(self):
        self.assertEqual(self.session(True).fetch("https://jobs.example.com/careers").body, b"<html>secure</html>")

    def test_an_untrusted_certificate_is_refused(self):
        with self.assertRaises(SafeFetchError) as e:
            self.session(False).fetch("https://jobs.example.com/careers")
        self.assertEqual(e.exception.kind, "certificate")           # it will not fix itself, so not "temporary"

    def test_the_certificate_must_match_the_name_not_the_address(self):
        with self.assertRaises(SafeFetchError):
            self.session(True).fetch("https://careers.example.org/careers")

    def test_a_robots_txt_that_redirects_to_http_counts_as_missing(self):
        ROUTES["/robots.txt"] = (302, {"Location": "http://jobs.example.com/robots.txt"}, b"")
        self.assertEqual(self.session(True).fetch("https://jobs.example.com/careers").body, b"<html>secure</html>")

    def test_no_downgrade_from_https_to_http(self):
        ROUTES["/down"] = (302, {"Location": "http://jobs.example.com/careers"}, b"")
        with self.assertRaises(SafeFetchError) as e:
            self.session(True).fetch("https://jobs.example.com/down")
        self.assertEqual(e.exception.kind, "invalid_address")


class NoSideEffects(unittest.TestCase):
    def test_importing_does_not_touch_the_network_or_existing_collectors(self):
        code = ("import socket\n"
                "def no(*a, **k): raise AssertionError('network used at import')\n"
                "socket.create_connection = socket.getaddrinfo = no\n"
                "import pipeline.fetch as f; before = (f.fetch, f.robots_allows, f.cookie_session)\n"
                "import pipeline.safefetch\n"
                "assert before == (f.fetch, f.robots_allows, f.cookie_session)\n")
        r = subprocess.run(["python3", "-c", code], cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_nothing_downloaded_is_ever_run(self):
        src = Path(sf.__file__).read_text(encoding="utf-8")
        for word in ("eval(", "exec(", "subprocess", "os.system", "pickle", "marshal", "importlib", "__import__",
                     "compile("):
            self.assertNotIn(word, src, word)

    def test_no_proxy_is_used(self):
        src = Path(sf.__file__).read_text(encoding="utf-8")
        self.assertNotIn("urlopen", src)
        self.assertNotIn("ProxyHandler", src)


if __name__ == "__main__":
    unittest.main()
