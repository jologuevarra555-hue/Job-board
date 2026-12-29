"""Employers whose job site is Workzoom's Curos (curos.ca/curos/<code>/V/TRBJO_PUBLIC): Amherstburg, Essex, Renfrew County and the Regional District
of Central Okanagan, written from Amherstburg's real page of 2026-12-25. robots.txt says no to automatic readers, so they are read only with
"read_anyway" (the owner's yes, pipeline/anyway.py).

The page is drawn by script, so it is opened in a real browser (pipeline/browser.py); nothing is pressed, typed or signed in to:
 * the list: the page itself asks its system for a table of the open jobs ("desc=buildQueryTableData"), with title, town and the job's own address
   (?requisition_number=138&view=detail&lang=en);
 * one job: that address, opened the same way; its text stands in .jobOpeningDetails and the last day in .closeDate.
sources.json gives "url" (the job site). No HTTP happens in the parse functions."""
import json
import re
import time
from contextlib import ExitStack

from bs4 import BeautifulSoup

from .. import browser
from ..extract import extract_fields
from ..fetch import FetchError, robots_allows as default_robots
from ..htmltext import INVISIBLE, html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

TABLE = "desc=buildQueryTableData"


def _s(v) -> str:
    v = v.get("*") if isinstance(v, dict) else v
    return " ".join(str(v).split()) if v else ""


def parse_list(answers, site: str) -> tuple:
    """(rows, whether the list is whole). The page asks for two such tables: the list of jobs, then the first job's own fields."""
    for _, text in answers:
        try:
            data = json.loads(text)
        except ValueError:
            continue
        jobs = data.get("rows") if isinstance(data, dict) else None
        if not isinstance(jobs, list) or (jobs and "drv_posting_url" not in jobs[0]):
            continue
        out = []
        for j in jobs:
            number, title, page = _s(j.get("requisition_number")), _s(j.get("job_title")), _s(j.get("drv_posting_url"))
            if not number or not title or not page.startswith(site.split("?")[0] + "?"):
                raise ParseError("a job in the list has no number, title or address: the site may have changed")
            place = ", ".join(x for x in (_s(j.get("bws_id__address__ci")), _s(j.get("bws_id__address__sb"))) if x)
            out.append({"url": page, "posting_url": page, "job_id": number, "title": title, "location": place or None})
        return out, len(out) >= int(data.get("row_count") or 0)
    raise ParseError("the page did not ask for its job list: the site may have changed")


def parse_job(html: str, title: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    box = soup.select_one(".jobOpeningContainer")
    shown = " ".join(box.select_one(".jobTitle").get_text(" ").split()) if box and box.select_one(".jobTitle") else None
    if shown is None:
        raise ParseError("the job was not found in the page: it may have just closed, or the site layout changed")
    if shown != title:
        raise ParseError(f'the page shows the job "{shown}", not "{title}"')
    details = box.select_one(".jobOpeningDetails")
    text = INVISIBLE.sub("", html_to_text(str(details))).strip() if details else ""
    if len(text) < 100:
        raise ParseError("the job's text was not found in the page: the site layout may have changed")
    closes, place = box.select_one(".closeDate"), box.select_one(".jobLocation")
    day = re.search(r"\d{4}-\d\d-\d\d", closes.get_text(" ")) if closes else None
    out = {"text": text[:listed_jobs.MAX_CHARS], "salary_text": extract_fields(text)[0].get("salary_text"),
           "location": " ".join(place.get_text(" ").split()) if place else None}
    if day:
        out.update(closing_date=day[0], closing_date_text=" ".join(closes.get_text(" ").split()))
    return {k: v for k, v in out.items() if v}


def fetch_source(source, out_root, *, robots_fn=default_robots, sleep=time.sleep, delay=1.0, limit=None, visit=None, **kw):
    from ..run import RunResult      # imported here to avoid a circular import
    kept = "Saved postings were kept unchanged."
    if not robots_fn(source["url"]):
        return RunResult("blocked_by_robots", f"robots.txt does not allow reading this careers site. {kept}")
    with ExitStack() as stack:
        try:
            site = stack.enter_context((visit or browser.visit)())
            rows, whole = parse_list(site.answers(source["url"], TABLE, settle_ms=4000), source["url"])
        except (FetchError, ParseError) as e:
            return RunResult("parse_failed" if isinstance(e, ParseError) else "fetch_failed", f"{e}. {kept}")
        if not rows:
            return RunResult("no_postings_found", f"The list shows no jobs. Not treating that as 'all closed'. {kept}")

        def read(row):
            sleep(delay)
            return parse_job(site.html(row["url"], wait_for=".jobOpeningDetails .text"), row["title"])
        return listed_jobs.save(source, out_root, rows, read=read, complete=whole, limit=limit)
