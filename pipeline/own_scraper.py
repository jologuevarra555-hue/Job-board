"""The switch to the owner's own scraper (docs/SCRAPER_PLAN.md, step 3). It is on only inside the scraper's Docker box, which sets
JOB_FINDER_SCRAPER=1 and brings the scraper itself: the folder jobs/ of jologuevarra555-hue/Scrapling, branch job-scraper.
Everywhere else (GitHub, tests, a chat) it is off and nothing changes.

When it is on:
 * every download goes through jobs/door.py: safety check, pace, a Chrome-like download, then the browser;
 * robots.txt and "noindex" no longer stop a reader (owner's rule, 2026-12-24: "How pages may be read" in docs/HANDOFF.md);
 * every browser starts with the scraper's safe settings.
What a reader sees stays the same: Fetched, or FetchError with a reason."""
import contextvars
import hashlib
import os
import threading
import time
from contextlib import contextmanager

from . import budget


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
    if _way.get() == "browser" and budget.exhausted():       # not every reader looks at the clock; a page it does not get is asked for in the next round
        from .fetch import FetchError
        raise FetchError(f"{url}: the browser's time for this employer is used")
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


# ------------------------------------------------------------------ the ways to ask for a page
# One look at an employer may ask for its pages in another way than usual (the methods of docs/DEPARTMENTS.md), and a source with "read_with": "browser" always
# does. Every page still comes through the door, with its safety check, its pace for each site and its one browser. The way goes for this look only.
LONGER = 5.0                 # seconds more between two pages in a slow look
_way = contextvars.ContextVar("way", default="usual")
_alone = threading.RLock()   # slow looks go one by one
_once = threading.Lock()


class _BrowserFirst:
    """The scraper's memory of the sites that need its browser. During a look by the method "browser" every site does. That is not written down: the next
    ordinary look must be an ordinary one, or the two could not be compared."""
    def __init__(self, memory):
        self.memory = memory

    def needs_browser(self, url) -> bool:
        return _way.get() == "browser" or self.memory.needs_browser(url)

    def browser_worked(self, url) -> None:
        if _way.get() != "browser":
            self.memory.browser_worked(url)

    def __getattr__(self, name):
        return getattr(self.memory, name)


class _Unhurried:
    """The scraper's pace, never faster than it is. During a slow look it waits longer."""
    def __init__(self, pace):
        self.pace = pace

    def wait(self, url) -> None:
        if _way.get() == "slow":
            self.pace.sleep(LONGER)
        self.pace.wait(url)

    def __getattr__(self, name):
        return getattr(self.pace, name)


def _prepare_door() -> None:
    door = _door()
    with _once:
        if not isinstance(door.memory, _BrowserFirst):
            door.memory = _BrowserFirst(door.memory)
        if not isinstance(door.pace, _Unhurried):
            door.pace = _Unhurried(door.pace)


@contextmanager
def by(method: str):
    """What is read inside is asked for by this method. Outside the owner's scraper there is no browser to begin with: then it is the usual way."""
    if method not in ("browser", "slow"):
        yield
        return
    if on():
        _prepare_door()
    if method == "slow":
        _alone.acquire()
    token = _way.set(method)
    try:
        yield
    finally:
        _way.reset(token)
        if method == "slow":
            _alone.release()


BROWSER_LANE = "browser"     # sources with "read_with": "browser" are read one after another (cli.lane), so that they keep one worker waiting, not all
BROWSER_EACH = 5 * 60        # seconds for one of them; the job pages that are left come in the next round
BROWSER_BUDGET = 30 * 60     # seconds for all of them in one round; who is left goes first in the next
spent = {"browser": 0.0}     # by them, in this program. A round is a program of its own


@contextmanager
def reading(source):
    """How pipeline/run.py reads a source: one with "read_with": "browser" shows its jobs only there (scripts/look_up.py found that out). Without the owner's
    scraper it is read as any other."""
    if source.get("read_with") != "browser" or not on():
        yield
        return
    begun = time.monotonic()
    try:
        with by("browser"), budget.at_most(BROWSER_EACH):
            yield
    finally:
        spent["browser"] += time.monotonic() - begun
