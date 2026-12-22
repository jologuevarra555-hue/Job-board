"""Government of Newfoundland and Labrador (www.hiring.gov.nl.ca), checked against the real pages on 2026-12-22. The site has no
robots.txt (HTTP 404), so nothing is forbidden. Public pages only, no HTTP happens in the parse functions:
 * /api/competitions/public, the data the page "Public Career Opportunities" fills itself with: every open competition with
   its number, title, department, places, kind of position, pay, and posting and closing days;
 * /Competitions/Details/<id>, one competition ("Open in new tab" on that page).
Never requested: the list for the government's own staff (/Competitions/Internal) and the application form."""
import json
import re
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

MAX_JOBS = 2000


def _s(v):
    return " ".join(str(v).split()) or None if v not in (None, "") else None


def _day(v):
    m = re.match(r"\d{4}-\d\d-\d\d", str(v or ""))
    return m[0] if m else None


def places(job):
    """'St. John's, NL; Gander, NL'. "Multiple locations" names no town: the province is all that is known."""
    names = [n for n in (_s(x.get("locationName")) for x in job.get("locations") or []) if n]
    named = [n for n in names if not re.search(r"(?i)multiple|various|to be determined|province", n)]
    named = [n.replace(" - ", "-") for n in named if not n.startswith("M.V. ")]        # a ferry is not a town
    return "; ".join(f"{n}, NL" for n in named) or "Newfoundland and Labrador"


def parse_list(body: bytes, base_url: str) -> list:
    try:
        jobs = json.loads(body.decode("utf-8", errors="replace"))
        rows = []
        for j in jobs:
            if j.get("isInternal") or j.get("isCancelled"):
                continue
            title = _s(j["jobTitle"])
            if not title:
                raise ParseError("a competition has no title: the site's data may have changed")
            kinds = [_s(p.get("positionType")) for p in j.get("positions") or []]
            rows.append({"url": urljoin(base_url, f"/Competitions/Details/{int(j['id'])}"), "job_id": _s(j.get("compNumber")), "title": title,
                         "department": _s(j.get("parentEmployer")) or _s(j.get("employer")), "location": places(j),
                         "employment_status": ", ".join(dict.fromkeys(k for k in kinds if k and k != "Various")) or None,
                         "category": "; ".join(filter(None, (_s(c.get("jobCategoryName")) for c in j.get("jobCategories") or []))) or None,
                         "salary_text": _s(j.get("salary")), "posted_date": _day(j.get("statusChangeDate")),
                         "closing_date": _day(j.get("closingDate")), "closing_text": _s(j.get("closingDate"))})
        return rows
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise ParseError(f"the list of competitions is not readable data ({e!r}): the site may have changed") from e


def parse_job_page(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    body = soup.select_one("div.competition-details") or soup.find("main")      # <body> has the same class
    for x in body.select("script, style, nav, form, template, button, footer, .no-print") if body else []:
        x.decompose()
    text = html_to_text(str(body)).strip() if body else ""
    if len(text) < 200:
        raise ParseError("the competition's text was not found in the page: it may have closed, or the site layout has changed")
    return {"text": text}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 0))))
    try:
        got = get(urljoin(source["url"], "/api/competitions/public"))
        rows = parse_list(got.body, source["url"])
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit. Nothing was changed.")

    def read(row):
        return parse_job_page(get(row["url"], expect="html").body.decode("utf-8", errors="replace"))
    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=got.sha256, limit=limit)
