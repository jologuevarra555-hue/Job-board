"""Scrapling (https://github.com/D4Vinci/Scrapling): the free backup to Firecrawl for job pages that exist only inside a
JavaScript application (the City of Grande Prairie's applicant portal).

It opens the page in a browser on the machine running the collection (GitHub's runner; the Collect jobs workflow installs
Scrapling and its browser) and turns the finished page into Markdown, the same shape Firecrawl returns, so one parser reads
both. Used when Firecrawl has no key, is out of credits, or cannot be reached. If Scrapling is not installed, available()
is False and nothing here runs.

SCRAPLING_EXECUTABLE_PATH (read by Scrapling itself) can point it at a browser that is already installed."""
import hashlib
import re

from .fetch import FetchError, Fetched, utcnow

TIMEOUT_MS = 60_000
WAIT_MS = 3_000          # after the page's network goes quiet, give the application a moment to fill in the posting


def available() -> bool:
    try:
        import markdownify  # noqa: F401
        from scrapling.fetchers import StealthyFetcher  # noqa: F401
    except ImportError:
        return False
    return True


def to_markdown(html: str) -> str:
    from markdownify import markdownify
    html = re.sub(r"<(script|style|noscript)\b[^>]*>.*?</\1>", "", html, flags=re.S | re.I)
    return re.sub(r"\n{3,}", "\n\n", markdownify(html, heading_style="ATX"))


def scrape(url: str, *, fetcher=None) -> Fetched:
    """The page at url, rendered in a browser, as Markdown (body, UTF-8). FetchError when the browser or the page fails."""
    try:
        if fetcher is None:
            from scrapling.fetchers import StealthyFetcher as fetcher
        page = fetcher.fetch(url, headless=True, network_idle=True, wait=WAIT_MS, timeout=TIMEOUT_MS,
                             wait_selector="h2", wait_selector_state="attached")
    except ImportError:
        raise FetchError("Scrapling is not installed")
    except Exception as e:                       # the browser failed to start, timed out, or the page did not load
        raise FetchError(f"{url}: Scrapling could not load the page ({type(e).__name__}: {e})")
    status = int(getattr(page, "status", 0) or 0)
    if status >= 400:
        raise FetchError(f"{url}: HTTP {status}", status=status)
    html = page.html_content if hasattr(page, "html_content") else page.body
    if isinstance(html, bytes):
        html = html.decode("utf-8", errors="replace")
    body = to_markdown(str(html)).encode("utf-8")
    if not body.strip():
        raise FetchError(f"{url}: Scrapling returned an empty page")
    return Fetched(url, getattr(page, "url", url) or url, status or 200, "text/markdown", body,
                   hashlib.sha256(body).hexdigest(), utcnow())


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
