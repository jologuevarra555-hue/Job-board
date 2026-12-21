"""A real browser for the few job lists that are only built inside a browser (Dayforce careers sites; the owner chose this
on 2026-12-21). It drives the Google Chrome that GitHub's ubuntu runners already have, through the Playwright library
(requirements.txt), so no browser is downloaded and the Collect jobs workflow needs no extra step.

Rules, the same as for every other reader:
 * robots.txt is checked by the caller before any page is opened here;
 * only the page asked for is opened; images, fonts and media are not downloaded;
 * nothing is typed, submitted or signed in to: a reader may only scroll or press a page's own "next page" button;
   (scroll_rows: lists that load more rows as you scroll, such as Western University's PeopleSoft list)
 * the browser is closed after each page.
JF_CHROME (an environment variable) can point at another Chrome or Chromium program; otherwise Playwright's "chrome"
channel is used. No HTTP happens here except through the browser."""
import os
import threading

from .fetch import FetchError

_ONE_AT_A_TIME = threading.Lock()     # sources run in parallel lanes; one browser at a time is plenty

SKIP_TYPES = {"image", "font", "media"}
TIMEOUT_MS = 60_000


def available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False
    return True


def _launch(p):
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


def pages(url: str, *, wait_for: str, next_button: str = None, max_pages: int = 40, scroll_rows: str = None) -> list:
    """The page's HTML once `wait_for` (a CSS selector) has appeared, then again after each press of `next_button` (a CSS
    selector), until that button is gone or disabled or max_pages is reached. With `scroll_rows` (a CSS selector for one
    row), the page is first scrolled until no more rows load. Raises FetchError when the browser cannot start or the
    page does not load."""
    if not available():
        raise FetchError(f"{url}: the browser reader is not installed (pip install playwright)")
    from playwright.sync_api import Error as PlaywrightError, sync_playwright
    out = []
    try:
        with _ONE_AT_A_TIME, sync_playwright() as p:
            browser = _launch(p)
            try:
                page = browser.new_page()
                page.route("**/*", lambda route: route.abort() if route.request.resource_type in SKIP_TYPES
                           else route.continue_())
                resp = page.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
                if resp is not None and resp.status >= 400:
                    raise FetchError(f"{url}: HTTP {resp.status}", status=resp.status)
                for _ in range(max_pages):
                    try:
                        page.wait_for_selector(wait_for, timeout=TIMEOUT_MS)
                    except PlaywrightError:
                        out.append(page.content())     # an empty list looks like this too: the reader decides
                        break
                    page.wait_for_load_state("networkidle", timeout=TIMEOUT_MS)
                    if scroll_rows:
                        _scroll_until_stable(page, scroll_rows)
                    html = page.content()
                    if out and html == out[-1]:
                        break
                    out.append(html)
                    if not next_button:
                        break
                    btn = page.query_selector(next_button)
                    if btn is None or not btn.is_enabled() or btn.get_attribute("aria-disabled") == "true":
                        break
                    btn.click()
                    page.wait_for_timeout(1500)
            finally:
                browser.close()
    except PlaywrightError as e:
        raise FetchError(f"{url}: the browser could not read the page ({str(e).splitlines()[0][:200]})") from e
    return out
