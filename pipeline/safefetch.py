"""Safe downloading for careers-page addresses the owner pastes into Job Finder ("Add source").

The collectors in pipeline/sources/ only ever visit the few sites written into the code. A pasted address is different:
it could point at this Codespace itself, at the cloud's internal services, or redirect there. Everything downloaded for a
pasted address goes through SafeSession, which:

  * accepts only http:// and https:// addresses on the standard ports (80, 443), with no "user:password@" part, and no
    local or internal names (checked on the name's standard encoded form, so look-alike letters do not slip through);
  * looks the name up once, with a time limit, and refuses unless EVERY address it resolves to is public: no loopback,
    private, link-local (including the cloud metadata address 169.254.169.254), shared (100.64/10), multicast,
    reserved, site-local or unspecified addresses, and none hidden inside IPv6 forms (::ffff:, NAT64 64:ff9b::/96,
    6to4 2002::/16, Teredo);
  * then connects to that checked address itself (so a second, different answer from the name server cannot redirect
    the connection), while still checking the site's HTTPS certificate against its name;
  * follows redirects by hand, at most MAX_REDIRECTS, checking every hop the same way, and never from https to http;
  * honours robots.txt (RFC 9309: a missing or 4xx robots.txt allows; a 5xx or unreachable one stops the check; only
    the first 500 KB of a robots.txt are read);
  * limits each session to a number of requests and a total time that nothing can outlast (a watchdog closes the
    connection when the time is up, whatever the site is doing), each wait to a time per step, and each response to a
    size that counts every byte received (status line, headers, body and any trailing data);
  * accepts only text, HTML, XML, JSON and PDF, asks for uncompressed responses and refuses compressed ones;
  * waits at least DELAY seconds between requests;
  * keeps cookies in memory for the session only (some job sites need them), never on disk, never in reports;
  * masks passwords, tokens and session ids in every address it reports, including in its errors;
  * never runs anything it downloads. It returns bytes; parsing happens elsewhere.

Proxies are deliberately not used: the destination must be the checked address. No network access happens at import."""
import hashlib
import http.client
import ipaddress
import re
import socket
import ssl
import threading
import time
import urllib.robotparser
from dataclasses import dataclass, field
from http.cookiejar import CookieJar
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit
from urllib.request import Request

from .fetch import AGENT, UA, Fetched, utcnow

ALLOWED_PORTS = {None, 80, 443}
MAX_REDIRECTS = 5
MAX_REQUESTS = 8              # per session (one "Check site"), robots.txt files included
MAX_BYTES = 3_000_000         # per response body
HEADER_ALLOWANCE = 64_000     # status line, headers and trailers, on top of the body limit
ROBOTS_BYTES = 500_000        # RFC 9309: at least 500 KiB of a robots.txt are read; the rest is ignored
REQUEST_TIMEOUT = 15.0        # seconds, per network wait
TOTAL_TIME = 60.0             # seconds, per session: nothing outlasts it
DELAY = 1.0                   # seconds between requests
ALLOWED_TYPES = ("text/html", "application/xhtml+xml", "text/xml", "application/xml", "application/rss+xml",
                 "application/atom+xml", "application/json", "application/ld+json", "text/plain", "application/pdf")
BLOCKED_NAMES = ("localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback")
BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain", ".home.arpa", ".lan", ".intranet", ".corp")
SECRET_KEYS = ("token", "key", "sig", "signature", "session", "sid", "auth", "password", "pass", "pwd", "secret",
               "code", "ticket", "jwt", "access", "credential")
NAT64 = ipaddress.ip_network("64:ff9b::/96")
NAT64_LOCAL = ipaddress.ip_network("64:ff9b:1::/48")
SITE_LOCAL = ipaddress.ip_network("fec0::/10")


class SafeFetchError(Exception):
    """kind is one of:
      invalid_address  the address is not an allowed public web address (nothing was requested, or a redirect was refused)
      certificate      the site's security certificate could not be verified for its name (will not fix itself)
      not_allowed      robots.txt does not allow reading it
      access_denied    the site answered 401 or 403
      temporary        timeout, connection failure, name not found, HTTP 429 or 5xx: worth trying again later
      http_error       another HTTP error (for example 404), or too many redirects
      too_large        the response is bigger than the limit
      unsupported      a kind of content this checker does not read, or a compressed response
      limit            this check reached its request or time budget
    .url is always the masked address (no password, no tokens): safe to show."""

    def __init__(self, kind, message, url=None, status=None):
        super().__init__(message)
        self.kind, self.status = kind, status
        self.url = redact_url(url) if url else None


# ------------------------------------------------------------------ addresses
def blocked_reason(ip) -> str:
    """'' when the address is public; otherwise why not."""
    ip = ipaddress.ip_address(ip)
    if ip.version == 6:
        if ip.ipv4_mapped:
            return blocked_reason(ip.ipv4_mapped) or ""
        if ip in NAT64:
            return blocked_reason(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
        if ip in NAT64_LOCAL:
            return "local NAT64 address"
        if ip.sixtofour:
            return blocked_reason(ip.sixtofour)
        if ip.teredo:
            return "Teredo tunnel address"
        if ip in SITE_LOCAL:
            return "site-local address"
    for test, why in ((ip.is_loopback, "loopback address"), (ip.is_link_local, "link-local address"),
                      (ip.is_multicast, "multicast address"), (ip.is_unspecified, "unspecified address"),
                      (ip.is_reserved, "reserved address"), (ip.is_private, "private address")):
        if test:
            return why
    if not ip.is_global:
        return "non-public address"
    return ""


def _ascii_host(host: str, url) -> str:
    """The site name in its standard encoded (IDNA) form; raises invalid_address if it is not a valid name."""
    host = host.rstrip(".").lower()
    if ":" in host:                                    # an IPv6 literal
        return host
    try:
        out = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise SafeFetchError("invalid_address", "The site name in this address is not valid.", url) from None
    if not out or len(out) > 253:
        raise SafeFetchError("invalid_address", "The site name in this address is not valid.", url)
    return out


def check_url(url: str):
    """-> (scheme, ascii host, port) for an acceptable address; raises SafeFetchError('invalid_address') otherwise.
    Only the shape of the address is checked here; the name's addresses are checked when it is looked up."""
    if not isinstance(url, str) or not url.strip():
        raise SafeFetchError("invalid_address", "No address was given.")
    if len(url) > 2048 or any(c in url for c in "\r\n\t\x00 "):
        raise SafeFetchError("invalid_address", "The address contains spaces or control characters.", url)
    try:
        s = urlsplit(url.strip())
        host, port = s.hostname, s.port
    except ValueError:
        raise SafeFetchError("invalid_address", "This is not a valid web address.", url) from None
    if s.scheme.lower() not in ("http", "https"):
        raise SafeFetchError("invalid_address", "Only http:// and https:// web addresses can be checked.", url)
    if "@" in s.netloc:
        raise SafeFetchError("invalid_address", "Addresses with a user name or password are not accepted.", url)
    if not host:
        raise SafeFetchError("invalid_address", "The address has no site name.", url)
    if port not in ALLOWED_PORTS:
        raise SafeFetchError("invalid_address", "Only the standard web ports (80 and 443) are allowed.", url)
    host = _ascii_host(host, url)
    single_label = "." not in host and ":" not in host       # "intranet", "2130706433", "0x7f000001"
    if host in BLOCKED_NAMES or host.endswith(BLOCKED_SUFFIXES) or single_label:
        raise SafeFetchError("invalid_address", "This is a local or internal name, not a public website.", url)
    try:
        literal = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        literal = None
    if literal is not None and ("%" in host or blocked_reason(literal)):
        raise SafeFetchError("invalid_address", f"This points to a {blocked_reason(literal) or 'scoped address'}, "
                                                "not a public website.", url)
    return s.scheme.lower(), host, port or (443 if s.scheme.lower() == "https" else 80)


def normalize_url(url: str) -> str:
    """The address in the plain-ASCII form sent on the wire: the site name in its standard encoded form
    ("bücher.example" -> "xn--bcher-kva.example"), other characters in the path and query percent-encoded."""
    scheme, host, _ = check_url(url)
    s = urlsplit(url.strip())
    netloc = (f"[{host}]" if ":" in host else host) + (f":{s.port}" if s.port else "")
    path = quote(s.path or "/", safe="/%:@!$&'()*+,;=-._~")
    query = quote(s.query, safe="=&%/:?@!$'()*+,;-._~")
    return urlunsplit((scheme, netloc, path, query, ""))


_LOOKUPS = threading.BoundedSemaphore(4)               # lookups still running, including ones given up on


def resolve_public(host: str, port: int, resolver=socket.getaddrinfo, timeout: float = REQUEST_TIMEOUT) -> str:
    """Look the name up once, within `timeout` seconds. Every answer must be public; returns the address to connect to."""
    out = {}
    if not _LOOKUPS.acquire(blocking=False):           # earlier lookups are stuck: don't pile up more waiting threads
        raise SafeFetchError("temporary", "Earlier site-name lookups are still waiting. Try again later.")

    def look():
        try:
            out["infos"] = resolver(host, port, proto=socket.IPPROTO_TCP)
        except BaseException as e:                     # handed to the caller below
            out["error"] = e
        finally:
            _LOOKUPS.release()
    t = threading.Thread(target=look, daemon=True)
    try:
        t.start()
    except RuntimeError:                               # no thread could be started: give the place back
        _LOOKUPS.release()
        raise SafeFetchError("temporary", "The site name could not be looked up right now. Try again later.")
    t.join(timeout)
    if t.is_alive():
        raise SafeFetchError("temporary", "Looking up the site name took too long. Try again later.")
    e = out.get("error")
    if isinstance(e, socket.gaierror):
        raise SafeFetchError("temporary", f"The site name could not be found ({e.strerror or e}). Check the address, "
                                          "or try again later.")
    if isinstance(e, (UnicodeError, ValueError)):
        raise SafeFetchError("invalid_address", "The site name in this address is not valid.")
    if isinstance(e, OSError):
        raise SafeFetchError("temporary", f"The site name could not be looked up ({e.__class__.__name__}).")
    if e is not None:
        raise SafeFetchError("temporary", f"The site name could not be looked up ({e.__class__.__name__}).")
    addrs = []
    for family, _, _, _, sockaddr in out.get("infos") or []:
        if family in (socket.AF_INET, socket.AF_INET6):
            addrs.append(sockaddr[0].split("%")[0])
    if not addrs:
        raise SafeFetchError("temporary", "The site name has no address.")
    for a in addrs:
        why = blocked_reason(a)
        if why:
            raise SafeFetchError("invalid_address", f"This site name points to a {why}, not a public website.")
    return addrs[0]


def open_socket(ip: str, port: int, timeout: float):
    return socket.create_connection((ip, port), timeout=timeout)


def _secret(name: str, value: str) -> bool:
    name = unquote(unquote(name.replace("+", " ")))       # "%74oken" and "%2574oken" are still "token"
    return any(w in name.lower() for w in SECRET_KEYS) or len(unquote(value)) >= 32


def redact_url(url) -> str:
    """The address as it may appear in a report: no user name or password, and the values of query parameters and
    path parameters (";jsessionid=...") that look like tokens or session ids replaced by 'hidden'."""
    try:
        s = urlsplit(str(url))
        netloc = s.netloc.rsplit("@", 1)[-1]
    except ValueError:
        return "(unreadable address)"
    path = re.sub(r";([^/;=]*)=([^/;]*)", lambda m: f";{m.group(1)}=hidden" if _secret(m.group(1), m.group(2))
                  else m.group(0), s.path)
    parts = []
    for p in re.split(r"([&;])", s.query):
        if p in ("&", ";") or "=" not in p:
            parts.append(p)
            continue
        k, v = p.split("=", 1)
        parts.append(f"{k}=hidden" if _secret(k, v) else p)
    return urlunsplit((s.scheme, netloc, path, "".join(parts), ""))


# ------------------------------------------------------------------ connections pinned to a checked address
def _guard(conn, sock):
    """Make `sock` the one the watchdog cuts. If the total time ran out while connecting (the watchdog found nothing to
    cut), close it now. The watchdog sets `expired` before looking at `live`, and this sets `live` before looking at
    `expired`, so one of the two always sees the other."""
    conn.live = sock
    expired = getattr(conn, "expired", None)
    if expired is not None and expired.is_set():
        try:
            sock.close()
        finally:
            raise TimeoutError("the total time ran out while connecting")
    return sock


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host, port, ip, timeout, opener):
        super().__init__(host, port, timeout=timeout)
        self._ip, self._opener = ip, opener

    def connect(self):
        self.sock = _guard(self, self._opener(self._ip, self.port, self.timeout))


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, port, ip, timeout, opener, context):
        super().__init__(host, port, timeout=timeout, context=context)
        self._ip, self._opener = ip, opener

    def connect(self):
        raw = _guard(self, self._opener(self._ip, self.port, self.timeout))      # cut-able even during the handshake
        self.sock = _guard(self, self._context.wrap_socket(raw, server_hostname=self.host))  # certificate checked against the NAME


class _TooMuch(Exception):
    pass


class _Counted:
    """The response stream, counting every byte read from it (status line, headers, body, trailers)."""

    def __init__(self, fp, cap):
        self.fp, self.cap, self.n = fp, cap, 0

    def _add(self, n):
        self.n += n
        if self.n > self.cap:
            raise _TooMuch()

    def readline(self, *a):
        d = self.fp.readline(*a)
        self._add(len(d))
        return d

    def read(self, *a):
        d = self.fp.read(*a)
        self._add(len(d))
        return d

    def read1(self, *a):
        d = self.fp.read1(*a)
        self._add(len(d))
        return d

    def readinto(self, b):
        n = self.fp.readinto(b)
        self._add(n or 0)
        return n

    def peek(self, *a):
        return self.fp.peek(*a)

    def flush(self):
        pass

    def close(self):
        self.fp.close()

    @property
    def closed(self):
        return self.fp.closed


def _counted_response(cap):
    class Response(http.client.HTTPResponse):
        def __init__(self, sock, *a, **k):
            super().__init__(sock, *a, **k)
            self.fp = _Counted(self.fp, cap)
    return Response


class _Resp:                                         # what http.cookiejar needs from a response
    def __init__(self, headers):
        self._h = headers

    def info(self):
        return self._h


@dataclass
class Step:
    """One request, as it may appear in a report (no cookies, no headers, tokens masked)."""
    url: str
    status: int = 0
    content_type: str = ""
    size: int = 0
    ms: int = 0
    redirect_to: str = ""
    error: str = ""


@dataclass
class SafeSession:
    """One "Check site": a request and time budget, robots.txt answers and cookies, all in memory."""
    max_requests: int = MAX_REQUESTS
    max_bytes: int = MAX_BYTES
    total_time: float = TOTAL_TIME
    request_timeout: float = REQUEST_TIMEOUT
    delay: float = DELAY
    resolver: object = socket.getaddrinfo
    opener: object = open_socket
    sleep: object = time.sleep
    clock: object = time.monotonic
    ssl_context: object = None
    steps: list = field(default_factory=list)

    def __post_init__(self):
        self.requests = 0
        self.started = self.clock()
        self.last = None
        self.cookies = CookieJar()
        self._robots = {}
        self.ssl_context = self.ssl_context or ssl.create_default_context()

    # -------------------------------------------------------------- budget
    def _left(self) -> float:
        return self.total_time - (self.clock() - self.started)

    def _wait_budget(self, url) -> float:
        left = self._left()
        if left <= 0:
            raise SafeFetchError("limit", f"This check reached its time limit of {int(self.total_time)} seconds.", url)
        return min(self.request_timeout, left)

    def _one_request(self, url):
        if self.requests >= self.max_requests:
            raise SafeFetchError("limit", f"This check reached its limit of {self.max_requests} requests.", url)
        self._wait_budget(url)
        if self.last is not None:
            wait = self.delay - (self.clock() - self.last)
            if wait > 0:
                self.sleep(min(wait, max(0.0, self._left())))
        self.requests += 1

    # -------------------------------------------------------------- one HTTP exchange, no redirects
    def _exchange(self, url, accept, body_cap, truncate=False):
        scheme, host, port = check_url(url)
        url = normalize_url(url)
        self._one_request(url)                         # the budget is checked before the name is even looked up
        ip = resolve_public(host, port, self.resolver, self._wait_budget(url))
        timeout = self._wait_budget(url)
        conn = (_PinnedHTTPS(host, port, ip, timeout, self.opener, self.ssl_context) if scheme == "https"
                else _PinnedHTTP(host, port, ip, timeout, self.opener))
        conn.response_class = _counted_response(body_cap + HEADER_ALLOWANCE)
        s = urlsplit(url)
        path = (s.path or "/") + ("?" + s.query if s.query else "")
        req = Request(url, headers={"User-Agent": UA})
        self.cookies.add_cookie_header(req)
        headers = {"Host": s.netloc, "User-Agent": UA, "Accept": accept, "Accept-Encoding": "identity",
                   "Connection": "close"}
        if req.get_header("Cookie"):
            headers["Cookie"] = req.get_header("Cookie")
        step = Step(redact_url(url))
        self.steps.append(step)
        t0 = time.monotonic()
        expired = conn.expired = threading.Event()

        def watchdog():                                # the total time is up: cut the connection, whatever is happening
            expired.set()
            sock = getattr(conn, "live", None)         # http.client drops conn.sock once a response starts; we keep it
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        timer = threading.Timer(max(0.0, self._left()), watchdog)
        timer.daemon = True
        timer.start()
        too_large = SafeFetchError("too_large", f"The response is larger than {body_cap // 1_000_000 or body_cap // 1000} "
                                                f"{'MB' if body_cap >= 1_000_000 else 'KB'}.", url)
        try:
            conn.request("GET", path, headers=headers)
            resp = conn.getresponse()
            step.status = resp.status
            self.cookies.extract_cookies(_Resp(resp.msg), req)
            ctype = (resp.getheader("Content-Type") or "").split(";")[0].strip().lower()
            step.content_type = ctype
            body = b""
            if resp.status not in (301, 302, 303, 307, 308):
                length = resp.getheader("Content-Length")
                if not truncate and length and length.isdigit() and int(length) > body_cap:
                    raise too_large
                enc = (resp.getheader("Content-Encoding") or "identity").strip().lower()
                if enc not in ("identity", ""):
                    raise SafeFetchError("unsupported", f"The site sent compressed content ({enc}) although it was "
                                                        "asked not to; it is not unpacked.", url)
                chunks, total = [], 0
                while True:
                    # each wait is bounded by the timeout set when connecting, and the watchdog bounds the total
                    chunk = resp.read1(65536)          # what has arrived, not "wait until 64 KB"
                    if not chunk:
                        break
                    if total + len(chunk) > body_cap:
                        if truncate:
                            chunks.append(chunk[:body_cap - total])
                            total = body_cap
                            break
                        raise too_large
                    total += len(chunk)
                    chunks.append(chunk)
                body = b"".join(chunks)
            if expired.is_set():                       # cut off by the watchdog: never a successful partial page
                raise SafeFetchError("limit", f"This check reached its time limit of {int(self.total_time)} seconds.", url)
            step.size = len(body)
            return resp.status, resp.getheader("Location"), ctype, body
        except SafeFetchError as e:
            if expired.is_set() and e.kind == "temporary":
                e = SafeFetchError("limit", f"This check reached its time limit of {int(self.total_time)} seconds.", url)
            step.error = e.kind
            raise e from None
        except _TooMuch:
            if truncate:                               # only the robots.txt reader truncates; trailing data is ignored
                step.error = "too_large"
                raise SafeFetchError("too_large", "The robots.txt response is too large.", url) from None
            step.error = "too_large"
            raise too_large from None
        except Exception as e:                         # nothing unexpected escapes as anything but a SafeFetchError
            if expired.is_set():
                kind, msg = "limit", f"This check reached its time limit of {int(self.total_time)} seconds."
            elif isinstance(e, ssl.SSLCertVerificationError):
                kind, msg = "certificate", "The site's security certificate could not be verified for its name."
            elif isinstance(e, (socket.timeout, TimeoutError)):
                kind, msg = "temporary", "The site took too long to answer."
            elif isinstance(e, ssl.SSLError):
                kind, msg = "temporary", f"A secure connection could not be made ({e.reason or e.__class__.__name__})."
            elif isinstance(e, http.client.InvalidURL):
                kind, msg = "invalid_address", "The address contains characters that cannot be sent."
            elif isinstance(e, (OSError, http.client.HTTPException)):
                kind, msg = "temporary", f"The connection failed ({e.__class__.__name__})."
            elif isinstance(e, (ValueError, UnicodeError)):
                kind, msg = "invalid_address", "The address could not be read."
            else:
                kind, msg = "temporary", f"The download failed ({e.__class__.__name__})."
            step.error = kind
            raise SafeFetchError(kind, msg, url) from None
        finally:
            timer.cancel()
            step.ms = int((time.monotonic() - t0) * 1000)
            self.last = self.clock()
            conn.close()

    # -------------------------------------------------------------- redirects, status codes, content types
    def _get(self, url, accept, *, types=ALLOWED_TYPES, check_robots=True, body_cap=None, truncate=False):
        current = url
        for hop in range(MAX_REDIRECTS + 1):
            check_url(current)                        # before anything else, including robots.txt
            if check_robots and not self.robots_allows(current):
                raise SafeFetchError("not_allowed", "The site's robots.txt does not allow automated reading of this page.",
                                     current)
            status, location, ctype, body = self._exchange(current, accept, body_cap or self.max_bytes, truncate)
            if status in (301, 302, 303, 307, 308):
                if not location:
                    raise SafeFetchError("http_error", "The site sent a redirect without an address.", current, status)
                try:
                    nxt = urljoin(current, location.strip())
                    nxt_scheme = urlsplit(nxt).scheme
                except ValueError:
                    raise SafeFetchError("invalid_address", "The site redirected to an address that is not valid.",
                                         current, status) from None
                if urlsplit(current).scheme == "https" and nxt_scheme == "http":
                    raise SafeFetchError("invalid_address", "The site redirected from a secure (https) address to an "
                                                            "insecure (http) one; it was not followed.", nxt, status)
                check_url(nxt)                        # the next hop must be acceptable before anything else happens
                self.steps[-1].redirect_to = redact_url(nxt)
                current = nxt
                continue
            if status in (401, 403):
                raise SafeFetchError("access_denied", f"The site refused access (HTTP {status}).", current, status)
            if status == 429 or 500 <= status <= 599:
                raise SafeFetchError("temporary", f"The site is busy or having problems (HTTP {status}).", current, status)
            if status >= 400:
                raise SafeFetchError("http_error", f"The site answered HTTP {status}.", current, status)
            if types and not any(ctype == t for t in types):
                raise SafeFetchError("unsupported", f"This is not a web page or document this checker reads "
                                                    f"({ctype or 'unknown type'}).", current, status)
            return current, status, ctype, body
        raise SafeFetchError("http_error", f"The site redirected more than {MAX_REDIRECTS} times.", current)

    def fetch(self, url, *, expect=None, **_ignored) -> Fetched:
        """Same result shape as pipeline.fetch.fetch, so existing parsers can read what this returns.
        expect='html' or 'pdf' narrows the accepted content types. Raises only SafeFetchError."""
        types = {"html": ("text/html", "application/xhtml+xml"), "pdf": ("application/pdf",)}.get(expect, ALLOWED_TYPES)
        final, status, ctype, body = self._get(url, "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.5",
                                               types=types)
        # the real addresses, for following links; anything shown to a person must go through redact_url()
        return Fetched(url, final, status, ctype, body, hashlib.sha256(body).hexdigest(), utcnow())

    def robots_allows(self, url) -> bool:
        """RFC 9309: robots.txt missing, 4xx, or not fetchable because of its own redirects -> allowed; 5xx, unreachable or
        a time/request limit -> SafeFetchError (the check stops). Only the first ROBOTS_BYTES are read."""
        s = urlsplit(url)
        origin = f"{s.scheme}://{s.netloc.rsplit('@', 1)[-1]}"
        if origin not in self._robots:
            parser = urllib.robotparser.RobotFileParser()
            try:
                _, status, _, body = self._get(origin + "/robots.txt", "text/plain,*/*;q=0.5", types=None,
                                               check_robots=False, body_cap=ROBOTS_BYTES, truncate=True)
                parser.parse(body.decode("utf-8", errors="replace").splitlines())
            except SafeFetchError as e:
                unavailable = ((e.kind in ("http_error", "access_denied") and e.status and 400 <= e.status < 500)
                               or (e.kind == "invalid_address" and e.status in (301, 302, 303, 307, 308))
                               or (e.kind == "http_error" and e.status is None))           # too many redirects
                if unavailable:
                    parser.parse([])                 # RFC 9309 "unavailable": no rules, everything allowed
                else:
                    raise
            self._robots[origin] = parser
        return self._robots[origin].can_fetch(AGENT, url)
