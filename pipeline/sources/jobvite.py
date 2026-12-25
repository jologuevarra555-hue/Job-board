"""Jobvite careers sites (jobs.jobvite.com/<company>): EPCOR, checked 2026-12-21.

 * the job list: https://jobs.jobvite.com/<company>/jobs, plain HTML: one table row per job with a link
   /<company>/job/<id> and the job's place ("Edmonton, Alberta", "Round Rock, Texas" or "2 Locations");
 * one job: https://jobs.jobvite.com/<company>/job/<id>, plain HTML with a schema.org JobPosting (title, datePosted,
   employmentType, industry, jobLocation with addressCountry) and the posting text in .jv-job-detail-description.
EPCOR also hires in the United States, and this board is for Canada: a job whose list place names a US state is left
out without opening its page; a job with several places ("2 Locations") is opened first and kept only when one of its
places is in Canada. A closing date is read from the posting text when the employer writes one. sources.json "url" is
the job list; "list_path": "/search" for a board whose list stands there, in the newer layout (LASIK MD).
"page_query": what to add to a job's address to read it, for an employer that shows this list inside its own website: without
"?nl=1&fr=false" Jobvite sends every visitor there (The Royal). robots.txt is honoured. No HTTP happens in the parse functions."""
import json
import re
import time
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .sf_rmk import CLOSING, parse_date

MAX_JOBS = 500
PROVINCES = {"alberta", "british columbia", "manitoba", "new brunswick", "newfoundland and labrador", "newfoundland",
             "nova scotia", "ontario", "prince edward island", "quebec", "québec", "saskatchewan", "yukon",
             "northwest territories", "nunavut", "ab", "bc", "mb", "nb", "nl", "ns", "on", "pe", "qc", "sk", "yt", "nt",
             "nu", "canada"}
US_STATES = {"alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware", "florida",
             "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
             "maryland", "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana", "nebraska",
             "nevada", "new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio",
             "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee",
             "texas", "utah", "vermont", "virginia", "washington", "west virginia", "wisconsin", "wyoming",
             "united states", "usa", "az", "tx", "nm", "ny", "fl", "il", "wa"}


def _clean(s) -> str:
    return " ".join((s or "").split())


def where(place: str):
    """'canada', 'abroad' or None (cannot tell from the list: open the job page)."""
    last = _clean(place).split(",")[-1].strip().lower()
    if last in PROVINCES:
        return "canada"
    if last in US_STATES:
        return "abroad"
    return None


def board(source):
    s = urlsplit(source["url"])
    return f"https://{s.netloc}/{s.path.strip('/').split('/')[0]}"


def parse_list(html: str, source) -> list:
    soup = BeautifulSoup(html, "html.parser")
    company = urlsplit(board(source)).path.strip("/")
    rows, seen = [], set()
    for a in soup.find_all("a", href=True):
        m = re.fullmatch(rf"/{re.escape(company)}/job/([A-Za-z0-9]+)/?", a["href"].split("?")[0])
        if not m or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        tr = a.find_parent("tr")
        cells = [_clean(td.get_text(" ")) for td in tr.find_all("td")] if tr else []
        # the place is the cell after the title; a job without one can show its number there instead (VON: "ReqID: 45618")
        place = next((c for c in cells[1:] if not re.match(r"req(?:uisition)? ?id\b", c, re.I)), None)
        name, town = a.select_one(".jv-job-list-name"), a.select_one(".jv-job-list-location")      # the newer list (LASIK MD)
        rows.append({"url": f"{board(source)}/job/{m.group(1)}", "job_id": m.group(1), "title": _clean((name or a).get_text(" ")),
                     "location": re.sub(r"\s+,", ",", _clean(town.get_text(" "))) or None if town else place})
    if not rows and soup.select_one(".jv-job-list, .jv-page-body") is None:
        raise ParseError("the job list was not found: the site layout may have changed")
    return rows


def next_page(html: str, source) -> "str | None":
    """The address behind "Next" under a list of more than 50 jobs (LASIK MD), on the same board."""
    a = BeautifulSoup(html, "html.parser").select_one("a.jv-pagination-next[href]")
    url = urljoin(board(source) + "/", a["href"]) if a else ""
    return url if url.startswith(board(source) + "/") else None


def parse_job(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    posting = {}
    for t in soup.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(t.string or "")
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("@type") == "JobPosting":
            posting = d
    desc = soup.select_one(".jv-job-detail-description")
    if not posting and desc is None:
        raise ParseError("job details not found in the page: the site layout may have changed")
    text = html_to_text(str(desc)) if desc is not None else html_to_text(posting.get("description") or "")
    places, countries = [], []
    locs = posting.get("jobLocation") or []
    for loc in (locs if isinstance(locs, list) else [locs]):
        addr = (loc or {}).get("address") or {}
        places.append(", ".join(x for x in (addr.get("addressLocality"), addr.get("addressRegion")) if x))
        countries.append((addr.get("addressCountry") or "").strip().lower())
    m = CLOSING.search(text)
    h2 = soup.select_one("h2.jv-header")
    out = {"title": posting.get("title") or (_clean(h2.get_text(" ")) if h2 else None),
           "text": text or None, "posted_date": parse_date(posting.get("datePosted")),
           "employment_status": posting.get("employmentType") or None, "category": posting.get("industry") or None,
           "location": "; ".join(p for p in places if p) or None,
           "in_canada": any(c in ("canada", "ca") for c in countries) or not countries}
    if m:
        out["closing_date"], out["closing_date_text"] = parse_date(m.group(1)), m.group(0).strip()
    return out


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        got = get(board(source) + source.get("list_path", "/jobs"), expect="html")
        rows = parse_list(got.body.decode("utf-8", errors="replace"), source)
        page, known = got, {r["url"] for r in rows}
        while more := next_page(page.body.decode("utf-8", errors="replace"), source):
            page = get(more, expect="html")
            new = [r for r in parse_list(page.body.decode("utf-8", errors="replace"), source) if r["url"] not in known]
            if not new or len(rows) > MAX_JOBS:
                break
            rows += new
            known.update(r["url"] for r in new)
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job list shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit of {MAX_JOBS}. "
                                         "Saved postings were kept unchanged.")
    opened, kept, abroad, complete, query = {}, [], 0, True, source.get("page_query", "")
    for r in rows:
        w = where(r["location"] or "")
        if w == "abroad":
            abroad += 1
            continue
        if w is None:                          # several places: the job page says where
            try:
                opened[r["url"]] = job = parse_job(get(r["url"] + query, expect="html").body.decode("utf-8", errors="replace"))
            except (FetchError, ParseError):
                complete = False               # cannot tell: keep nothing closed because of it
                continue
            if not job.pop("in_canada"):
                abroad += 1
                continue
            r["location"] = job.get("location") or r["location"]
        kept.append(r)

    def read(row):
        job = opened.pop(row["url"], None) or parse_job(get(row["url"] + query, expect="html").body.decode("utf-8",
                                                                                                    errors="replace"))
        job.pop("in_canada", None)
        return job

    note = f"{abroad} job(s) outside Canada left out." if abroad else ""
    return listed_jobs.save(source, out_root, kept, read=read, listing_sha=got.sha256, complete=complete, limit=limit,
                            parse_errors=(ParseError,), note=note)
