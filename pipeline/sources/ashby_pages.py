"""Ashby job sites, read from their public pages (jobs.ashbyhq.com/<company>): Wealthsimple, 1Password, Jobber, Cohere, Benevity.
Checked against Wealthsimple's real pages on 2026-12-22 (tests/fixtures/ashby_*.html).

Ashby's data address (job_board_api, "ashby") answers 401 when asked for its robots.txt, so it is not used here. robots.txt of
the public site allows its job pages, and each page carries its content as data ("window.__appData = {...}"):
 * the job list, jobs.ashbyhq.com/<company>: jobBoard.jobPostings (id, title, place names, kind of work, pay in short);
 * one job, jobs.ashbyhq.com/<company>/<id>: posting (text, department, deadline) and a schema.org JobPosting with the country.
These employers also hire abroad: a job is shown only when its page places it in Canada; the others are remembered and not
opened again. "place_names": {"KOHO (CAN)": "Canada"} says what an employer's own name for a place means. No HTTP happens in the parse functions."""
import json
import re
import time
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs, schema_jobs
from .listed_jobs import ParseError

SITE = "https://jobs.ashbyhq.com"
TORONTO = ZoneInfo("America/Toronto")
KINDS = {"FullTime": "Full-time", "PartTime": "Part-time", "Intern": "Internship", "Contract": "Contract", "Temporary": "Temporary"}


def _s(v):
    return " ".join(str(v).split()) or None if v not in (None, "") else None


def app_data(html: str) -> dict:
    i = html.find("window.__appData")
    try:
        data = json.JSONDecoder().raw_decode(html, html.index("{", i))[0] if i >= 0 else None
    except ValueError as e:
        raise ParseError(f"the page's job data is not readable: {e}") from e
    if not isinstance(data, dict):
        raise ParseError("the page carries no job data (window.__appData): the site may have changed")
    return data


def _facts(j: dict) -> dict:
    names = [j.get("locationName")] + [x.get("locationName") for x in j.get("secondaryLocations") or [] if isinstance(x, dict)]
    names += [x for x in j.get("secondaryLocationNames") or [] if isinstance(x, str)]
    return {"title": _s(j.get("title")), "location": "; ".join(dict.fromkeys(filter(None, map(_s, names)))) or None,
            "employment_status": KINDS.get(j.get("employmentType"), _s(j.get("employmentType"))),
            "salary_text": _s(j.get("compensationTierSummary"))}


def parse_list(html: str, company: str) -> list:
    jobs = (app_data(html).get("jobBoard") or {}).get("jobPostings")
    if not isinstance(jobs, list):
        raise ParseError("the page carries no job list: the site may have changed, or the company left Ashby")
    return [{"url": f"{SITE}/{quote(company)}/{j['id']}", "job_id": j["id"], **_facts(j)}
            for j in jobs if isinstance(j, dict) and j.get("id") and _s(j.get("title"))]


def countries(html: str, posting: dict) -> list:
    """The countries of a job: its schema.org places, and "Remote (Canada)" in the place names."""
    found = []
    for j in schema_jobs.find_postings(html)[:1]:
        for key in ("jobLocation", "applicantLocationRequirements"):
            places = j.get(key)
            for p in places if isinstance(places, list) else [places]:
                a = p.get("address") if isinstance(p, dict) and isinstance(p.get("address"), dict) else p
                c = (a.get("addressCountry") or (a.get("name") if key != "jobLocation" else None)) if isinstance(a, dict) else None
                c = _s(c.get("name") if isinstance(c, dict) else c)
                if c:
                    found.append("Canada" if c.lower() in ("ca", "can", "canada") else c)
    if re.search(r"\bCanada\b", _facts(posting)["location"] or ""):
        found.append("Canada")
    return list(dict.fromkeys(found))


def parse_job(html: str) -> dict:
    p = app_data(html).get("posting")
    if not isinstance(p, dict):
        raise ParseError("the page carries no job: it may have been taken down")
    where = countries(html, p)
    if where and "Canada" not in where:
        raise listed_jobs.Elsewhere(where)
    if not where:
        raise ParseError("the job page does not say in which country the job is")
    try:                                             # "2027-01-04T05:00:00.000Z" is January 4 in Toronto
        deadline = datetime.fromisoformat(str(p.get("applicationDeadline")).replace("Z", "+00:00")).astimezone(TORONTO).date().isoformat()
    except ValueError:
        deadline = None
    ld = next(iter(schema_jobs.find_postings(html)), {})
    return {**_facts(p), "department": _s(p.get("departmentExternalName") or p.get("departmentName")),
            "posted_date": str(ld.get("datePosted") or "")[:10] or None, "closing_date": deadline,
            "text": html_to_text(p.get("descriptionHtml") or "")}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    company = source["board"]
    try:
        got = get(f"{SITE}/{quote(company)}", expect="html")
        rows = parse_list(got.body.decode("utf-8", errors="replace"), company)
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job list shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")

    def read(row):
        job = parse_job(get(row["url"], expect="html").body.decode("utf-8", errors="replace"))
        job["location"] = (source.get("place_names") or {}).get(job["location"], job["location"])
        return job
    return listed_jobs.save_in_countries(source, out_root, rows, wanted=["Canada"], listing_sha=got.sha256, limit=limit,
                                         parse_errors=(ParseError,), read=read)
