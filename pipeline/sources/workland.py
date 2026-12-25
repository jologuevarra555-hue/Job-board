"""Employers whose job site is Workland's Atlas (atlas.workland.com/careers/<employer>): North Bay Regional Health Centre, the Montreal Heart
Institute, FrancoSud, CISSS de la Côte-Nord; checked against the real pages on 2026-12-25. The host has no robots.txt (HTTP 404).

The page is drawn by script. It asks for its list twelve jobs at a time ("job/published-external"), and that answer already holds each job's
whole posting, so the page is opened in a real browser (pipeline/browser.py), once for each page of the list, and the data it gets is what
is read. Nothing is pressed or typed, and no job page has to be opened. Visitors get the job's own page: /work/<number>/<name>.
The times are in UTC, so a day that ends at midnight in Canada is put back to that day (last_day).
sources.json gives "url", the employer's page on that site. No HTTP happens in the parse functions."""
import json
import re
import time

from .. import browser
from ..fetch import FetchError, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .camh_oracle import last_day
from .listed_jobs import ParseError

LIST = "job/published-external"
SITE = "https://atlas.workland.com"
MAX_LIST_PAGES = 60


def parse_list(answers, page: int) -> tuple:
    """(jobs of this page of the list, number of pages)"""
    for _, text in answers:
        try:
            data = json.loads(text)
        except ValueError:
            continue
        if isinstance(data, dict) and isinstance(data.get("data"), list) and data.get("current_page") == page:
            return [_job(j) for j in data["data"] if j.get("published_external") and not j.get("is_cancelled_externally")], data.get("last_page") or 1
    raise ParseError(f"the site did not give page {page} of its job list: the site may have changed")


def _place(at) -> str:
    return ", ".join(x.strip() for x in (at.get("city"), at.get("province_or_state_code") or at.get("country_code")) if (x or "").strip())


def _said(j, key) -> str:
    """The English words, or the French ones of a job posted in French only (its "title" and "description" are then empty)."""
    every = j.get("translations") if isinstance(j.get("translations"), dict) else {}
    return next((x for x in (j.get(key), *((every.get(lang) or {}).get(key) for lang in ("en", "fr", *every))) if (x or "").strip()), "")


def _job(j) -> dict:
    number, title = j.get("id"), " ".join(_said(j, "title").split())
    if not number or not title:
        raise ParseError("a job in the list has no number or title: the site may have changed")
    text = html_to_text(_said(j, "description")).strip()
    kinds = [t.get("name") for t in j.get("types") or [] if t.get("name")]
    closes = last_day((j.get("external_expiry_date") or "").replace(" ", "T") + "Z")
    return {"url": f"{SITE}/work/{number}/{_said(j, 'url')}".rstrip("/"), "job_id": str(number),
            "title": re.sub(r"\s*\{[^{}]*\}$", "", title) or title,                    # "Manager {NU CS-26-072}": union and file number
            "location": "; ".join(dict.fromkeys(filter(None, map(_place, j.get("locations") or [])))) or None,
            "countries": {at.get("country_code") for at in j.get("locations") or []},
            "employment_status": ", ".join(dict.fromkeys(kinds)) or None, "posted_date": (j.get("published_externally_at") or "")[:10] or None,
            "closing_date": closes, "closing_text": closes, "text": text[:listed_jobs.MAX_CHARS] or None}


def fetch_source(source, out_root, *, robots_fn=default_robots, sleep=time.sleep, limit=None, visit=None, **kw):
    from ..run import RunResult      # imported here to avoid a circular import
    kept, base = "Saved postings were kept unchanged.", source["url"].rstrip("/")
    if not robots_fn(base):
        return RunResult("blocked_by_robots", f"robots.txt does not allow reading this careers site. {kept}")
    rows, page, last = {}, 1, 1
    try:
        with (visit or browser.visit)() as opened:
            while page <= min(last, MAX_LIST_PAGES):
                if page > 1:
                    sleep(max(2.0, float(source.get("crawl_delay", 0))))
                jobs, last = parse_list(opened.answers(f"{base}/jobs?page={page}", LIST), page)
                rows.update((r["url"], r) for r in jobs)
                page += 1
    except (FetchError, ParseError) as e:
        return RunResult("parse_failed" if isinstance(e, ParseError) else "fetch_failed", f"{e}. {kept}")
    jobs = [r for r in rows.values() if not r["countries"] or "CA" in r["countries"]]
    if not jobs:
        return RunResult("no_postings_found", f"The list shows no jobs. Not treating that as 'all closed'. {kept}")
    return listed_jobs.save(source, out_root, jobs, limit=limit, complete=last <= MAX_LIST_PAGES)
