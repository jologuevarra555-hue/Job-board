"""A real browser for the few job lists that are only built inside a browser (Dayforce careers sites; the owner chose this
on 2026-12-21). It drives the Google Chrome that GitHub's ubuntu runners already have, through the Playwright library
(requirements.txt), so no browser is downloaded and the Collect jobs workflow needs no extra step.

Rules, the same as for every other reader:
 * robots.txt is checked by the caller before any page is opened here;
 * only the page asked for is opened; images, fonts and media are not downloaded;
 * nothing is typed, submitted or signed in to: a reader may only scroll or press a page's own "next page" button;
   (scroll_rows: lists that load more rows as you scroll, such as Western University's PeopleSoft list)
   and, where the owner allowed it for a site, one button that shows the full job list (press_first: Halifax's
   BrassRing site shows 10 featured jobs until its "Job Opportunities" button is pressed; owner's decision 2026-12-21);
   and, also only where the owner allowed it, a job in the list, to open it, then the page's "Next Job" button
   (open_each: most of TransLink's jobs open in no other way; owner's decision 2026-12-22), or one title after the other
   (press_title: New Brunswick; owner's decision 2026-12-23). MAY_PRESS names the sites;
 * the browser is closed after each page.
JF_CHROME (an environment variable) can point at another Chrome or Chromium program; otherwise Playwright's "chrome"
channel is used. No HTTP happens here except through the browser."""
import os
import threading
from contextlib import contextmanager
from urllib.parse import urlsplit

from . import own_scraper, site_check
from .fetch import FetchError, refuse_hidden_orders
from .public_web import web_address

_ONE_AT_A_TIME = threading.Lock()     # sources run in parallel lanes; one browser at a time is plenty

SKIP_TYPES = {"image", "font", "media"}
# The only sites where press_title may open a job by pressing its title. The owner says yes for each site by name: ask before adding one.
# (Victoriaville and Blainville have a yes of 2026-12-23 too, but their jobs turned out to open at their own address: nothing to press.)
# An entry with a path covers only that part of the site: other employers share York's address.
# University of Manitoba, York University and the City of Coquitlam: page numbers and job titles, the owner's yes of 2026-12-30.
MAY_PRESS = {"www.ere.gnb.ca", "viprecprod.ad.umanitoba.ca", "jobs-ca.technomedia.com/yorkuniversity/", "careers.coquitlam.ca"}
TIMEOUT_MS = 60_000


def may_press(url) -> bool:
    """Did the owner allow pressing on this site (MAY_PRESS)?"""
    s = urlsplit(url)
    return s.scheme == "https" and any(s.hostname == host and (s.path or "/").startswith(f"/{path}")
                                       for host, _, path in (m.partition("/") for m in MAY_PRESS))


def _checked(url, pages: list) -> list:
    """The pages, unless one hides orders for an AI (pipeline/injection.py): then FetchError."""
    for html in pages:
        refuse_hidden_orders(url, html)
    return pages


def available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False
    return True


def _launch(p):
    if own_scraper.on():
        return own_scraper.launch(p)
    path = os.environ.get("JF_CHROME")
    if path:
        return p.chromium.launch(executable_path=path)
    try:
        return p.chromium.launch(channel="chrome")
    except Exception:              # no Google Chrome: Playwright's own Chromium, if it was installed
        return p.chromium.launch()


SCROLL_JS = """() => {
  for (const e of document.querySelectorAll('*')) {
    if (e.scrollHeight > e.clientHeight + 10) e.scrollTop = e.scrollHeight;
  }
  window.scrollTo(0, document.body.scrollHeight);
}"""


def _scroll_until_stable(page, rows: str, max_rounds: int = 80, settle_ms: int = 1200):
    """Scroll the page (and every scrollable box in it) to the bottom until the number of `rows` stops growing."""
    last, same = -1, 0
    for _ in range(max_rounds):
        n = page.locator(rows).count()
        if n == last:
            same += 1
            if same >= 3:
                return
        else:
            last, same = n, 0
        page.mouse.wheel(0, 20000)
        page.evaluate(SCROLL_JS)
        page.wait_for_timeout(settle_ms)


class Visit:
    """One browser visit: every page opened in it shares the guest cookies the site gives any visitor (McMaster's job
    pages open only after its list was seen). Nothing is kept after the visit."""

    def __init__(self, context, error_type):
        self._ctx, self._error = context, error_type

    def watch(self, note):
        """note("GET https://...") for every page and data address the pages of this visit ask for by themselves: how a list that
        is filled in by script gets its jobs (scripts/find_sites.py, to build a reader)."""
        self._ctx.on("request", lambda r: note(f"{r.method} {r.url}") if r.resource_type in ("document", "xhr", "fetch") else None)

    def _open(self, url, frame):
        if url != "about:blank":
            web_address(url)
        page = self._ctx.new_page()
        page.route("**/*", lambda route: route.abort() if route.request.resource_type in SKIP_TYPES
                   else route.continue_())
        resp = page.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
        if resp is not None and resp.status >= 400:
            page.close()
            raise FetchError(f"{url}: HTTP {resp.status}", status=resp.status)
        if url != "about:blank":
            web_address(page.url)                      # where a redirect ended
            site_check.arrived(url, page.url)
        if not frame:
            return page, (lambda: page)
        page.wait_for_load_state("networkidle", timeout=TIMEOUT_MS)
        find = (lambda: page.frame(name=frame)) if isinstance(frame, str) else (lambda: page.frame(url=frame))
        for _ in range(10):                            # a frame added by a script can come a moment later
            if find() is not None:
                return page, find
            page.wait_for_timeout(500)
        page.close()
        name = frame if isinstance(frame, str) else frame.pattern
        raise FetchError(f"{url}: the page has no '{name}' frame: the site layout may have changed")

    def pages(self, url, *, wait_for, next_button=None, max_pages=40, scroll_rows=None, frame=None,
              press_first=None) -> list:
        """The HTML once `wait_for` (a CSS selector) has appeared, then again after each press of `next_button`, until
        that button is gone or disabled or max_pages is reached. `scroll_rows` (a CSS selector for one row): scroll
        first until no more rows load. `frame`: read and press inside the page's frame of that name (or, given a compiled
        pattern, the frame whose address matches it). `press_first`:
        a button pressed once, before reading, that shows the full list (only where the owner allowed it)."""
        out = []
        try:
            page, target = self._open(url, frame)
            try:
                if press_first:
                    target().wait_for_selector(press_first, timeout=TIMEOUT_MS)
                    page.wait_for_load_state("networkidle", timeout=TIMEOUT_MS)
                    target().click(press_first)
                    page.wait_for_load_state("networkidle", timeout=TIMEOUT_MS)
                    page.wait_for_timeout(1500)
                for _ in range(max_pages):
                    t = target()
                    try:
                        t.wait_for_selector(wait_for, timeout=TIMEOUT_MS)
                    except self._error:
                        out.append(t.content())        # an empty list looks like this too: the reader decides
                        break
                    page.wait_for_load_state("networkidle", timeout=TIMEOUT_MS)
                    if scroll_rows:
                        _scroll_until_stable(page, scroll_rows)
                    html = target().content()
                    if out and html == out[-1]:        # the next page may just be slow
                        page.wait_for_timeout(3000)
                        html = target().content()
                        if html == out[-1]:
                            break
                    out.append(html)
                    if not next_button:
                        break
                    btn = target().query_selector(next_button)
                    if btn is None or not btn.is_enabled() or btn.get_attribute("aria-disabled") == "true":
                        break
                    if btn.is_visible():
                        btn.click()
                    else:                              # an image-only link has no size while images are not loaded
                        btn.evaluate("b => b.click()")
                    page.wait_for_timeout(1500)
            finally:
                page.close()
        except self._error as e:
            raise FetchError(f"{url}: the browser could not read the page ({str(e).splitlines()[0][:200]})") from e
        return _checked(url, out)

    def open_each(self, url, *, row, rows, shown, next_button, max_pages, step_ms=1000):
        """Opens the list at `url`, presses the item `row` (a CSS selector), then the page's own `next_button`, and gives
        the HTML of each item, one at a time, so the caller can stop early. `rows`: all items of the list, loaded first by
        scrolling. `shown`: the element that names the item on screen; when it stops changing, the items are finished.
        Only for sites where the owner allowed opening jobs this way."""
        try:
            page, _ = self._open(url, None)
            try:
                page.wait_for_selector(rows, timeout=TIMEOUT_MS)
                _scroll_until_stable(page, rows)
                page.click(row, timeout=TIMEOUT_MS)
                last = None
                for _ in range(max_pages):
                    for _ in range(40):                # the next item replaces this one inside the same page
                        page.wait_for_timeout(500)
                        e = page.query_selector(shown)
                        now = (e.text_content() or "").strip() if e else ""
                        if now and now != last:
                            break
                    else:
                        return
                    page.wait_for_load_state("networkidle", timeout=TIMEOUT_MS)
                    last = now
                    content = page.content()
                    refuse_hidden_orders(url, content)
                    yield content
                    btn = page.query_selector(next_button)
                    if btn is None or not btn.is_enabled() or btn.get_attribute("aria-disabled") == "true":
                        return
                    page.wait_for_timeout(step_ms)
                    btn.click(timeout=TIMEOUT_MS)
            finally:
                page.close()
        except self._error as e:
            raise FetchError(f"{url}: the browser could not open the jobs ({str(e).splitlines()[0][:200]})") from e

    def parts(self, url, *, wait_for=None, settle_ms=2500) -> tuple:
        """(address, [HTML of the page, HTML of each frame in it]) of one page opened at its own address: a posting whose text stands
        in frames. Nothing is pressed."""
        try:
            page, _ = self._open(url, None)
            try:
                if wait_for:
                    try:
                        page.wait_for_selector(wait_for, timeout=TIMEOUT_MS)
                    except self._error:
                        pass                           # the reader decides what an unexpected page means
                page.wait_for_timeout(settle_ms)
                page.wait_for_load_state("networkidle", timeout=TIMEOUT_MS)
                return page.url, _checked(url, [f.content() for f in page.frames])
            finally:
                page.close()
        except self._error as e:
            raise FetchError(f"{url}: the browser could not read the page ({str(e).splitlines()[0][:200]})") from e

    def answers(self, url, part, *, settle_ms=1500) -> list:
        """[(address, text), ...] of the data the page at `url` asks its own site for while it opens, for the addresses that contain `part`:
        a list or posting that the page's script fills in (Unity Health Toronto). Nothing more is asked for than the page itself does."""
        got = []
        try:
            page, _ = self._open("about:blank", None)
            try:
                page.on("response", lambda r: got.append(r) if part in r.url and r.status < 400 else None)
                resp = page.goto(web_address(url), wait_until="domcontentloaded", timeout=TIMEOUT_MS)
                web_address(page.url)
                site_check.arrived(url, page.url)
                if resp is not None and resp.status >= 400:
                    raise FetchError(f"{url}: HTTP {resp.status}", status=resp.status)
                for _ in range(TIMEOUT_MS // 500):
                    if got:
                        break
                    page.wait_for_timeout(500)
                page.wait_for_timeout(settle_ms)
                return [(r.url, r.text()) for r in got]
            finally:
                page.close()
        except self._error as e:
            raise FetchError(f"{url}: the browser could not read the page ({str(e).splitlines()[0][:200]})") from e

    def press_title(self, url, title, *, rows, scroll=False, settle_ms=2500) -> tuple:
        """Opens the list at `url`, presses one job's `title` (a CSS selector) and gives (address, [HTML of the page, HTML of each frame
        in it]) of what then shows, in the same window or a new one. `rows`: the items of the list, waited for first; `scroll`: load
        them all by scrolling. The list is opened anew for each job, so nothing else on the job's page is ever pressed.
        Only for the sites in MAY_PRESS, where the owner allowed it."""
        if not may_press(url):
            raise FetchError(f"{url}: the owner has not allowed opening jobs by pressing them on this site")
        opened, before = [], len(self._ctx.pages)
        try:
            page, _ = self._open(url, None)
            try:
                page.wait_for_selector(rows, timeout=TIMEOUT_MS)
                if scroll:
                    page.wait_for_load_state("networkidle", timeout=TIMEOUT_MS)
                    _scroll_until_stable(page, rows)
                page.click(title, timeout=TIMEOUT_MS)
                page.wait_for_timeout(settle_ms)
                opened = self._ctx.pages[before + 1:]              # a job that comes up in a window of its own
                shown = opened[-1] if opened else page
                shown.wait_for_load_state("networkidle", timeout=TIMEOUT_MS)
                return shown.url, _checked(url, [f.content() for f in shown.frames])
            finally:
                for p in (*opened, page):
                    p.close()
        except self._error as e:
            raise FetchError(f"{url}: the browser could not open the job ({str(e).splitlines()[0][:200]})") from e

    def html(self, url, *, wait_for=None, frame=None) -> str:
        """One page's HTML (inside `frame` if given), once `wait_for` has appeared when given."""
        try:
            page, target = self._open(url, frame)
            try:
                if wait_for:
                    try:
                        target().wait_for_selector(wait_for, timeout=TIMEOUT_MS)
                    except self._error:
                        pass                           # the reader decides what an unexpected page means
                page.wait_for_load_state("networkidle", timeout=TIMEOUT_MS)
                return _checked(url, [target().content()])[0]
            finally:
                page.close()
        except self._error as e:
            raise FetchError(f"{url}: the browser could not read the page ({str(e).splitlines()[0][:200]})") from e


@contextmanager
def visit():
    """with browser.visit() as v: v.pages(...), v.html(...). Raises FetchError when the browser cannot start."""
    if not available():
        raise FetchError("the browser reader is not installed (pip install playwright)")
    if own_scraper.on():
        sync_playwright, PlaywrightError = own_scraper.sync_playwright, own_scraper.browser_error()
    else:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    try:
        with _ONE_AT_A_TIME, sync_playwright() as p:
            browser = _launch(p)
            try:
                yield Visit(own_scraper.new_context(browser) if own_scraper.on() else browser.new_context(), PlaywrightError)
            finally:
                browser.close()
    except PlaywrightError as e:
        raise FetchError(f"the browser stopped ({str(e).splitlines()[0][:200]})") from e


def pages(url: str, *, wait_for: str, next_button: str = None, max_pages: int = 40, scroll_rows: str = None,
          frame=None) -> list:
    """Visit.pages in a visit of its own (Dayforce, Western). Raises FetchError when the browser cannot start or the
    page does not load."""
    with visit() as v:
        return v.pages(url, wait_for=wait_for, next_button=next_button, max_pages=max_pages, scroll_rows=scroll_rows,
                       frame=frame)
