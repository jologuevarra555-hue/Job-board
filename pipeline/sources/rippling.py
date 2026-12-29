"""Rippling job boards (ats.rippling.com/<board>/jobs): nesto, Booster Juice, D-Wave and others. Written from the real data of nesto
and D-Wave of 2026-12-25 (shortened copies are in tests/test_rippling.py).

The board's own pages answer our plain download with "forbidden" (HTTP 403), but the public data address behind them answers it:
 * the list: https://api.rippling.com/platform/api/ats/v1/board/<board>/jobs, all jobs at once, one row for each of a job's places
   ("Montreal, Canada", "Hybrid (Burnaby, British Columbia, CA)", "Boca Raton, FL"). Only jobs with a place that names Canada, a
   province or a town in Canada are kept, and jobs abroad are not opened;
 * one job: the same address and the job's id: the text in two parts (about the company, about the role), the day it was made, the
   kind of employment. Its questions for applicants are not read.
"url" in sources.json is the board's own page, and jobs keep their own page there as their address. No HTTP happens in the parse functions."""
import json
import re
import time
from urllib.parse import urlsplit

from ..abroad import names_canada
from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

API = "https://api.rippling.com/platform/api/ats/v1/board/{board}/jobs"
ID = re.compile(r"[0-9a-f-]{36}")


def _data(body: str, kind):
    try:
        got = json.loads(body)
    except ValueError as e:
        raise ParseError("the answer is not data: a robot check, or the site changed") from e
    if not isinstance(got, kind):
        raise ParseError("the answer has another form than before: the site may have changed")
    return got


def parse_listing(body: str, board: str) -> tuple:
    """The jobs with a place in Canada (each once, with all its places there), and how many jobs the list holds in all."""
    jobs = {}
    for x in _data(body, list):
        url, title, key = x.get("url") or "", " ".join((x.get("name") or "").split()), x.get("uuid") or ""
        parts = urlsplit(url)
        if title and ID.fullmatch(key) and parts.scheme == "https" and parts.netloc == "ats.rippling.com" and f"/{board}/jobs/" in parts.path:
            job = jobs.setdefault(key, {"url": url, "job_id": key, "title": title, "places": []})
            place = " ".join(((x.get("workLocation") or {}).get("label") or "").split())
            if place and place not in job["places"] and names_canada(place):
                job["places"].append(place)
    return [{**{k: v for k, v in j.items() if k != "places"}, "location": "; ".join(j["places"])} for j in jobs.values() if j["places"]], len(jobs)


def parse_job(body: str) -> dict:
    job = _data(body, dict)
    said = job.get("description") or {}
    text = "\n\n".join(filter(None, (html_to_text(said.get(k) or "").strip() for k in ("company", "role"))))
    if not text:
        raise ParseError("the answer carries no job: it may have been taken down")
    found, _ = extract_fields(text)
    kind = (job.get("employmentType") or {}).get("id")
    return {"title": " ".join((job.get("name") or "").split()) or None, "text": text, "posted_date": (job.get("createdOn") or "")[:10] or None,
            "category": (job.get("department") or {}).get("name"), "employment_status": found.get("employment_status") or kind,
            "salary_text": found.get("salary_text"), "closing_date": found.get("closing_date"),
            "closing_date_text": found.get("closing_date_text")}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 2))))
    board = urlsplit(source["url"]).path.strip("/").split("/")[-2]
    listing = API.format(board=board)
    try:
        page = get(listing)
        rows, seen = parse_listing(page.body.decode("utf-8", errors="replace"), board)
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", f"None of the {seen} jobs on its list is in Canada. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, rows, listing_sha=page.sha256, limit=limit, parse_errors=(ParseError,),
                            read=lambda row: parse_job(get(f"{listing}/{row['job_id']}").body.decode("utf-8", errors="replace")))
