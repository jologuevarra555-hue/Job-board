"""Employers whose job site is TalentPoolBuilder (<employer>.talentpoolbuilder.com): Windsor Regional Hospital and St. Joseph's Care Group of
Thunder Bay, checked against the real pages on 2026-12-25. The host has no robots.txt (it answers with its job page), so nothing is forbidden.

 * the list is filled in by script, so the page is opened in a real browser (pipeline/browser.py) and the data it gets ("jobs/list") is what is
   read: title, address, first and last day, pay, kind of work, department;
 * one job, https://<employer>.talentpoolbuilder.com/<title>/<number>/, is plain HTML with standard job data; its description is the posting.
Nothing is pressed or typed. The site never gives more than 100 jobs: a list of exactly 100 may be cut, so nothing is marked closed then.
sources.json gives "url". No HTTP happens in the parse functions."""
import json
import re
import time
from datetime import datetime
from urllib.parse import quote, urljoin

from .. import browser
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .schema_jobs import find_postings

LIST = "jbApi/v1/jobs/list"
MOST = 100


def _day(v):
    try:
        return datetime.strptime(v or "", "%b %d, %Y").date().isoformat()
    except ValueError:
        return None


def _pay(j):
    """'$36.93 - $50.38' says no unit; an amount under 200 can only be an hour's pay."""
    pay = " ".join((j.get("wage") or "").split())
    top = re.findall(r"\$([\d,]+(?:\.\d+)?)", pay)
    if top and max(float(x.replace(",", "")) for x in top) < 1:         # "$0.01 Hourly": Hôpital Montfort's form needs an amount for its doctors
        return None
    return pay + " an hour" if top and not re.search(r"[A-Za-z]", pay) and float(top[-1].replace(",", "")) < 200 else pay or None


def parse_list(answers, base: str) -> list:
    for _, text in answers:
        try:
            data = json.loads(text)
        except ValueError:
            continue
        if isinstance(data, dict) and isinstance(data.get("jobs"), list):
            break
    else:
        raise ParseError("the page did not give its job list: the site may have changed")
    rows = {}
    for j in data["jobs"]:
        number, title = j.get("campaign_id"), " ".join((j.get("job_title") or "").split())
        if not number or not title:
            raise ParseError("a job in the list has no number or title: the site may have changed")
        if j.get("country") not in (None, "", "Canada"):
            continue
        name = quote("-".join(re.findall(r"[^\W_]+", title)))
        rows[number] = {"url": urljoin(base, f"/{name}/{number}/"), "job_id": str(number), "title": title,
                        "location": ", ".join(x for x in (j.get("city"), j.get("state")) if x) or None, "department": j.get("department_name"),
                        "employment_status": j.get("employment_status_name"), "salary_text": _pay(j), "posted_date": _day(j.get("campaign_start")),
                        "closing_date": _day(j.get("campaign_end")), "closing_text": j.get("campaign_end")}
    return list(rows.values())


def parse_job(html: str) -> dict:
    job = next(iter(find_postings(html)), None)
    text = html_to_text(str((job or {}).get("description") or "")).strip()
    if not text:
        raise ParseError("the job's page has no posting on it: the job may have just closed, or the site changed")
    return {"text": text[:listed_jobs.MAX_CHARS]}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, delay=1.0, limit=None, visit=None):
    from ..run import RunResult      # imported here to avoid a circular import
    kept = "Saved postings were kept unchanged."
    if not robots_fn(source["url"]):
        return RunResult("blocked_by_robots", f"robots.txt does not allow reading this careers site. {kept}")
    try:
        with (visit or browser.visit)() as opened:
            rows = parse_list(opened.answers(source["url"], LIST), source["url"])
    except (FetchError, ParseError) as e:
        return RunResult("parse_failed" if isinstance(e, ParseError) else "fetch_failed", f"{e}. {kept}")
    if not rows:
        return RunResult("no_postings_found", f"The list shows no jobs. Not treating that as 'all closed'. {kept}")
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 0))))
    return listed_jobs.save(source, out_root, rows, limit=limit, complete=len(rows) != MOST,
                            read=lambda r: parse_job(get(r["url"], expect="html").body.decode("utf-8", errors="replace")))
