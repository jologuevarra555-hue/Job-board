"""City of Brantford. Its careers pages (brantford.ca/your-government/careers/current-opportunities/) fill themselves in from
two public data files on the city's own server, checked against the real files on 2026-12-21 (tests/fixtures/brantford_*):
 * listings_summary_govstack.json: {"Values": {"full-time": [{"jobID", "positionTitle", ...}], "part-time": [...], ...}},
   what each list page shows. It decides which jobs are listed, and its group is part of the job's address.
 * postings_govstack.json: every posting in full (title, department, pay, hours, dates, summary, qualifications).
Both are read once per run (two requests); no job page is opened. The posting dates are UTC times for 4:30 pm in Brantford,
the same calendar day. int.brantford.ca has no robots.txt. No HTTP happens in the parse functions."""
import json
import re
import time

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

DATA = "https://int.brantford.ca/API/HR/JobPostings/"
LISTS, POSTINGS = DATA + "listings_summary_govstack.json", DATA + "postings_govstack.json"
JOB = "https://www.brantford.ca/your-government/careers/current-opportunities/job-profile?jobID={id}&jobType={group}"


def _load(body: bytes, what: str):
    try:
        return json.loads(body.decode("utf-8-sig"))
    except ValueError as e:
        raise ParseError(f"{what} is not JSON ({e}): the site may have changed") from e


def _clean(v):
    return " ".join(str(v).split()) or None if v is not None else None


def _day(v):
    m = re.match(r"(\d{4})-?(\d{2})-?(\d{2})", str(v or ""))
    return "-".join(m.groups()) if m else None


def pay(lo, hi):
    """'80.92', '101.15' -> '$80.92 to $101.15 an hour'; yearly pay is in the tens of thousands."""
    try:
        lo, hi = float(lo or 0), float(hi or 0)
    except (TypeError, ValueError):
        return None
    top = max(lo, hi)
    if not top:
        return None
    unit = "a year" if top >= 1000 else "an hour"
    return f"${lo:,.2f} to ${hi:,.2f} {unit}" if lo and hi and lo != hi else f"${top:,.2f} {unit}"


def parse_lists(body: bytes) -> list:
    """[(job id, group, row)] in the order the site lists them."""
    groups = _load(body, "the job list")
    groups = groups.get("Values") if isinstance(groups, dict) else None
    if not isinstance(groups, dict):
        raise ParseError("the job list has no 'Values': the site may have changed")
    out, seen = [], set()
    for group, jobs in groups.items():
        for j in jobs or []:
            jid = str(j.get("jobID") or "")
            if jid and jid not in seen:
                seen.add(jid)
                out.append((jid, group, j))
    return out


def parse_postings(body: bytes) -> dict:
    data = _load(body, "the postings file")
    if not isinstance(data, list):
        raise ParseError("the postings file is not a list: the site may have changed")
    return {str(p.get("JobPostingID")): p for p in data if isinstance(p, dict)}


def row(jid, group, listed, p) -> dict:
    closing = _day((p or {}).get("ExternalClosingDate")) or _day(listed.get("closingDate"))
    out = {"url": JOB.format(id=jid, group=group), "job_id": jid, "title": _clean(listed.get("positionTitle")),
           "department": _clean(listed.get("department")), "closing_date": closing, "closing_text": closing}
    if not p:
        return out                       # listed, but its text is not in the file yet: shown without text
    facts = [("Hours per week", _clean(p.get("HoursPerWeek"))), ("Number of openings", _clean(p.get("NumberofOpenings"))),
             ("Union affiliation", _clean(p.get("UnionAssociationGroup")))]
    parts = ["\n".join(f"{k}: {v}" for k, v in facts if v)]
    for heading, key in (("Position Summary", "PositionSummary"), ("Qualifications", "Qualifications")):
        text = html_to_text(p.get(key) or "").strip()
        if text:
            parts.append(f"{heading}\n{text}")
    out.update(title=_clean(p.get("PositionName")) or out["title"], department=_clean(p.get("Department")) or out["department"],
               employment_status=_clean(p.get("PositionType")), posted_date=_day(p.get("ExternalPostingDate")),
               salary_text=pay(p.get("MinimumRateSalary"), p.get("MaximumRateSalary")),
               text="\n\n".join(x for x in parts if x) if len(parts) > 1 else None)
    return out


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        lists = get(LISTS)
        listed, postings = parse_lists(lists.body), parse_postings(get(POSTINGS).body)
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    rows = [r for r in (row(i, g, j, postings.get(i)) for i, g, j in listed) if r["title"]]
    if not rows:
        return RunResult("no_postings_found", "The job list shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, rows, listing_sha=lists.sha256, limit=limit)
