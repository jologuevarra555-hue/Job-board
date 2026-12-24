"""Employers whose job site is Infor's "Candidate Space" (Unity Health Toronto: St. Michael's Hospital, St. Joseph's Health Centre and
Providence Healthcare), checked against the real pages on 2026-12-24. The host has no robots.txt (HTTP 404), so nothing is forbidden.

unityhealth.to's careers page links to it. The page is drawn by script, and its data is given only to a visitor who has the page open (asked
for by itself it answers HTTP 400), so the page is opened in a real browser (pipeline/browser.py) and the data it gets is what is read:
 * the list ("JobPostingListWebServices"): every open posting at once, with number, title, place, first and last day;
 * one posting ("Find_PostingDisplay"), at its own address (JobReq=<number>&JobPost=<times posted>): text, pay, kind of work, hours, union.
Nothing is pressed or typed, and the sign-in, profile and application pages are never opened. The posting's address is also the link
visitors get. A job's key is its number alone, because JobPost goes up each time the same job is posted again.
sources.json gives "url" (the list, as the employer links to it). No HTTP happens in the parse functions."""
import json
import re
from contextlib import ExitStack
from urllib.parse import urlsplit

from .. import browser
from ..fetch import FetchError, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

LIST, POSTING = "JobPostingListWebServices", "Find_PostingDisplay"
FACTS = (("Shift/hours of work", "UHTShiftHoursWork"), ("Contract duration", "UHTContractDuration"), ("Union affiliation", "UHTUnionDescription"))


def _day(v):
    m = re.fullmatch(r"(\d{4})(\d\d)(\d\d)", v or "")
    return "-".join(m.groups()) if m else None


def _place(v):
    """'CA:ON:Toronto:St. Joseph's HealthCentre' -> 'St. Joseph's Health Centre, Toronto, ON'."""
    parts = [p.strip() for p in (v or "").replace("HealthCentre", "Health Centre").split(":")]
    return ", ".join(p for p in reversed(parts[1:]) if p) if len(parts) > 2 and parts[0] == "CA" else None


def _data(answers, part, name) -> list:
    """The records called `name` in the answers whose address has `part` in it."""
    out = []
    for address, text in answers:
        if part not in address:
            continue
        try:
            data = json.loads(text)
        except ValueError as e:
            raise ParseError(f"the site's answer is not the data expected ({e}): the site may have changed") from e
        many = data.get(name + "Array") if isinstance(data, dict) else None
        out += [x[name] for x in ([data] if many is None else many) if isinstance(x, dict) and isinstance(x.get(name), dict)]
        if many is None and not out:
            raise ParseError(f"the site's answer has no {name}: the site may have changed")
    return out


def job_url(source, number, posting) -> str:
    at = urlsplit(source["url"])
    return (f"{at.scheme}://{at.netloc}{at.path}?context.dataarea=hcm&webappname=CandidateSelfService&context.session.key.HROrganization=1"
            f"&context.session.key.JobBoard=EXTERNAL&_saveKeys=true&JobPost={posting}&JobReq={number}&context.session.key.noheader=true")


def parse_list(answers, source) -> list:
    if not any(LIST in address for address, _ in answers):
        raise ParseError("the page did not ask for its job list: the site may have changed")
    jobs = {}
    for r in _data(answers, LIST, "JobPostingListWebServices_ListOperationResponse"):
        number, posting = r.get("JobRequisition") or "", r.get("JobPosting") or ""
        title = " ".join((r.get("__Description_translation___") or "").split())
        if not (number.isdigit() and posting.isdigit() and title):
            raise ParseError("a job in the list has no number or title: the site may have changed")
        if number in jobs and int(posting) < jobs[number][0]:
            continue                                              # posted twice: the newest one
        jobs[number] = int(posting), {
            "url": f"{source['url'].partition('?')[0]}#{number}", "posting_url": job_url(source, number, posting), "job_id": number,
            "title": title, "location": _place(r.get("LocationOfJob")), "posted_date": _day(r.get("PostingDateRange.Begin")),
            "closing_date": _day(r.get("PostingDateRange.End")), "closing_text": _day(r.get("PostingDateRange.End"))}
    return [row for _, row in jobs.values()]


def _pay(d):
    """'$41.15 to $58.98 an hour'. The site names no unit; an amount under 200 can only be an hour's pay."""
    low, high = (float(x) if re.fullmatch(r"\d+(?:\.\d+)?", x or "") else 0 for x in (d.get("SalaryRange.BeginningPay"), d.get("SalaryRange.EndingPay")))
    if not low or high < low:
        return None
    said = " to ".join(f"${v:,.2f}" for v in dict.fromkeys((low, high)))
    return said + (" an hour" if high < 200 else "")


def parse_job(answers, number: str) -> dict:
    d = next((x for x in _data(answers, POSTING, "Find_PostingDisplay_FormOperationResponse") if x.get("JobRequisition") == number), None)
    if d is None:
        raise ParseError(f"the page of job {number} does not show that job: it may have just closed")
    body = html_to_text(d.get("__PositionDescription_translation___") or "")
    facts = [f"{label}: {' '.join(d[k].split())}" for label, k in FACTS if re.search(r"[A-Za-z]", d.get(k) or "")]
    return {"text": "\n".join([body, *facts]) if body else None, "salary_text": _pay(d),
            "employment_status": d.get("__WorkType.Description_translation___")}


def fetch_source(source, out_root, *, robots_fn=default_robots, limit=None, visit=None, **kw):
    from ..run import RunResult      # imported here to avoid a circular import
    kept = "Saved postings were kept unchanged."
    if not robots_fn(source["url"]):
        return RunResult("blocked_by_robots", f"robots.txt does not allow reading this careers site. {kept}")
    with ExitStack() as stack:                                # one browser visit for the list and its jobs
        try:
            opened = stack.enter_context((visit or browser.visit)())
            rows = parse_list(opened.answers(source["url"], LIST), source)
        except (FetchError, ParseError) as e:
            return RunResult("parse_failed" if isinstance(e, ParseError) else "fetch_failed", f"{e}. {kept}")
        if not rows:
            return RunResult("no_postings_found", f"The list shows no jobs. Not treating that as 'all closed'. {kept}")

        def read(row):
            if not robots_fn(row["posting_url"]):
                raise FetchError(f"{row['posting_url']}: blocked by robots.txt")
            return parse_job(opened.answers(row["posting_url"], POSTING), row["job_id"])
        return listed_jobs.save(source, out_root, rows, read=read, limit=limit)
