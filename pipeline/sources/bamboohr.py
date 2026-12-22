"""BambooHR careers sites (<company>.bamboohr.com/careers): City of Hamilton, checked 2026-12-21.

BambooHR's careers page is filled in from two public, read-only data addresses that every visitor's browser uses:
 * the job list: https://<company>.bamboohr.com/careers/list -> {"result": [{"id", "jobOpeningName", "departmentLabel",
   "employmentStatusLabel", "location": {"city", "state"}}, ...]};
 * one job: https://<company>.bamboohr.com/careers/<id>/detail -> {"result": {"jobOpening": {"jobOpeningName",
   "description" (HTML), "compensation", "datePosted", "location", "jobOpeningShareUrl", ...}}}.
A job's link is https://<company>.bamboohr.com/careers/<id>, the page a visitor opens and applies from. A closing date is
read from the posting text when the employer writes one. sources.json "url" is the careers page
(https://<company>.bamboohr.com/careers). robots.txt is honoured. No HTTP happens in the parse functions."""
import json
import re
import time
from urllib.parse import urlsplit

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .sf_rmk import CLOSING, parse_date

MAX_JOBS = 500


def base(source) -> str:
    s = urlsplit(source["url"])
    return f"https://{s.netloc}/careers"


def _place(loc) -> str:
    loc = loc or {}
    country = loc.get("addressCountry") or loc.get("country")        # named only abroad ("Kampala, Central Region, Uganda"),
    country = None if str(country).lower() in ("canada", "ca") else country                    # so that abroad.py can tell
    return ", ".join(str(x) for x in (loc.get("city"), loc.get("state") or loc.get("province"), country) if x) or None


def parse_list(body: bytes, source) -> list:
    try:
        data = json.loads(body)
    except ValueError as e:
        raise ParseError(f"the job list is not JSON ({e}): the site may have changed") from e
    items = data.get("result") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ParseError("the job list has no 'result' list: the site may have changed")
    rows = []
    for it in items:
        jid = str(it.get("id") or "")
        if not jid.isdigit():
            continue
        rows.append({"url": f"{base(source)}/{jid}", "job_id": jid, "title": (it.get("jobOpeningName") or "").strip(),
                     "department": it.get("departmentLabel"), "employment_status": it.get("employmentStatusLabel"),
                     "location": _place(it.get("location")) or _place(it.get("atsLocation"))})
    return rows


def parse_detail(body: bytes) -> dict:
    try:
        data = json.loads(body)
        job = data["result"]["jobOpening"]
    except (ValueError, KeyError, TypeError) as e:
        raise ParseError("the job's data was not found: the site may have changed") from e
    text = html_to_text(job.get("description") or "")
    m = CLOSING.search(text)
    out = {"title": (job.get("jobOpeningName") or "").strip() or None, "text": text or None,
           "location": _place(job.get("location")), "department": job.get("departmentLabel"),
           "employment_status": job.get("employmentStatusLabel"), "salary_text": job.get("compensation") or None,
           "posted_date": parse_date(job.get("datePosted"))}
    if m:
        out["closing_date"], out["closing_date_text"] = parse_date(m.group(1)), m.group(0).strip()
    return {k: v for k, v in out.items() if v}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        got = get(base(source) + "/list", expect=None)
        rows = parse_list(got.body, source)
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job list shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit of {MAX_JOBS}. "
                                         "Saved postings were kept unchanged.")

    def read(row):
        return parse_detail(get(f"{row['url']}/detail", expect=None).body)

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=got.sha256, complete=True, limit=limit,
                            parse_errors=(ParseError,))
