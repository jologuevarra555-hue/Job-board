"""University Affairs (universityaffairs.ca/search-jobs/), the Universities Canada job board, for universities whose own
careers site may not be read (its robots.txt forbids the job list, or it turns readers away). The universities post
these jobs there themselves: mostly professors, researchers, deans and other senior staff, not every job they have.
Its robots.txt allows every page and asks for 10 seconds between requests (checked 2026-12-22): "crawl_delay": 10.

 * the list: one page with every open job of every university, a ".job__block" each (title, institution, province, date);
 * one job: /search-jobs/?job_id=<n> with "Advertised until" and the full posting text (.single__job-content).

sources.json: "institution" is a pattern the institution's name must match in full ("University of Alberta.*" also takes
its campuses); "campuses" gives the city of a campus that is not in "default_location". All these sources share the lane "universityaffairs", and one run reads the list page once for all of them.
No HTTP happens in the parse functions."""
import re
import time
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import absolute, canonical, same_site
from . import listed_jobs
from .listed_jobs import ParseError

LIST_AGE = 3600                    # seconds a list page is reused by the other universities of the same run
DAY = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")
_lists = {}


def _t(el):
    return " ".join(el.get_text(" ").split()) if el else ""


def _day(el):
    m = DAY.search(_t(el))
    return m.group(1) if m else None


def parse_listing(html: str, page_url: str) -> list:
    """Every job on the board, with its institution."""
    blocks = BeautifulSoup(html, "html.parser").select(".job__block")
    if not blocks:
        raise ParseError("the job cards were not found on University Affairs: the page layout may have changed")
    rows = {}
    for b in blocks:
        a = b.select_one('a[href*="job_id="]')
        title, who = _t(b.select_one(".job__title")), _t(b.select_one(".job__block-institution"))
        if not a or not title or not who:
            continue
        url = canonical(absolute(page_url, a["href"]))
        number = parse_qs(urlsplit(url).query).get("job_id", [""])[0]
        if number.isdigit() and url.startswith("https://") and same_site(url, page_url):
            rows.setdefault(url, {"url": url, "job_id": number, "title": title, "institution": who,
                                  "posted_date": _day(b.select_one(".job__block-date"))})
    if not rows:
        raise ParseError("no job could be read on University Affairs: the page layout may have changed")
    return list(rows.values())


def parse_job_page(html: str, url: str) -> dict:
    page = BeautifulSoup(html, "html.parser")
    text = html_to_text(str(page.select_one(".single__job-content") or "")).strip()
    if len(text) < 200:
        raise ParseError("the job's text was not found on University Affairs: the page layout may have changed")
    m = re.search(r"Advertised until\s*(20\d\d-\d\d-\d\d)", _t(page.select_one(".single__job-meta")))
    return {"text": text, "closing_date": m.group(1) if m else None,
            "closing_text": f"Advertised until {m.group(1)}" if m else None}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0, clock=time.monotonic):
    from ..run import RunResult
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 10))))
    try:
        saved = _lists.get(source["url"])
        if fetch_fn is default_fetch and saved and clock() - saved[0] < LIST_AGE:
            _, everything, sha = saved
        else:
            page = get(source["url"], expect="html")
            everything = parse_listing(page.body.decode("utf-8", errors="replace"), page.final_url or source["url"])
            sha = page.sha256
            _lists[source["url"]] = (clock(), everything, sha)
    except (FetchError, ParseError) as e:
        kind = "fetch_failed" if isinstance(e, FetchError) else "parse_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    rows = [dict(r) for r in everything if re.fullmatch(source["institution"], r["institution"], re.I)]
    for r in rows:                              # the board names only the province: a campus in another city says so here
        r["location"] = next((v for k, v in source.get("campuses", {}).items() if k in r["institution"]), None)

    def read(row):
        got = get(row["url"], expect="html")
        return parse_job_page(got.body.decode("utf-8", errors="replace"), row["url"])

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=True, limit=limit,
                            note="" if rows else f"{source['company']} has no jobs on University Affairs right now.")
