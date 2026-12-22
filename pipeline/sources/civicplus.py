"""CivicPlus town websites, whose job list is the page Jobs.aspx (Salmon Arm, Nelson, Red Deer County, Hinton and others). Checked
against the real pages on 2026-12-22. No HTTP happens in the parse functions:
 * Jobs.aspx lists every open job once under its category (".listing"), and some a second time under "Featured"; each has its
   title, the days it was posted and closes, and the start of its text;
 * one job: Jobs.aspx?JobID=<name-number>, the same page with only that job.
Categories for people who are not employees (council committees, boards, volunteers) are left out."""
import re
import time
from datetime import datetime
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

NOT_JOBS = re.compile(r"\b(?:boards?|committees?|commissions?|volunteers?|bids?|tenders?|elections?)\b(?!.*\b(?:careers?|jobs?|employment)\b)", re.I)
DAY = r"([A-Z][a-z]+ \d{1,2}, \d{4})"


def _t(el):
    return " ".join(el.get_text(" ").split()) if el else ""


def _day(s):
    try:
        return datetime.strptime(s, "%B %d, %Y").date().isoformat()
    except (TypeError, ValueError):
        return None


def parse_listing(html: str, base_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    if soup.select_one("#divJobContentListingDetails") is None:
        raise ParseError("the job list was not found: the site layout may have changed")
    rows = {}
    for part in soup.select(".listing"):
        category = _t(part.find("h2"))
        for d in part.select(".job"):
            a = d.select_one("h3 a[href]")
            job = (parse_qs(urlsplit(a["href"]).query).get("JobID") or [""])[0] if a else ""
            title = _t(a)
            if not re.fullmatch(r"[\w-]+", job) or not title:
                raise ParseError("a job in the list has no title or address: the site layout may have changed")
            if NOT_JOBS.search(category) or NOT_JOBS.search(title):
                continue
            days = next((_t(s) for s in d.find_all("span", recursive=False) if _t(s).startswith("Posted ")), "")
            posted, closes = re.search("Posted " + DAY, days), re.search("Closes " + DAY, days)
            number = job.rsplit("-", 1)[-1]
            rows.setdefault(number, {"url": urljoin(base_url, f"/Jobs.aspx?JobID={job}"), "job_id": None, "title": title, "category": None,
                                     "posted_date": _day(posted[1]) if posted else None,
                                     "closing_date": _day(closes[1]) if closes else None, "closing_text": closes[1] if closes else None})
    return list(rows.values())


def parse_job_page(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    body = soup.select_one("#divJobContentListingDetails")
    for x in body.select("script, style, nav, form, input, button, .visuallyhidden") if body else []:
        x.decompose()
    text = html_to_text(str(body)).strip() if body else ""
    if len(text) < 150:
        raise ParseError("the job's text was not found in the page: the site layout may have changed")
    return {"text": text}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 0))))
    try:
        page = get(source["url"], expect="html")
        rows = parse_listing(page.body.decode("utf-8", errors="replace"), source["url"])
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")

    def read(row):
        return parse_job_page(get(row["url"], expect="html").body.decode("utf-8", errors="replace"))
    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=page.sha256, limit=limit)
