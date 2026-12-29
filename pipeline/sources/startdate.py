"""Employers whose job site is StartDate by HireGround (<name>.startdate.ca): Collingwood General and Marine Hospital, St. Joseph's Health Centre
Guelph and Lac La Biche County, checked against their real pages on 2026-12-25. robots.txt says no to automatic readers, so they are read
only with "read_anyway" (the owner's yes, pipeline/anyway.py).

The page is drawn by script. It asks its own system once for every open job ("/jobs/active"), with the full text, the town, the kind of work and
the first and last day. So the list page is opened once in a real browser (pipeline/browser.py) and that answer is read; nothing is pressed,
typed or signed in to, and no job page has to be opened. Jobs marked "internal" (for the employer's own staff) are left out.
A visitor gets the address the site itself gives out in its feed: /#/career/info/public/<number>.
"deadline_unreliable": true for an employer whose last days are years away and not real (Port of Vancouver: 2028): then only a last day written in
the text counts. sources.json gives "url" (https://<name>.startdate.ca/). No HTTP happens in the parse functions."""
import json
import re
from contextlib import ExitStack
from urllib.parse import urlsplit

from .. import browser
from ..extract import extract_fields
from ..fetch import FetchError, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .camh_oracle import last_day
from .listed_jobs import ParseError

LIST = "/jobs/active"


def _said(v) -> str:
    """The words in English, else in French: {"en": "Full-Time", "fr": null}, or the same inside a "name"."""
    v = v.get("name", v) if isinstance(v, dict) else {}
    return " ".join((v.get("en") or v.get("fr") or "").split()) if isinstance(v, dict) else ""


def parse_list(answers, site: str, last_days=True) -> list:
    found = [text for address, text in answers if LIST in address]
    if not found:
        raise ParseError("the page did not ask for its job list: the site may have changed")
    try:
        jobs = json.loads(found[-1])
    except ValueError as e:
        raise ParseError(f"the site's answer is not the data expected ({e}): the site may have changed") from e
    if not isinstance(jobs, list):
        raise ParseError("the site's answer is not a list of jobs: the site may have changed")
    out, host = {}, urlsplit(site).netloc
    for j in jobs:
        title = _said(j.get("name")) if isinstance(j, dict) else ""
        if not title or not isinstance(j.get("id"), int):
            raise ParseError("a job in the list has no number or title: the site may have changed")
        if j.get("is_internal") or (j.get("status") or "active") != "active":
            continue
        # a line break in the code is no new line
        at, about = j.get("location") or {}, j.get("description") or {}
        said = about.get("en") or about.get("fr") or ""
        text = html_to_text(re.sub(r"\s*\n\s*", " ", said)).strip()[:listed_jobs.MAX_CHARS]
        page = f"https://{host}/#/career/info/public/{j['id']}?language=en"
        facts = extract_fields(text)[0]
        ends = last_day(j.get("end_date")) if last_days else facts["closing_date"]
        out[j["id"]] = {"url": page, "posting_url": page, "job_id": str(j["id"]), "title": title,
                        "location": ", ".join(x.strip() for x in (at.get("city"), at.get("province")) if x and x.strip()) or None,
                        "category": "; ".join(filter(None, (_said(c) for c in j.get("category_display") or []))) or None,
                        "employment_status": kind if (kind := _said(j.get("job_type"))) not in ("", "General") else None, "posted_date": (j.get("start_date") or "")[:10] or None,
                        "closing_date": ends, "closing_text": ends if last_days else facts["closing_date_text"],
                        "text": text if len(text) > 100 else None, "salary_text": facts["salary_text"] or extract_fields(html_to_text(said))[0].get("salary_text")}
    return list(out.values())


def fetch_source(source, out_root, *, robots_fn=default_robots, limit=None, visit=None, **kw):
    from ..run import RunResult      # imported here to avoid a circular import
    kept = "Saved postings were kept unchanged."
    if not robots_fn(source["url"]):
        return RunResult("blocked_by_robots", f"robots.txt does not allow reading this careers site. {kept}")
    with ExitStack() as stack:
        try:
            jobs = parse_list(stack.enter_context((visit or browser.visit)()).answers(source["url"], LIST), source["url"],
                              not source.get("deadline_unreliable"))
        except (FetchError, ParseError) as e:
            return RunResult("parse_failed" if isinstance(e, ParseError) else "fetch_failed", f"{e}. {kept}")
    if not jobs:
        return RunResult("no_postings_found", f"The list shows no jobs. Not treating that as 'all closed'. {kept}")
    return listed_jobs.save(source, out_root, jobs, limit=limit)
