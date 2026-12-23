"""Scout Talent careers sites (<name>.scouterecruit.net, <name>.applynow.net.au): Regional District of Okanagan-Similkameen. Checked against
the real pages on 2026-12-22; robots.txt allows the list and the job pages. No HTTP happens in the parse functions:
 * the site's first page lists every open job in full, one ".jobblock" each, whose data- attributes give the title, number,
   place, posted and closing days, and whether the job is only for the employer's own staff (those are left out);
 * one job: its page's "#job_description"."""
import re
import time
from datetime import datetime
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import canonical
from . import listed_jobs
from .listed_jobs import ParseError

SYSTEM = (".scouterecruit.net", ".applynow.net.au")


def _t(el):
    return " ".join(el.get_text(" ").split()) or None if el else None


def _day(s):
    m = re.match(r"\s*(\d{4}-\d\d-\d\d)", s or "")
    if m:
        return m[1]
    try:
        return datetime.strptime(" ".join((s or "").split()), "%d %b %Y").date().isoformat()
    except ValueError:
        return None


def parse_listing(html: str, base_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    if soup.select_one("#joblist") is None and soup.select_one("#jobs") is None:
        raise ParseError("the job list (#joblist) was not found: the site layout may have changed")
    rows = []
    for d in soup.select(".jobblock"):
        url, title = canonical(d.get("data-url") or ""), " ".join((d.get("data-title") or "").split())
        where = urlsplit(url)
        # the list and the jobs may stand on two addresses (MPA Society: new-opportunites., mpa-society.scouterecruit.net)
        # or one per home under its other name (V!VA: viva-retirement-communities., viva-barrhaven.applynow.net.au)
        hosts = {next((s for s in SYSTEM if (h or "").endswith(s)), h) for h in (where.hostname, urlsplit(base_url).hostname)}
        if not title or where.scheme != "https" or len(hosts) != 1:
            raise ParseError("a job in the list has no title or address: the site layout may have changed")
        if d.get("data-external") == "false" or (d.get("data-country") or "Canada") != "Canada":
            continue
        ends = d.get("data-expires_at") or None
        kind = _t(d.select_one(".employment_status"))
        rows.append({"url": url, "job_id": d.get("data-reference") or d.get("data-id"), "title": title,
                     "location": d.get("data-location") or None, "employment_status": kind.capitalize() if kind else None,
                     "salary_text": d.get("data-salary_info") or None, "posted_date": _day(d.get("data-published_at")),
                     "closing_date": _day(ends), "closing_text": ends})
    return rows


def parse_job_page(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    title, body = _t(soup.select_one("h1.job-title")), soup.select_one("#job_description")
    text = html_to_text(str(body)).strip() if body else ""
    text = re.sub(r"\n(?:Scroll down to apply\.?\n)?(?:https://\S+/jobs/\S+\n)?Apply Now$", "", text)
    if not title or len(text) < 100:
        raise ParseError("the job's text was not found in the page: the site layout may have changed")
    found, _ = extract_fields(text)
    return {"title": title, "salary_text": found.get("salary_text"), "text": text}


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
