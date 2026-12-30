"""MacEwan University. Its careers page (macewan.ca/about-macewan/careers/opportunities/) fills its list from one public data file on the
university's own site, checked against the real file and page on 2026-12-30: {"results": [{"posting": {"content": {"competition", "title",
"subtitle", "postingType"}, "details": {"category", "closing", "salary", "descriptionHtml", "howToApplyHtml"}, "metadata": {"active",
"datePosted", "expiryDate"}}}]}, the times in milliseconds.
The file still holds postings that have ended; the page leaves those out, and so does this reader. Kind "1" is for the university's own staff
("Internal Only") and is left out too. One request a run; no job page is opened. No HTTP happens in the parse functions."""
import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote, urljoin
from zoneinfo import ZoneInfo

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

INTERNAL = "1"
HERE = ZoneInfo("America/Edmonton")


def _clean(v):
    return " ".join(str(v).split()) or None if v is not None else None


def parse_postings(body: bytes, page_url: str, now=None) -> list:
    now = now or datetime.now(timezone.utc)
    try:
        jobs = [x["posting"] for x in json.loads(body.decode("utf-8-sig"))["results"]]
    except (ValueError, KeyError, TypeError) as e:
        raise ParseError(f"the postings file does not look as expected ({type(e).__name__}): the site may have changed") from e
    rows = []
    for p in jobs:
        try:
            content, details, meta = p["content"], p["details"], p["metadata"]
            number, title = _clean(content["competition"]), _clean(content["title"])
            ends, posted = meta["expiryDate"], meta["datePosted"]
            if not meta["active"] or str(content["postingType"]) == INTERNAL or (ends and ends <= now.timestamp() * 1000):
                continue
            closing = (_clean(details["closing"]) or "").rstrip(".") or None
            parts = [html_to_text(details[k] or "").strip() for k in ("descriptionHtml", "howToApplyHtml")]
        except (KeyError, TypeError) as e:
            raise ParseError(f"a posting in the file lacks {e}: the site may have changed") from e
        if not number or not title:
            continue
        found = extract_fields(f"Closing date: {closing}")[0] if closing and re.match(r"[A-Z][a-z]+ \d{1,2}, \d{4}$", closing) else {}
        rows.append({"url": urljoin(page_url, f"postings/?competition={quote(number)}"), "job_id": number, "title": title,
                     "department": _clean(content.get("subtitle")), "employment_status": _clean(details.get("category")),
                     "salary_text": _clean(details.get("salary")), "closing_date": found.get("closing_date"), "closing_text": closing,
                     "posted_date": datetime.fromtimestamp(posted / 1000, HERE).date().isoformat() if posted else None,
                     "text": "\n\n".join(x for x in parts if x) or None})
    return rows


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        got = get(source["data_url"])
        rows = parse_postings(got.body, source["url"])
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The postings file shows no open jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, rows, listing_sha=got.sha256, limit=limit)
