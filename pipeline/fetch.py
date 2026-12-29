"""Fetching only: HTTP with timeouts, bounded retries, a size cap and a robots.txt check.
Nothing here knows what a job posting is."""
import functools
import hashlib
import time
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
from http.client import HTTPException
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPCookieProcessor, Request

from . import injection, own_scraper, site_check
from .public_web import opener as public_opener, read_body, urlopen, web_address
from .robots import Robots

AGENT = "job-pipeline"
UA = f"{AGENT}/0.1 (personal job search; low volume)"
# Sent only for sources with "browser_identity": true in sources.json (the owner's decision for AHS, 2026-12-15: its
# site refuses the honest robot name above). robots.txt is still honoured, using its rules for every visitor ("*").
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")
RETRY_STATUS = {429, 500, 502, 503, 504}


SHOWED_CHECK = "the site showed a robot check"


class FetchError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


# How old a saved copy of a job page may get before it is read again (sources.json "refresh_hours" overrides it).
# Collect jobs runs every 3 hours, and every run reads each site's job list in full, so a new posting is found within
# hours and a closed one drops off the list. A posting already saved is only read again when the list shows it changed
# (a new closing date, say) or after a week, as a safety check for silent edits.
DEFAULT_REFRESH_HOURS = 168


@dataclass
class Fetched:
    url: str
    final_url: str
    status: int
    content_type: str
    body: bytes
    sha256: str
    fetched_at: str

    def __post_init__(self):
        """Every page comes through here, whichever way it was read. One with hidden orders for an AI is not used."""
        if "html" in (self.content_type or "") and isinstance(self.body, bytes):
            refuse_hidden_orders(self.url, self.body.decode("utf-8", errors="replace"))


def refuse_hidden_orders(url, html: str) -> None:
    if mark := injection.hidden_orders(html):
        raise FetchError(f"{url}: {mark}")


def wait_after(e, backoff, attempt) -> float:
    """Seconds to wait before trying again: the site's Retry-After (up to 2 minutes), 15 s, 30 s, ... after "too many
    requests" (HTTP 429), else the usual short backoff."""
    if e.code == 429:
        try:
            return min(120.0, float(e.headers.get("Retry-After")))
        except (TypeError, ValueError, AttributeError):
            return 15.0 * (attempt + 1)
    return backoff * (attempt + 1)


def unpacked(body: bytes, encoding, max_bytes: int, url: str) -> bytes:
    """The answer as text or a file. We never ask for compressed answers, but some servers (Rise People, 2026-12-22) send
    them anyway; read as they are, their robots.txt looked like a file without rules."""
    encoding = (encoding or "").strip().lower()
    if encoding in ("", "identity", "none"):           # "none" is not a real name, but Grand Théâtre de Québec's server says it
        return body
    if encoding not in ("gzip", "x-gzip", "deflate"):
        raise FetchError(f"{url}: the site sent compressed content ({encoding}) that cannot be read")
    for window in (zlib.MAX_WBITS | 32, -zlib.MAX_WBITS):        # gzip or zlib; some servers send "deflate" without a header
        try:
            reader = zlib.decompressobj(window)
            out = reader.decompress(body, max_bytes + 1)
        except zlib.error:
            continue
        if len(out) > max_bytes:
            raise FetchError(f"{url}: response larger than {max_bytes} bytes")
        if reader.eof:                                 # a stream that stops halfway is not the site's whole answer
            return out
    raise FetchError(f"{url}: the site's compressed answer could not be unpacked")


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fetch(url, *, expect=None, timeout=20, retries=2, max_bytes=15_000_000, backoff=2.0, opener=None, ua=UA) -> Fetched:
    """expect: None, 'html' or 'pdf'. A mismatch is an error, not a silent success.
    opener: only for cookie_session(); everything else downloads without cookies, as before.
    When the site refuses, rate-limits, errors or drops the connection even after the retries, Scrapling tries the same
    address once more (scrapling_fetch.backup_fetch: only while collection runs as a program). If that fails too, the
    original error is raised, with the backup's reason added. The same when the site answers with a robot check instead of the page
    (2026-12-29: some 220 employers' sites began to do so overnight).
    Inside the owner's own scraper (own_scraper.py) the page comes from there instead.
    Only public web addresses are read (public_web.py)."""
    web_address(url)
    if own_scraper.on():
        return _theirs(own_scraper.fetch(on_the_wire(url), expect=expect, retries=retries, max_bytes=max_bytes, backoff=backoff,
                                         visit=opener))
    try:
        got = _fetch_direct(url, expect=expect, timeout=timeout, retries=retries, max_bytes=max_bytes,
                            backoff=backoff, opener=opener, ua=ua)
    except FetchError as e:
        from . import scrapling_fetch
        if not (scrapling_fetch.backup_on() and scrapling_fetch.worth_backing_up(e)):
            raise
        try:
            got = scrapling_fetch.backup_fetch(url, expect=expect, max_bytes=max_bytes)
        except FetchError as b:
            raise FetchError(f"{e}; {b}", status=e.status) from e
        print(f"Scrapling backup read {url} after: {e}", flush=True)
        return _theirs(got)
    from . import scrapling_fetch
    if scrapling_fetch.backup_on() and scrapling_fetch.shows_check(url, got.body, got.final_url):
        problem = f"{url}: {SHOWED_CHECK}"
        try:
            got = scrapling_fetch.backup_fetch(url, expect=expect, max_bytes=max_bytes, check=True)
        except FetchError as b:
            raise FetchError(f"{problem}; {b}", status=403) from b
        print(f"Scrapling backup read {url} after: {problem}", flush=True)
    return _theirs(got)


def _theirs(got: Fetched) -> Fetched:
    """The page, unless the site sent the reader on to someone else's (site_check.py): then FetchError."""
    site_check.arrived(got.url, got.final_url, got.body)
    return got


def on_the_wire(url: str) -> str:
    """The address as sent: accented letters in it are written as %C3%A9, the way browsers do (Circle K, Bird)."""
    return url if url.isascii() else quote(url, safe="%/:=&?#+~!$,;'@()*[]")


def _fetch_direct(url, *, expect, timeout, retries, max_bytes, backoff, opener, ua) -> Fetched:
    web_address(url)
    for attempt in range(retries + 1):
        try:
            headers = {"User-Agent": ua, "Accept": "*/*"}
            if ua != UA:
                headers.update({"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                                "Accept-Language": "en-CA,en;q=0.9"})
            req = Request(on_the_wire(url), headers=headers)
            with (opener.open(req, timeout=timeout) if opener else urlopen(req, timeout=timeout)) as r:
                body = read_body(r, max_bytes)
                if len(body) > max_bytes:
                    raise FetchError(f"{url}: response larger than {max_bytes} bytes")
                body = unpacked(body, r.headers.get("Content-Encoding"), max_bytes, url)
                got = Fetched(url, r.geturl(), r.status, r.headers.get_content_type(), body,
                              hashlib.sha256(body).hexdigest(), utcnow())
        except HTTPError as e:
            if e.code in RETRY_STATUS and attempt < retries:
                time.sleep(wait_after(e, backoff, attempt))
                continue
            raise FetchError(f"{url}: HTTP {e.code}", status=e.code) from e
        except (URLError, TimeoutError, ConnectionError, HTTPException) as e:      # HTTPException: the page was cut off on its way (Caledon)
            if attempt < retries:
                time.sleep(backoff * (attempt + 1))
                continue
            raise FetchError(f"{url}: {e}") from e
        if expect == "pdf" and not got.body.startswith(b"%PDF-"):
            raise FetchError(f"{url}: expected a PDF but got {got.content_type}")
        if expect == "html" and "html" not in got.content_type:
            raise FetchError(f"{url}: expected HTML but got {got.content_type}")
        return got
    raise FetchError(f"{url}: gave up")  # pragma: no cover


def cookie_session():
    """A fetch function that keeps cookies for one run, the way a browser does. Some sites (Oracle PeopleSoft, used by
    the City of Calgary) answer a public job page with "You must have cookies enabled" without them. The cookies are
    anonymous guest-session cookies held in memory only: nothing is saved, nothing is signed in to."""
    if own_scraper.on():
        return functools.partial(fetch, opener=own_scraper.session())
    return functools.partial(fetch, opener=public_opener(HTTPCookieProcessor(CookieJar())))


_robots_cache: dict = {}


def browser_fetch(url, **kw):
    """fetch() with an ordinary browser's name (sources with "browser_identity": true only)."""
    kw.setdefault("ua", BROWSER_UA)
    return fetch(url, **kw)


def browser_robots_allows(url) -> bool:
    """robots.txt read as a browser, checked against its rules for every visitor ("*")."""
    return robots_allows(url, fetch_fn=browser_fetch, agent="*")


def robots_allows(url, fetch_fn=fetch, agent=AGENT, retries=3) -> bool:
    """True if robots.txt permits our agent. A missing robots.txt (404) means allowed.
    If robots.txt cannot be read for any other reason we raise, so nothing is fetched.
    Inside the owner's own scraper it is not asked for (owner's rule, 2026-12-24)."""
    web_address(url)
    if own_scraper.on():
        return True
    s = urlsplit(url)
    root = f"{s.scheme}://{s.netloc}"
    key = (root, agent)
    if key not in _robots_cache:
        try:
            got = fetch_fn(root + "/robots.txt", retries=retries)
            if b"\0" in got.body or got.body.startswith(b"\x1f\x8b"):       # not text: its rules are unknown, so stop
                raise FetchError(f"{root}/robots.txt could not be read as text")
            parser = Robots(got.body.decode("utf-8", errors="replace"))
        except FetchError as e:
            if e.status in (404, 410):
                parser = Robots()
            else:
                raise
        _robots_cache[key] = parser
    return _robots_cache[key].can_fetch(agent, url)


def crawl_delay(url, agent=AGENT) -> float:
    """The seconds robots.txt asks for between two requests (0 when it asks for none). Fetches nothing: call it after
    robots_allows() has read that site's robots.txt."""
    s = urlsplit(url)
    parser = _robots_cache.get((f"{s.scheme}://{s.netloc}", agent))
    return (parser.crawl_delay(agent) if parser else None) or 0.0
