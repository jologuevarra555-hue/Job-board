"""Employers whose own official job site refuses automatic readers, and which the owner allowed to be read anyway ("read_anyway" in
sources.json: the day of the owner's yes). See "How pages may be read" in docs/HANDOFF.md.

For these employers only, and only on hosts that are theirs (the official domain, or the hiring system named in their entry):
 * robots.txt no longer stops the reader, but the pause it asks for between two pages is still kept;
 * a page is asked for as an ordinary browser; when it is refused or answers with a robot check, Scrapling reads it (scrapling_fetch.py);
 * a broken security certificate still ends it, and so does an answer that comes from an address that is not the employer's.
Public pages only: nothing is signed in to, filled in or sent."""
import functools
from urllib.parse import urlsplit

from . import own_scraper, scrapling_fetch, site_check
from .fetch import BROWSER_UA, FetchError, _fetch_direct, cookie_session, fetch as ordinary_fetch, robots_allows
from .trust import trusted_host

_refuses: set = set()          # hosts that refused the plain download in this run and let Scrapling in: not asked the plain way again


def forget() -> None:
    """For tests."""
    _refuses.clear()


def _host(url) -> str:
    return (urlsplit(url).hostname or "").lower()


def read(url, *, theirs, expect=None, timeout=20, retries=1, max_bytes=15_000_000, backoff=2.0, opener=None, ua=None):
    """fetch.fetch() for one address. theirs(host): does this host belong to the employer?"""
    kw = {"expect": expect, "timeout": timeout, "retries": retries, "max_bytes": max_bytes, "backoff": backoff, "opener": opener}
    if own_scraper.on() or not theirs(_host(url)):
        return ordinary_fetch(url, **kw)
    problem = None
    if _host(url) not in _refuses:
        try:
            got = _fetch_direct(url, ua=BROWSER_UA, **kw)
            if not scrapling_fetch.robot_check(got.body, got.final_url):
                return _from_them(got, theirs)
            problem = FetchError(f"{url}: the site showed a robot check", status=403)
        except FetchError as e:
            if not scrapling_fetch.worth_backing_up(e):
                raise
            problem = e
        if not scrapling_fetch.backup_on():
            raise problem
    try:
        got = scrapling_fetch.backup_fetch(url, expect=expect, max_bytes=max_bytes, anyway=True)
    except FetchError as b:
        if problem is None:
            raise
        raise FetchError(f"{problem}; {b}", status=problem.status) from b
    _refuses.add(_host(url))
    return _from_them(got, theirs)


def _from_them(got, theirs):
    if not theirs(_host(got.final_url or got.url)):
        site_check.refuse(got.url, f"it sends the reader on to {_host(got.final_url)}, which is not the employer's")
    return got


def may_read(url, *, theirs) -> bool:
    """In place of robots_allows(): yes for the employer's own hosts. robots.txt is still asked for once, for the pause it wants
    (fetch.crawl_delay); one that cannot be read does not matter. For any other host the ordinary rule stays."""
    if not theirs(_host(url)):
        return robots_allows(url)
    try:
        robots_allows(url, fetch_fn=_once)
    except FetchError:
        pass
    return True


def _once(url, **kw):
    try:
        return _fetch_direct(url, expect=None, timeout=20, retries=0, max_bytes=1_000_000, backoff=0, opener=None, ua=BROWSER_UA)
    except FetchError as e:
        raise FetchError(str(e), status=404) from e       # remembered as "no rules", so it is asked only once a run


# Never read, whoever links there (owner's rule: "Where jobs may come from").
BOARDS = ("jobbank.gc.ca", "guichetemplois.gc.ca", "linkedin.com", "indeed.com", "indeed.ca", "glassdoor.ca", "glassdoor.com", "jobillico.com",
          "jobboom.com", "monster.ca", "workopolis.com", "facebook.com")


def looking(host) -> bool:
    """For scripts/find_sites.py, which looks up an allowed employer's site before it has an entry: any host but a job board."""
    return not any(host == b or host.endswith("." + b) for b in BOARDS)


def reader(source) -> tuple:
    """(fetch_fn, robots_fn) for an employer with "read_anyway". Guest cookies are kept for this run, as a browser does (PeopleSoft)."""
    def theirs(host):
        return bool(host) and trusted_host(host, source)          # no host at all (file:///...) is nobody's site
    return functools.partial(read, theirs=theirs, opener=cookie_session().keywords["opener"]), functools.partial(may_read, theirs=theirs)
