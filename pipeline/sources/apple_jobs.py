"""Apple's careers site (https://jobs.apple.com/en-ca/search?location=canada-CANC): jobs in Canada only, by the site's own
location filter. Checked against the real pages on 2026-12-22 (tests/fixtures/apple_jobs_*). The site has no robots.txt.

 * the job list: ...&page=<n>, 20 rows a page. The page carries its rows as data ("__staticRouterHydrationData"):
   loaderData.search.searchResults and totalRecords. A job open in several stores or offices has one row for each place;
   it is shown once, with all its places.
 * one job: /en-ca/details/<number>-<place>/<title>, the same kind of data: loaderData.jobDetails.jobsData.
"Pipeline" jobs (always open, such as store specialists) carry today's date every day, so their posting date is the one
their own page gives for the English posting. No HTTP happens in the parse functions."""
import json
import re
import time

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .sf_rmk import parse_date

SITE = "https://jobs.apple.com"
PER_PAGE = 20
MAX_PAGES = 40
DATA = re.compile(r'__staticRouterHydrationData\s*=\s*JSON\.parse\(("(?:[^"\\]|\\.)*")\)')
# Apple names a store by its shopping centre; the board needs the city.
STORES = {
    "southgate centre": "Edmonton, AB", "west edmonton": "Edmonton, AB", "chinook centre": "Calgary, AB",
    "market mall": "Calgary, AB", "pacific centre": "Vancouver, BC", "metrotown": "Burnaby, BC",
    "richmond centre": "Richmond, BC", "guildford town centre": "Surrey, BC", "coquitlam centre": "Coquitlam, BC",
    "polo park": "Winnipeg, MB", "halifax shopping centre": "Halifax, NS", "eaton centre": "Toronto, ON",
    "yorkdale": "Toronto, ON", "sherway gardens": "Toronto, ON", "fairview": "Toronto, ON", "square one": "Mississauga, ON",
    "oshawa centre": "Oshawa, ON", "upper canada mall": "Newmarket, ON", "markville": "Markham, ON",
    "mapleview": "Burlington, ON", "lime ridge": "Hamilton, ON", "masonville place": "London, ON", "conestoga": "Waterloo, ON",
    "rideau": "Ottawa, ON", "bayshore": "Ottawa, ON", "sainte-catherine": "Montréal, QC", "carrefour laval": "Laval, QC",
    "dix30": "Brossard, QC", "place ste-foy": "Québec, QC",
}


def page_url(source, page: int) -> str:
    return source["url"] + (f"&page={page}" if page > 1 else "")


def page_data(html: str, part: str) -> dict:
    m = DATA.search(html)
    try:
        got = json.loads(json.loads(m.group(1)))["loaderData"][part] if m else None
    except (ValueError, KeyError, TypeError) as e:
        raise ParseError(f"Apple's page data is not as expected ({e}): the site may have changed") from e
    if not isinstance(got, dict):
        raise ParseError("Apple's page carries no job data: the site may have changed")
    return got


def place(loc: dict):
    name = " ".join(str(loc.get("name") or "").split())
    return STORES.get(name.lower(), name) or None


def parse_list(html: str) -> tuple:
    """(rows, one for each job and place; number of rows the site states)."""
    data = page_data(html, "search")
    if not isinstance(data.get("searchResults"), list) or not isinstance(data.get("totalRecords"), int):
        raise ParseError("Apple's job list was not found in the page data: the site may have changed")
    rows = []
    for r in data["searchResults"]:
        number, title, slug = r.get("positionId"), r.get("postingTitle"), r.get("transformedPostingTitle")
        if not number or not title or not slug:
            raise ParseError("an Apple job without a number, title or address: the site may have changed")
        pipeline = bool(r.get("managedPipelineRole"))
        here = [p for x in r.get("locations") or [] if x.get("countryID") == "iso-country-CAN" and (p := place(x))]
        if not here:
            continue
        address = number if pipeline else r.get("reqId") or number
        rows.append({
            "url": f"{SITE}/en-ca/details/{number}", "posting_url": f"{SITE}/en-ca/details/{address}/{slug}", "job_id": number,
            "title": " ".join(title.split()), "location": "; ".join(here), "category": (r.get("team") or {}).get("teamName"),
            "posted_date": None if pipeline else parse_date(r.get("postingDate"))})
    return rows, data["totalRecords"]


def join_places(rows) -> list:
    """One row a job: the rows of a job open in several places become one with all of them."""
    out = {}
    for r in rows:
        one = out.setdefault(r["url"], dict(r))
        places = one["location"].split("; ")
        one["location"] = "; ".join(places + [p for p in r["location"].split("; ") if p not in places])
    return list(out.values())


def parse_job(html: str, number: str) -> dict:
    job = page_data(html, "jobDetails").get("jobsData")
    if not isinstance(job, dict) or not job.get("postingTitle"):
        raise ParseError("Apple's page has no job in it (it may have just closed)")
    if str(job.get("positionId") or job.get("jobNumber")) != number:
        raise ParseError(f"the page is for job {job.get('positionId') or job.get('jobNumber')}, not {number}")
    parts = []
    for head, key in ((None, "jobSummary"), ("Description", "description"), ("Minimum qualifications", "minimumQualifications"),
                      ("Preferred qualifications", "preferredQualifications")):
        text = html_to_text(str(job.get(key) or "").replace("\n", "<br>"))
        if text:
            parts.append(f"{head}\n{text}" if head else text)
    dates = [str(v.get("postingDate"))[:10] for v in ((job.get("postingPostLocationData") or {}).get("en_US") or {}).values()
             if isinstance(v, dict) and v.get("postingDate")]
    posted = min(dates) if dates and job.get("managedPipelineRole") else None
    return {"title": " ".join(job["postingTitle"].split()), "category": ", ".join(job.get("teamNames") or []) or None,
            "posted_date": posted, "text": "\n".join(parts) or None}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 2))))
    text = lambda got: got.body.decode("utf-8", errors="replace")   # noqa: E731
    rows, total, complete, sha = [], None, True, None
    for page in range(1, MAX_PAGES + 1):
        try:
            got = get(page_url(source, page), expect="html")
            new, stated = parse_list(text(got))
        except (FetchError, ParseError) as e:
            if page == 1:
                kind = ("parse_failed" if isinstance(e, ParseError) else
                        "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed")
                return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
            complete = False                       # a later page failed: keep what was read, mark nothing closed
            break
        sha, total = sha or got.sha256, stated if total is None else total
        rows += new
        if not new or page * PER_PAGE >= total:
            break
    if not rows:
        return RunResult("no_postings_found", "Apple's job list shows no jobs in Canada. Not treating that as 'all "
                                              "closed'. Saved postings were kept unchanged.")
    if len(rows) < total * 0.9:
        complete = False
    return listed_jobs.save(source, out_root, join_places(rows), listing_sha=sha, complete=complete, limit=limit,
                            read=lambda row: parse_job(text(get(row["posting_url"], expect="html")), row["job_id"]))
