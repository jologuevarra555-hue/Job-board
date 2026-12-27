"""Firecrawl (https://firecrawl.dev): loads a page in Firecrawl's own browser and returns it as Markdown.

Used only as the last resort, after Scrapling (scrapling_fetch.py), for job pages that exist only inside a JavaScript
application, which a plain download cannot read (the City of Grande Prairie's applicant portal). Needs the
FIRECRAWL_API_KEY environment variable (a repository secret in the Collect jobs workflow); without it nothing here is
called.

Each page costs one Firecrawl credit, so callers only ask for pages they do not already have (see html_pages.py)."""
import hashlib
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from . import site_check
from .fetch import FetchError, Fetched, utcnow
from .public_web import web_address

API = "https://api.firecrawl.dev/v2/scrape"
WAIT_MS = 4000          # the portal shows "Loading..." first; give it time to fill in the posting


# A monthly ceiling so the free plan is never overspent: data/firecrawl_usage.json counts the pages asked for this
# month (saved with the job data). FIRECRAWL_MONTHLY_CAP overrides the ceiling.
MONTHLY_CAP = 400
USAGE = Path(__file__).resolve().parent.parent / "data" / "firecrawl_usage.json"
_lock = threading.Lock()


def _take_credit(path=None) -> None:
    """Counts one page against this month's ceiling; FetchError (nothing asked) when the ceiling is reached."""
    path = Path(path or USAGE)
    cap = int(os.environ.get("FIRECRAWL_MONTHLY_CAP", MONTHLY_CAP))
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    with _lock:
        try:
            used = json.loads(path.read_text())
        except (OSError, ValueError):
            used = {}
        n = int(used.get(month, 0)) if isinstance(used, dict) else 0
        if n >= cap:
            raise FetchError(f"Firecrawl's monthly ceiling of {cap} pages is used up; waiting for next month")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({month: n + 1}, indent=1) + "\n")


def api_key() -> str:
    return (os.environ.get("FIRECRAWL_API_KEY") or "").strip()


def scrape(url: str, *, timeout=90, wait_ms=WAIT_MS, opener=urlopen, raw=False, usage=None) -> Fetched:
    """The page at url as Markdown (body, UTF-8), or with raw=True exactly as the site sent it (for data addresses).
    FetchError when Firecrawl or the page fails, or the monthly ceiling is reached."""
    web_address(url)
    key = api_key()
    if not key:
        raise FetchError("FIRECRAWL_API_KEY is not set")
    _take_credit(usage)
    fmt = "rawHtml" if raw else "markdown"
    payload = json.dumps({"url": url, "formats": [fmt], "waitFor": wait_ms, "onlyMainContent": False}).encode()
    req = Request(API, data=payload, method="POST",
                  headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    try:
        with opener(req, timeout=timeout) as r:
            doc = json.loads(r.read(20_000_000).decode("utf-8"))
    except HTTPError as e:
        raise FetchError(f"{url}: Firecrawl answered HTTP {e.code}", status=e.code)
    except (URLError, TimeoutError, OSError, ValueError) as e:
        raise FetchError(f"{url}: Firecrawl could not be reached ({e})")
    data = doc.get("data") or {}
    status = (data.get("metadata") or {}).get("statusCode") or 0
    if not doc.get("success") or not data.get(fmt):
        raise FetchError(f"{url}: Firecrawl returned no page ({doc.get('error') or 'empty result'})")
    if status and status >= 400:
        raise FetchError(f"{url}: HTTP {status}", status=status)
    final = (data.get("metadata") or {}).get("url") or url
    web_address(final)
    site_check.arrived(url, final)
    body = data[fmt].encode("utf-8")
    return Fetched(url, final, status or 200,
                   "text/html" if raw else "text/markdown", body,
                   hashlib.sha256(body).hexdigest(), utcnow())
