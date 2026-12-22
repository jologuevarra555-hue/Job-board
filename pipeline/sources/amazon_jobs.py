"""Amazon's corporate careers site (https://www.amazon.jobs), jobs in Canada only. Checked against the real data on
2026-12-22 (tests/fixtures/amazon_jobs.json): 343 jobs in Canada.

The site's own search answers with data, and that is all this reads:
  /en/search.json?normalized_country_code[]=CAN&result_limit=100&offset=<n>&sort=recent
  -> {"hits": 343, "jobs": [{"id_icims", "title", "job_path", "locations", "description", "basic_qualifications",
      "preferred_qualifications", "job_schedule_type", "posted_date", ...}]}
Every row holds the whole posting, so no job page is opened: about four requests a run. robots.txt allows everything but
/internal. Amazon's other site, hiring.amazon.ca (hourly warehouse jobs), answers "forbidden" (403), its robots.txt too:
that is a no, so those jobs are not here. No HTTP happens in the parse function."""
import json
import re
import time

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .sf_rmk import parse_date

SITE = "https://www.amazon.jobs"
PAGE = 100
MAX_JOBS = 3000
PARTS = ((None, "description"), ("Basic qualifications", "basic_qualifications"),
         ("Preferred qualifications", "preferred_qualifications"))
# "Toronto, ON, CAN - 118,600.00 CAD Annually", "... - 118,600.00 - 160,000.00 CAD Annually"
PAY = re.compile(r"\bCAN\s*-\s*([\d,]+(?:\.\d+)?)(?:\s*-\s*([\d,]+(?:\.\d+)?))?\s*CAD\s+(annually|hourly)", re.I)


def list_url(offset: int) -> str:
    return f"{SITE}/en/search.json?normalized_country_code%5B%5D=CAN&result_limit={PAGE}&offset={offset}&sort=recent"


def _s(v):
    v = " ".join(str(v).split()) if v not in (None, "") else ""
    return v or None


def _places(job) -> tuple:
    """(places in Canada, "Whitby, ON; Toronto, ON"; does any of the job's places lie in Canada?)."""
    names, here = [], False
    for raw in job.get("locations") or []:
        try:
            loc = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            continue
        if loc.get("normalizedCountryCode") != "CAN":
            continue
        here = True
        name = ", ".join(x for x in (_s(loc.get("normalizedCityName") or loc.get("city")), _s(loc.get("region"))) if x)
        if name and name not in names:
            names.append(name)
    if not job.get("locations"):
        here = job.get("country_code") == "CAN"
        names = [", ".join(x for x in (_s(job.get("city")), _s(job.get("state"))) if x)] if here else []
    return "; ".join(n for n in names if n) or None, here


def _money(s: str) -> str:
    return "$" + re.sub(r"\.00$", "", s)


def _pay(text: str):
    """The pay line at the end of a posting; the same line for several offices counts once."""
    found = []
    for lo, hi, per in PAY.findall(text):
        one = f"{_money(lo)}{' to ' + _money(hi) if hi and hi != lo else ''} per {'year' if per.lower() == 'annually' else 'hour'}"
        if one not in found:
            found.append(one)
    return "; ".join(found) or None


def parse_list(body: bytes) -> tuple:
    """(rows, number of rows on this page before filtering, total the site states)."""
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
        jobs, total = data["jobs"], int(data["hits"])
        if data.get("error"):
            raise ValueError(data["error"])
        rows = []
        for j in jobs:
            number, path = _s(j.get("id_icims")), _s(j.get("job_path"))
            if not number or not _s(j.get("title")) or not (path or "").startswith("/en/jobs/"):
                raise ValueError("a job without a number, title or address")
            place, here = _places(j)
            if not here:
                continue
            text = "\n".join(f"{head}\n{t}" if head else t for head, key in PARTS if (t := html_to_text(j.get(key) or "")))
            schedule = _s(j.get("job_schedule_type"))
            rows.append({
                "url": f"{SITE}/en/jobs/{number}", "posting_url": SITE + path, "job_id": number, "title": _s(j["title"]),
                "location": place or "Canada", "category": _s(j.get("job_category")), "department": _s(j.get("company_name")),
                "employment_status": schedule.replace("-", " ").title() if schedule else None,
                "posted_date": parse_date(j.get("posted_date")), "salary_text": _pay(text), "text": text or None})
        return rows, len(jobs), total
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise ParseError(f"Amazon's job list is not as expected ({e}): the format may have changed") from e


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 2))))
    rows, seen, complete, sha, total = [], set(), True, None, None
    for offset in range(0, MAX_JOBS, PAGE):
        try:
            got = get(list_url(offset))
            page, count, stated = parse_list(got.body)
        except (FetchError, ParseError) as e:
            if offset == 0:
                kind = ("parse_failed" if isinstance(e, ParseError) else
                        "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed")
                return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
            complete = False                       # a later page failed: keep what was read, mark nothing closed
            break
        sha, total = sha or got.sha256, stated if total is None else total
        rows += [r for r in page if r["url"] not in seen]
        seen.update(r["url"] for r in page)
        if count < PAGE or offset + count >= total:
            break
    if not rows:
        return RunResult("no_postings_found", "Amazon's job list shows no jobs in Canada. Not treating that as 'all "
                                              "closed'. Saved postings were kept unchanged.")
    if len(rows) < total * 0.95:
        complete = False
    return listed_jobs.save(source, out_root, rows, listing_sha=sha, complete=complete, limit=limit)
