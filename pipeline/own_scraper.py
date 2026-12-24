"""The switch to the owner's own scraper (docs/SCRAPER_PLAN.md, step 3). It is on only inside the scraper's Docker box, which sets
JOB_FINDER_SCRAPER=1 and brings the scraper itself: the folder jobs/ of jologuevarra555-hue/Scrapling, branch job-scraper.
Everywhere else (GitHub, tests, a chat) it is off and nothing changes.

When it is on:
 * every download goes through jobs/door.py: safety check, pace, a Chrome-like download, then the browser;
 * robots.txt and "noindex" no longer stop a reader (owner's rule, 2026-12-24: "How pages may be read" in docs/HANDOFF.md);
 * every browser starts with the scraper's safe settings.
What a reader sees stays the same: Fetched, or FetchError with a reason."""
import hashlib
import os


def on() -> bool:
    return os.environ.get("JOB_FINDER_SCRAPER") == "1"


def _door():
    from jobs import door
    return door


def _give(ask):
    from .fetch import FetchError, Fetched, utcnow
    door = _door()
    try:
        got = ask(door)
    except door.Refused as e:
        raise FetchError(str(e), status=e.status) from e
    return Fetched(got.url, got.final_url, got.status, got.content_type, got.body,
                   hashlib.sha256(got.body).hexdigest(), utcnow())


def fetch(url, *, expect=None, retries=2, max_bytes=15_000_000, backoff=2.0, payload=None, visit=None):
    return _give(lambda door: door.fetch(url, expect=expect, retries=retries, max_bytes=max_bytes, backoff=backoff,
                                         payload=payload, visit=visit))


def render(url, *, selector=None):
    """The page as the browser shows it (HTML)."""
    return _give(lambda door: door.render(url, selector=selector))


def session():
    return _door().session()


def sync_playwright():
    from patchright.sync_api import sync_playwright as start
    return start()


def browser_error():
    from patchright.sync_api import Error
    return Error


def launch(p):
    return _door().launch(p)


def new_context(browser):
    return _door().new_context(browser)
