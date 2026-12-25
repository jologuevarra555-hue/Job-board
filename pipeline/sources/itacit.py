"""Employers whose job site is iTacit (<name>.itacit.com/itacit-career-ui/): Horizon Health Network, New Brunswick, checked against its real
data on 2026-12-25. Its robots.txt says no to automatic readers, so it is read only with "read_anyway" (the owner's yes, pipeline/anyway.py).

The page is drawn by script from the site's own public data, the same addresses every visitor's browser uses (no sign-in):
 * the list: /itacit-career-ws/api/job?CLIENT=<n>&SID=<n>&LANGUAGE=en&START=<n>&LIMIT=50 -> {"count": 102, "data": [{"JOB_POSTING_ID", ...}]};
 * one job: /itacit-career-ws/api/job/<number>?... -> the same fields plus the text, the pay and the last day.
A visitor gets /itacit-career-ui/postings/<number>. sources.json gives "url" (the page with its CLIENT and SID).
Horizon writes the town first in the title and its own post number last ("Miramichi Licensed Practical Nurse (LPNA) PCN 1750938"): the number
goes, and "Miramichi Area" becomes the town. No HTTP happens in the parse functions."""
import json
import re
import time
from datetime import datetime
from urllib.parse import parse_qs, urlencode, urlsplit

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

PER_PAGE, MAX_JOBS = 50, 2000
PAID = {"H": " an hour", "D": " a day", "W": " a week", "B": " every two weeks", "M": " a month", "Y": " a year"}


def _address(source, what: str, **more) -> str:
    u = urlsplit(source["url"])
    asked = {k: v[0] for k, v in parse_qs(u.query).items() if k in ("CLIENT", "SID")}
    return f"https://{u.netloc}/{what}?" + urlencode({**asked, "LANGUAGE": "en", **more})


def job_link(source, number: str) -> str:
    return _address(source, f"itacit-career-ui/postings/{number}")


def _load(body, want: str) -> dict:
    try:
        data = json.loads(body)
    except ValueError as e:
        raise ParseError(f"the site's answer is not the data expected ({e}): the site may have changed") from e
    if not isinstance(data, dict) or want not in data:
        raise ParseError(f"the site's answer has no '{want}': the site may have changed")
    return data


def _s(v) -> str:
    return " ".join(str(v).split()) if v not in (None, "") else ""


def row(source, j) -> dict:
    number, title = _s(j.get("JOB_POSTING_ID")), re.sub(r"\s*\bPCN\s*#?\s*[\d, &/-]+$", "", _s(j.get("JOB_POSTING_NM")))
    if not number or not title:
        raise ParseError("a job in the list has no number or title: the site may have changed")
    town = re.sub(r"\s+Area$|^.*\bArea\s*-\s*(?=\w)", "", _s(j.get("CITY_NM")))            # "Upper River Valley Area - Perth" is in Perth
    if town and re.match(re.escape(town) + r"\s+\w", title, re.I):
        title = title[len(town):].strip(" -–:,")
    link = job_link(source, number)
    return {"url": link, "posting_url": link, "job_id": number, "title": title,
            "location": ", ".join(x for x in (town, _s(j.get("XS_PROVINCE_STATE_SHORT_NM"))) if x) or None,
            "category": "; ".join(_s(c.get("JOB_CATEGORY_NM")).strip("_ ") for c in j.get("XS_JOB_POSTING_CATEGORY_NM") or []) or None,
            "employment_status": ", ".join(_s(c.get("JOB_TYPE_NM")) for c in j.get("XS_JOB_POSTING_TYPE_NM") or []) or None}


def parse_list(body, source) -> tuple:
    data = _load(body, "data")
    return [row(source, j) for j in data["data"]], data.get("count")


def _pay(j):
    low, high, more = (_s(j.get(k)) for k in ("SALARY_RANGE_LOW_TX", "SALARY_RANGE_HIGH_TX", "SALARY_DETAIL_TX"))
    money = " to ".join("$" + x.lstrip("$") for x in dict.fromkeys((low, high)) if x)
    return " ".join(x for x in (money + PAID.get(j.get("SALARY_TYPE_ID"), "") if money else "", more if not (money and more) or more.startswith("(") else f"({more})") if x) or None


def _day(v):
    """"2027-01-06T23:59:00-04:00" (the province's own time) and "24 Dec 2026"."""
    m = re.match(r"\d{4}-\d\d-\d\d", _s(v))
    try:
        return m[0] if m else datetime.strptime(_s(v), "%d %b %Y").date().isoformat()
    except ValueError:
        return None


def parse_job(body) -> dict:
    j = _load(body, "JOB_POSTING_ID")
    text = html_to_text(j.get("JOB_POSTING_DESC_TX") or "").strip()
    last = _day(j.get("DEADLINE_DTT"))
    out = {"text": text or None, "salary_text": _pay(j) or extract_fields(text)[0].get("salary_text"), "posted_date": _day(j.get("POSTED_DT")),
           "closing_date": last, "closing_date_text": last, "department": _s(j.get("XS_ORG_UNIT_NM")) or None}
    return {k: v for k, v in out.items() if v}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, delay=1.0, limit=None):
    from ..run import RunResult      # imported here to avoid a circular import
    kept = "Saved postings were kept unchanged."
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay)
    rows, count = {}, None
    try:
        while len(rows) < MAX_JOBS and (count is None or len(rows) < count):
            page, count = parse_list(get(_address(source, "itacit-career-ws/api/job", START=len(rows), LIMIT=PER_PAGE)).body, source)
            new = {r["url"]: r for r in page if r["url"] not in rows}
            rows.update(new)
            if not new:
                break
    except FetchError as e:
        return RunResult("blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed", f"{e}. {kept}")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. {kept}")
    if not rows:
        return RunResult("no_postings_found", f"The list shows no jobs. Not treating that as 'all closed'. {kept}")
    complete = len(rows) >= (count or 0)
    return listed_jobs.save(source, out_root, list(rows.values()), limit=limit, complete=complete, parse_errors=(ParseError,),
                            note="" if complete else f"The list showed {len(rows)} of the {count} jobs it states.",
                            read=lambda r: parse_job(get(_address(source, f"itacit-career-ws/api/job/{r['job_id']}")).body))
