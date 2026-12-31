"""Careers sites built with Eightfold (<company>.eightfold.ai/careers, or the employer's own address): Eaton, Worley, Morgan
Stanley. Checked against the real answers on 2026-12-22. Their robots.txt files allow /careers and /api/pcsx.

 * the job list: the search the page itself runs, <site>/api/pcsx/search?domain=<domain>&query=&location=Canada&start=<n>, ten
   jobs an answer: {"data": {"count": 71, "positions": [{"id", "name", "displayJobId", "department", "postedTs",
   "standardizedLocations": ["Calgary, AB, CA", ...], "positionUrl": "/careers/job/<id>"}]}};
 * one job: <site>/api/pcsx/position_details?position_id=<id>&domain=<domain>&hl=en, with the whole text ("jobDescription").
Visitors are sent to the job's own page, <site>/careers/job/<id>. The last part of each standardized place is its country, so jobs
abroad are left out even if the site stops applying its Location filter, and a job open in several countries shows its places
here only. sources.json: "url" (<site>/careers) and "domain", the company's name in the addresses above ("eaton.com").
robots.txt is honoured. No HTTP happens in the parse functions."""
import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

MAX_PAGES = 250          # ten jobs a page: Starbucks lists 1,832 in Canada (2026-12-29)


def _s(v):
    return " ".join(str(v).split()) if v not in (None, "") else ""


def _data(body: bytes) -> dict:
    try:
        data = json.loads(body.decode("utf-8", errors="replace")).get("data")
    except (ValueError, AttributeError):
        data = None
    if not isinstance(data, dict):
        raise ParseError("the answer is not the job data expected: the site may have changed")
    return data


def places_here(position: dict) -> list:
    """The job's places in Canada, "Calgary, AB". The site's own names decide only when it gives no standardized ones."""
    found = []
    for name in position.get("standardizedLocations") or []:
        parts = [p.strip() for p in _s(name).split(",") if p.strip()]
        if parts and parts[-1] == "CA":                             # the country: a place in California ends with US
            found.append(", ".join(parts[:-1]) or "Canada")
    if not position.get("standardizedLocations"):
        found = [_s(p) for p in position.get("locations") or [] if re.search(r"\bCanada\b|\bCAN\b", _s(p))]
    return list(dict.fromkeys(found))


def _day(stamp):
    try:
        return datetime.fromtimestamp(int(stamp), timezone.utc).date().isoformat() if stamp else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def parse_list(body: bytes, site: str) -> tuple:
    """([row, ...] of the jobs in Canada, how many jobs the answer held, how many the site states)"""
    data = _data(body)
    positions = data.get("positions")
    if not isinstance(positions, list):
        raise ParseError("the answer has no list of jobs: the site may have changed")
    rows = []
    for p in positions:
        here = places_here(p) if isinstance(p, dict) else []
        if here and p.get("id") and _s(p.get("name")):
            rows.append({"url": f"{site}/careers/job/{p['id']}", "position": str(p["id"]), "title": _s(p["name"]),
                         "job_id": _s(p.get("displayJobId")) or str(p["id"]), "location": "; ".join(here),
                         "department": _s(p.get("department")) or None, "posted_date": _day(p.get("postedTs"))})
    return rows, len(positions), int(data.get("count") or 0)


def parse_job(body: bytes) -> dict:
    job = _data(body)
    text = html_to_text(job.get("jobDescription") or "").strip()
    if not _s(job.get("name")) or not text:
        raise ParseError("the job's data has no title or no text")
    here = places_here(job)
    if not here:
        raise listed_jobs.Elsewhere([_s(x) for x in job.get("locations") or []])
    return {"title": _s(job["name"]), "location": "; ".join(here), "department": _s(job.get("department")) or None, "text": text}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    u = urlsplit(source["url"])
    site, domain = f"{u.scheme}://{u.netloc}", source["domain"]
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    rows, held, total, complete, sha = {}, 0, 0, True, None
    for _ in range(MAX_PAGES):
        ask = urlencode({"domain": domain, "query": "", "location": "Canada", "start": held})
        try:
            got = get(f"{site}/api/pcsx/search?{ask}")
            found, size, total = parse_list(got.body, site)
        except (FetchError, ParseError) as e:
            if not held:
                kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
                return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
            complete = False                 # the pages read so far still count; nothing is closed this time
            break
        sha, held = sha or got.sha256, held + size
        rows.update({r["url"]: r for r in found})
        if not size or held >= total:
            break
    if not rows:
        return RunResult("no_postings_found", f"None of the {held} jobs listed is in Canada. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")

    def read(row):
        ask = urlencode({"position_id": row["position"], "domain": domain, "hl": "en"})
        return parse_job(get(f"{site}/api/pcsx/position_details?{ask}").body)

    return listed_jobs.save(source, out_root, list(rows.values()), read=read, listing_sha=sha, limit=limit,
                            complete=complete and held >= total * 0.95, parse_errors=(ParseError, listed_jobs.Elsewhere))
