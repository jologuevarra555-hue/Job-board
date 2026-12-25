"""Rippling job boards (ats.rippling.com/<board>/jobs): nesto, Booster Juice, D-Wave and others. Written from nesto's real pages of
2026-12-25 (shortened copies are in tests/test_rippling.py).

Each page carries its content as data (<script id="__NEXT_DATA__">):
 * the list: "url" in sources.json, then "?page=1", "?page=2" ... (20 jobs a page; the first page is 0): title, address and
   places with their country. Only jobs with a place in Canada are kept, and jobs abroad are not opened;
 * one job: "jobPost": the text in two parts (about the company, about the role), the day it was made, the kind of employment.
Rippling answers our plain download with "forbidden" (HTTP 403), although its robots.txt allows these pages; the backup reader
(pipeline/scrapling_fetch.py) then opens them, as the owner allows since 2026-12-24. No HTTP happens in the parse functions."""
import json
import re
import time
from urllib.parse import urlsplit

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
MAX_PAGES = 50


def _data(html: str) -> dict:
    m = DATA.search(html)
    try:
        return json.loads(m[1])["props"]["pageProps"]
    except (TypeError, ValueError, KeyError) as e:
        raise ParseError("the page carries no data: a robot check, or the site changed") from e


def _places(locations) -> list:
    """The places in Canada: the town and province when they are given, else the words shown ("Remote (Canada)")."""
    here = [x for x in locations or [] if x.get("countryCode") == "CA"]
    return list(dict.fromkeys(", ".join(filter(None, (x.get("city"), x.get("stateCode")))) if x.get("city") else x.get("name") or "Canada"
                              for x in here))


def parse_listing(html: str, board: str) -> tuple:
    """One page of the list: its jobs in Canada, how many jobs it holds in all, and how many pages there are."""
    for q in (_data(html).get("dehydratedState") or {}).get("queries") or []:
        got = (q.get("state") or {}).get("data")
        if "job-posts" in (q.get("queryKey") or []) and isinstance(got, dict) and isinstance(got.get("items"), list):
            break
    else:
        raise ParseError("the page holds no job list: the site may have changed")
    rows = []
    for x in got["items"]:
        url, title, places = x.get("url") or "", " ".join((x.get("name") or "").split()), _places(x.get("locations"))
        parts = urlsplit(url)
        if title and places and parts.scheme == "https" and parts.netloc == "ats.rippling.com" and f"/{board}/jobs/" in parts.path:
            rows.append({"url": url, "job_id": x["id"], "title": title, "location": "; ".join(places)})
    return rows, len(got["items"]), int(got.get("totalPages") or 1)


def parse_job(html: str) -> dict:
    job = (_data(html).get("apiData") or {}).get("jobPost")
    if not job:
        raise ParseError("the page carries no job: it may have been taken down")
    said = job.get("description") or {}
    text = "\n\n".join(filter(None, (html_to_text(said.get(k) or "").strip() for k in ("company", "role"))))
    found, _ = extract_fields(text)
    kind = (job.get("employmentType") or {}).get("id")
    return {"title": " ".join((job.get("name") or "").split()) or None, "text": text, "posted_date": (job.get("createdOn") or "")[:10] or None,
            "category": (job.get("department") or {}).get("name"), "employment_status": found.get("employment_status") or kind,
            "salary_text": found.get("salary_text"), "closing_date": found.get("closing_date"),
            "closing_date_text": found.get("closing_date_text")}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 2))))
    base = source["url"].split("?")[0].rstrip("/")
    board, rows, seen, first = urlsplit(base).path.strip("/").split("/")[-2], {}, 0, None
    try:
        for n in range(MAX_PAGES):
            page = get(f"{base}?page={n}" if n else base, expect="html")
            first = first or page
            got, held, pages = parse_listing(page.body.decode("utf-8", errors="replace"), board)
            rows.update((r["url"], r) for r in got)
            seen += held
            if n and not held:
                raise ParseError(f"page {n + 1} of {pages} of the job list is empty")
            if n + 1 >= pages:
                break
        else:
            raise ParseError(f"the job list has more than {MAX_PAGES} pages")
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", f"None of the {seen} jobs on its list is in Canada. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, list(rows.values()), listing_sha=first.sha256, limit=limit, parse_errors=(ParseError,),
                            read=lambda row: parse_job(get(row["url"], expect="html").body.decode("utf-8", errors="replace")))
