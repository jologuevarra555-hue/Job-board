"""Scrapling (https://github.com/D4Vinci/Scrapling): the free backup reader.

1. For every job site (backup_fetch, called by fetch.fetch): when a page or data address cannot be downloaded the ordinary
   way (refused, "too many requests", a server error or a dropped connection, after the usual retries), Scrapling tries
   the same address again, first as a browser-like download, then for web pages in a real (headless) browser. robots.txt
   is still checked before either. Any new job site gets this without extra code, because every reader downloads
   through fetch.fetch. Switched on only when collection runs as a program (python -m pipeline.cli fetch / fetch-enabled),
   so tests never reach the internet; SCRAPLING_BACKUP=0 switches it off.
2. For job pages that exist only inside a JavaScript application (scrape: the City of Grande Prairie's applicant portal,
   Government of Canada postings on department sites): the page, rendered in a browser, as Markdown. Scrapling is the
   FIRST choice there and Firecrawl only the last resort, so Firecrawl's free monthly pages are rarely used (owner's
   request, 2026-12-21: run as much as needed without paying).

It opens the page in a browser on the machine running the collection (GitHub's runner; the Collect jobs workflow installs
Scrapling and its browser) and turns the finished page into Markdown, the same shape Firecrawl returns, so one parser reads
both. If Scrapling is not installed, available()
is False and nothing here runs.

On GitHub's runner, when the backup is first needed and Scrapling is not installed yet, it installs Scrapling and its browser
itself (the same commands as the workflow's "Install the Scrapling backup" step), once per run, so runs where every site
answers stay short. Elsewhere (your own PC) install it by hand: pip install "scrapling[fetchers]==0.5.4" markdownify, then
python -m patchright install chromium.

SCRAPLING_EXECUTABLE_PATH (read by Scrapling itself) can point it at a browser that is already installed."""
import hashlib
import importlib
import os
import re
import subprocess
import sys
import threading
import time
from collections import Counter
from urllib.parse import urlsplit

from . import own_scraper, site_check
from .fetch import FetchError, Fetched, refuse_hidden_orders, utcnow
from .public_web import NOT_PUBLIC, web_address

TIMEOUT_MS = 60_000
WAIT_MS = 3_000          # after the page's network goes quiet, give the application a moment to fill in the posting
PACKAGES = ["scrapling[fetchers]==0.5.4", "markdownify>=1.2.4"]   # keep in step with collect-jobs.yml

# Backup limits, so a site that is down for everyone cannot eat the run: seconds of backup reading per run (all sites
# together), and failed backup reads per site before the rest of that site waits for the next run.
RUN_BUDGET = 15 * 60
ANYWAY_BUDGET = 20 * 60  # the same for the employers with "read_anyway" (anyway.py), so that they and Workday do not use up each other's time
CHECK_BUDGET = 30 * 60   # and for sites that answer with a robot check (fetch.py): each page takes the browser some 10 to 30 seconds
BROWSERS = 3             # browsers open at the same time, over all sites; the rest wait their turn (the time they wait is not counted)
WORKDAY_BUDGET = 75 * 60 # and for EACH Workday server (wd1, wd3, ...), which needs it for most of its employers. The servers are
                         # read side by side, and one purse for all of them was empty after 24 minutes (2026-12-29). The run's own
                         # time limit (90 minutes) still ends it.
WORKDAY_HOSTS = (".myworkdayjobs.com", ".myworkdaysite.com")
GIVE_UP_PER_HOST = 3
DOWNLOAD_TIMEOUT = 30    # seconds, browser-like download
BACKUP_STATUS = {401, 403, 406, 408, 425, 429}     # plus every 5xx and every failed connection (status None)

_lock = threading.Lock()
_install_lock = threading.Lock()          # whoever needs it meanwhile waits until the browser is there too
_browser_lock = threading.BoundedSemaphore(BROWSERS)
_queue = threading.local()                # .waited: seconds this thread waited for a browser during the current page
behind_check: set = set()                 # employers (ids) whose robot check was sent to the backup in this run (cli.py lets them take turns)
_state = {"on": False, "spent": 0.0, "spent_anyway": 0.0, "install_tried": False, "browser_broken": None}
_failed_hosts: Counter = Counter()


def available() -> bool:
    if own_scraper.on():
        return True
    try:
        import markdownify  # noqa: F401
        from scrapling.fetchers import Fetcher, StealthyFetcher  # noqa: F401
    except ImportError:
        return False
    return True


def turn_on_backup() -> None:
    """Called when collection runs as a program. SCRAPLING_BACKUP=0 keeps it off."""
    _state["on"] = os.environ.get("SCRAPLING_BACKUP", "1").strip() != "0"


def backup_on() -> bool:
    return _state["on"]


def reset_backup(on=False) -> None:
    """For tests: forget this run's spending and failures."""
    with _lock:
        _state.clear()                                  # with it the time each Workday server used
        _state.update(on=on, spent=0.0, spent_anyway=0.0, install_tried=False, browser_broken=None)
        _failed_hosts.clear()
        behind_check.clear()


def worth_backing_up(e: FetchError) -> bool:
    """Refused, rate-limited, a server error or no connection. Not "page gone" (404/410): that is a real answer."""
    msg = str(e)
    # a broken certificate, a private or dangerous address, or hidden orders for an AI: not safe
    if any(s in msg for s in (NOT_PUBLIC, site_check.UNSAFE, "larger than", "expected ", "CERTIFICATE_VERIFY_FAILED", "[page withheld")):
        return False
    return e.status is None or e.status in BACKUP_STATUS or e.status >= 500


# What a page says while the site checks that a person is reading ("One moment, please... your request is being verified").
ROBOT_CHECK = re.compile(rb"One moment, please|request is being verified|Just a moment\.\.\.|Checking (?:your|if the site) (?:browser|connection)|"
                         rb"Un instant(?:\.\.\.|\xe2\x80\xa6)|cf-chl-|/\.well-known/sgcaptcha|_Incapsula_Resource|Request unsuccessful|"
                         rb"Pardon Our Interruption|Access to this page has been denied|Please enable JS and disable any ad blocker|"
                         rb"V\xc3\xa9rification de s\xc3\xa9curit\xc3\xa9|awsWafCookieDomainList|Client Challenge", re.I)
LETTERS_OF_A_CHECK = 1_200      # a robot check says little; a real page that only mentions one says more


CHECK_HOSTS = ("perfdrive.com",)      # companies that some sites send every visitor to first (Radware: Prince Edward Island, BAnQ)


def robot_check(body: bytes, address: str = "") -> bool:
    """address: where the answer came from in the end."""
    if ((urlsplit(address).hostname or "") + "/").endswith(tuple(f"{h}/" for h in CHECK_HOSTS)):
        return True
    if not ROBOT_CHECK.search(body):
        return False
    words = re.sub(rb"<(script|style|noscript)\b.*?</\1>|<[^>]+>|\s+", b" ", body, flags=re.S | re.I)
    return len(re.sub(rb" +", b" ", words)) < LETTERS_OF_A_CHECK


def shows_check(url: str, body: bytes, final: str = "") -> bool:
    """A robot check in place of the page at url. Not asked of robots.txt, which stops nobody who has none (owner's rule, 2026-12-24)."""
    return urlsplit(url).path != "/robots.txt" and robot_check(body, final)


def ensure_installed(*, run=subprocess.run) -> bool:
    """True when Scrapling can be used. On GitHub's runner, installs it the first time (once per run)."""
    with _install_lock:
        return available() or _install(run)


def _install(run) -> bool:
    if _state["install_tried"] or os.environ.get("GITHUB_ACTIONS") != "true":
        return False
    _state["install_tried"] = True
    print("Scrapling backup: installing Scrapling and its browser (first site that needed it this run)", flush=True)
    try:
        run([sys.executable, "-m", "pip", "install", "-q", *PACKAGES], check=True, timeout=600)
        run([sys.executable, "-m", "patchright", "install", "--with-deps", "chromium"], check=True, timeout=900)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"Scrapling backup: could not install it ({e}); sites that refuse the ordinary download stay unread",
              flush=True)
    importlib.invalidate_caches()
    return available()


def _download(url, fetcher, payload=None):
    if payload is None:
        page = fetcher.get(url, impersonate="chrome", timeout=DOWNLOAD_TIMEOUT, retries=1, follow_redirects="safe")
    else:                                   # a data request that sends a question (Workday's job search)
        page = fetcher.post(url, json=payload, impersonate="chrome", timeout=DOWNLOAD_TIMEOUT, retries=1,
                            follow_redirects="safe", headers={"Accept": "application/json"})
    body = page.body if isinstance(page.body, bytes) else str(page.body).encode("utf-8")
    ctype = ""
    headers = getattr(page, "headers", None) or {}
    for k, v in dict(headers).items():
        if str(k).lower() == "content-type":
            ctype = str(v).split(";")[0].strip().lower()
    return int(getattr(page, "status", 0) or 0), ctype or "application/octet-stream", body, getattr(page, "url", url) or url


def _wait_out_check(page) -> None:
    """Many robot checks only want to see a real browser: they load the page by themselves after a few seconds."""
    for _ in range(10):
        try:
            if not robot_check(page.content().encode("utf-8"), page.url):
                return
        except Exception:                        # the page is just changing
            pass
        page.wait_for_timeout(2_000)


def _render(url, fetcher, patient=False):
    more = {"page_action": _wait_out_check, "wait": 1_000} if patient else {}
    asked = time.monotonic()
    with _browser_lock:
        _queue.waited = time.monotonic() - asked
        page = fetcher.fetch(url, headless=True, network_idle=True, timeout=TIMEOUT_MS, solve_cloudflare=True,
                             additional_args={"ignore_https_errors": False}, **more)
    html = page.html_content if hasattr(page, "html_content") else page.body
    body = html if isinstance(html, bytes) else str(html).encode("utf-8")
    return int(getattr(page, "status", 0) or 0), "text/html", body, getattr(page, "url", url) or url


def backup_fetch(url, *, expect=None, max_bytes=15_000_000, payload=None, downloader=None, browser=None,
                 clock=time.monotonic, install=ensure_installed, anyway=False,
                 check=False) -> Fetched:
    """The address read through Scrapling, in the same shape fetch.fetch returns. FetchError when the backup is off,
    out of time for this run, has given up on this site, or cannot read it either.
    payload: JSON to send (a POST data request); those are only downloaded, never opened in the browser.
    anyway: for an employer with "read_anyway" (anyway.py). check: the site answered with a robot check. Both have their own time.
    A robot check is waited out in the browser, and a page that still shows one counts as refused."""
    web_address(url)
    if own_scraper.on():
        return own_scraper.fetch(url, expect=expect, max_bytes=max_bytes, payload=payload)
    host = urlsplit(url).netloc.lower()
    purse, budget = ("spent_anyway", ANYWAY_BUDGET) if anyway else \
        ("workday " + ".".join(host.split(".")[-3:]), WORKDAY_BUDGET) if host.endswith(WORKDAY_HOSTS) else \
        ("spent_check", CHECK_BUDGET) if check else ("spent", RUN_BUDGET)
    with _lock:
        if not _state["on"]:
            raise FetchError("Scrapling backup is off")
        if _state.get(purse, 0.0) >= budget:
            raise FetchError("Scrapling backup has used its time for this run")
        if _failed_hosts[host] >= GIVE_UP_PER_HOST:
            raise FetchError(f"Scrapling backup gave up on {host} for this run")
    use_browser = expect != "pdf" and payload is None
    if downloader is None or (browser is None and use_browser):
        if not install():
            raise FetchError("Scrapling is not installed")
        try:
            from scrapling.fetchers import Fetcher, StealthyFetcher
        except ImportError as e:
            raise FetchError(f"Scrapling is not fully installed ({e})")
        downloader = downloader or Fetcher
        browser = browser or StealthyFetcher
    if check:
        behind_check.add(site_check.source_id())
    start, _queue.waited = clock(), 0.0
    problems, answer = [], None             # answer: the last status the site gave the backup
    try:
        steps = [("download", lambda u, t: _download(u, t, payload), downloader)]
        if use_browser and not _state["browser_broken"]:
            steps.append(("browser", lambda u, t: _render(u, t, patient=urlsplit(u).path != "/robots.txt"), browser))
        for name, step, tool in steps:
            try:
                status, ctype, body, final = step(url, tool)
            except Exception as e:                   # Scrapling or its browser failed: say why, try the next step
                if name == "browser" and ("Executable doesn't exist" in str(e) or "playwright install" in str(e)):
                    _state["browser_broken"] = str(e)[:200]      # no browser on this machine: stop trying it this run
                problems.append(f"{name}: {type(e).__name__}: {str(e)[:200]}")
                continue
            web_address(final)                       # where a redirect ended
            if status >= 400:
                answer = status
                problems.append(f"{name}: HTTP {status}")
                if status in (404, 410):
                    break
                continue
            if shows_check(url, body, final):
                problems.append(f"{name}: a robot check")
                continue
            if len(body) > max_bytes:
                problems.append(f"{name}: larger than {max_bytes} bytes")
                break
            if expect == "pdf" and not body.startswith(b"%PDF-"):
                problems.append(f"{name}: expected a PDF but got {ctype}")
                continue
            if expect == "html" and "html" not in ctype and not body.lstrip()[:200].lower().startswith((b"<!doctype", b"<html")):
                problems.append(f"{name}: expected HTML but got {ctype}")
                continue
            with _lock:
                _failed_hosts[host] = 0
            if expect == "html" and "html" not in ctype:
                ctype = "text/html"
            return Fetched(url, final, status or 200, ctype, body, hashlib.sha256(body).hexdigest(), utcnow())
    finally:
        with _lock:
            _state[purse] = _state.get(purse, 0.0) + max(0.0, clock() - start - _queue.waited)
    with _lock:
        _failed_hosts[host] += 1
    raise FetchError("Scrapling backup could not read it either (" + "; ".join(problems or ["no step ran"]) + ")", status=answer)


def to_markdown(html: str) -> str:
    from markdownify import markdownify
    html = re.sub(r"<(script|style|noscript)\b[^>]*>.*?</\1>", "", html, flags=re.S | re.I)
    return re.sub(r"\n{3,}", "\n\n", markdownify(html, heading_style="ATX"))


def scrape(url: str, *, fetcher=None, wait_selector="h2", raw=False) -> Fetched:
    """The page at url, rendered in a browser, as Markdown (body, UTF-8). FetchError when the browser or the page fails.
    wait_selector: an element the finished page has (the portal's job title is an h2); None waits for the network only.
    raw=True: the finished page's HTML instead of Markdown (for readers that parse the page themselves)."""
    web_address(url)
    try:
        if fetcher is None and own_scraper.on():
            got = own_scraper.render(url, selector=wait_selector)
            if not raw:
                got.body = to_markdown(got.body.decode("utf-8", errors="replace")).encode("utf-8")
                got.content_type, got.sha256 = "text/markdown", hashlib.sha256(got.body).hexdigest()
            return got
        if fetcher is None:
            from scrapling.fetchers import StealthyFetcher as fetcher
        wait = {"wait_selector": wait_selector, "wait_selector_state": "attached"} if wait_selector else {}
        with _browser_lock:
            page = fetcher.fetch(url, headless=True, network_idle=True, wait=WAIT_MS, timeout=TIMEOUT_MS,
                                 additional_args={"ignore_https_errors": False}, **wait)       # a broken certificate: not safe
    except ImportError:
        raise FetchError("Scrapling is not installed")
    except Exception as e:                       # the browser failed to start, timed out, or the page did not load
        raise FetchError(f"{url}: Scrapling could not load the page ({type(e).__name__}: {e})")
    final = getattr(page, "url", url) or url                   # where a redirect ended
    web_address(final)
    site_check.arrived(url, final)
    status = int(getattr(page, "status", 0) or 0)
    if status >= 400:
        raise FetchError(f"{url}: HTTP {status}", status=status)
    html = page.html_content if hasattr(page, "html_content") else page.body
    if isinstance(html, bytes):
        html = html.decode("utf-8", errors="replace")
    refuse_hidden_orders(url, str(html))         # Markdown would no longer show what was hidden
    body = (str(html) if raw else to_markdown(str(html))).encode("utf-8")
    if not body.strip():
        raise FetchError(f"{url}: Scrapling returned an empty page")
    return Fetched(url, getattr(page, "url", url) or url, status or 200, "text/html" if raw else "text/markdown", body,
                   hashlib.sha256(body).hexdigest(), utcnow())


def ready() -> bool:
    """Scrapling can be used now: installed, or (collection running as a program) installable on GitHub's runner."""
    return ensure_installed() if backup_on() else available()


def render_backup(url: str, *, wait_selector=None, raw=False) -> Fetched:
    """scrape(), for any reader whose page needs a browser to show its text: only while the backup is on (collection
    running as a program), installing Scrapling on GitHub's runner if needed. FetchError otherwise."""
    if not backup_on():
        raise FetchError("Scrapling backup is off")
    if _state["spent"] >= RUN_BUDGET:
        raise FetchError("Scrapling backup has used its time for this run")
    if not ensure_installed():
        raise FetchError("Scrapling is not installed")
    start = time.monotonic()
    try:
        return scrape(url, wait_selector=wait_selector, raw=raw)
    finally:
        with _lock:
            _state["spent"] += time.monotonic() - start


def main(argv) -> int:
    """python -m pipeline.scrapling_fetch <portal posting address>...: read each posting with Scrapling alone and print what
    was understood (nothing is saved). The Collect jobs workflow runs this when started with "Test the Scrapling backup"."""
    from .sources import grandeprairie_listing as gp
    bad = 0
    for url in argv:
        try:
            job = gp.parse_job_page(scrape(url).body.decode("utf-8"), url)
            print(f"ok   {job['source_job_id']} {job['title']!r}: {len(job['text'])} characters of posting text")
        except (FetchError, gp.ParseError) as e:
            bad += 1
            print(f"FAIL {url}: {e}")
    return 1 if bad or not argv else 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
