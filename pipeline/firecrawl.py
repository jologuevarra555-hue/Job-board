"""Firecrawl (https://firecrawl.dev): loads a page in Firecrawl's own browser and returns it as Markdown.

Used for job pages that exist only inside a JavaScript application, which a plain download cannot read (the City of Grande
Prairie's applicant portal). Needs the FIRECRAWL_API_KEY environment variable (a repository secret in the Collect jobs
workflow); without it nothing here is called and those jobs keep the listing's details only.

Each page costs one Firecrawl credit, so callers only ask for pages they do not already have (see html_pages.py)."""
import hashlib
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .fetch import FetchError, Fetched, utcnow

API = "https://api.firecrawl.dev/v2/scrape"
WAIT_MS = 4000          # the portal shows "Loading..." first; give it time to fill in the posting


def api_key() -> str:
    return (os.environ.get("FIRECRAWL_API_KEY") or "").strip()


def scrape(url: str, *, timeout=90, wait_ms=WAIT_MS, opener=urlopen) -> Fetched:
    """The page at url as Markdown (body, UTF-8). FetchError when Firecrawl or the page fails."""
    key = api_key()
    if not key:
        raise FetchError("FIRECRAWL_API_KEY is not set")
    payload = json.dumps({"url": url, "formats": ["markdown"], "waitFor": wait_ms, "onlyMainContent": False}).encode()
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
    if not doc.get("success") or not data.get("markdown"):
        raise FetchError(f"{url}: Firecrawl returned no page ({doc.get('error') or 'empty result'})")
    if status and status >= 400:
        raise FetchError(f"{url}: HTTP {status}", status=status)
    body = data["markdown"].encode("utf-8")
    return Fetched(url, (data.get("metadata") or {}).get("url") or url, status or 200, "text/markdown", body,
                   hashlib.sha256(body).hexdigest(), utcnow())
