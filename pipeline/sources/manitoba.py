"""Government of Manitoba (jobsearch.gov.mb.ca), checked against the real pages on 2026-12-22. The site has no robots.txt
(HTTP 404), so nothing is forbidden. Two kinds of public page are read, no HTTP happens in the parse functions:
 * the job list, /search.action: one table with every open competition. Each row has the competition's own number in its
   id, then: advertisement number, title, department, places, posted day, closing day (both yyyy-mm-dd);
 * one job, /advancedResult.action?ID=<number>: what the list shows under the table when a person clicks a row.
Never requested: the application form ("jobApplIntroInit.action")."""
import re
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

DAY = re.compile(r"\d{4}-\d\d-\d\d")
MAX_JOBS = 2000


def _t(el):
    return " ".join(el.get_text(" ").split()) or None if el else None


def places(written):
    """'Ashern MB, Swan River MB' -> 'Ashern, MB; Swan River, MB'."""
    parts = [p.strip(" ,") for p in re.split(r"(?<=\bMB)\s*,", written or "")]
    return "; ".join(re.sub(r"\s+MB$", ", MB", p) for p in parts if p) or None


def parse_listing(html: str, base_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", id="results_list_table")
    if table is None:
        raise ParseError("the table of competitions was not found: the site layout may have changed")
    rows = []
    for tr in table.find_all("tr", id=re.compile(r"^\d+$")):
        cells = [_t(td) for td in tr.find_all("td")]
        if len(cells) < 6 or not cells[1]:
            raise ParseError("a row of the table has no title or too few columns: the site layout may have changed")
        number, title, department, where, posted, closes = cells[:6]
        rows.append({"url": urljoin(base_url, f"advancedResult.action?ID={tr['id']}"), "job_id": number, "title": title,
                     "department": department, "location": places(where),
                     "posted_date": posted if DAY.fullmatch(posted or "") else None,
                     "closing_date": closes if DAY.fullmatch(closes or "") else None, "closing_text": closes})
    return rows


def parse_job_page(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    body = soup.select_one("#positionListing #bulletin") or soup.select_one("#positionListing")
    title = _t(body.find("h2")) if body else None
    if not title:
        raise ParseError("the competition was not found in the page: it may have closed, or the site layout has changed")
    for x in body(["script", "style", "form"]):
        x.decompose()
    text = re.sub(r"\n_\s*(?:Printer Friendly Version[\s\S]*)?$", "", html_to_text(str(body))).strip()
    after = body.find("h2").find_next_siblings("p")
    kind = next((k for k in map(_t, after[:4]) if k and re.search(r"(?i)\b(?:full|part)[- ]time\b|\bcasual\b|\bterm\b|\bseasonal\b", k)), None)
    found, _ = extract_fields(text)
    return {"title": title, "employment_status": kind, "salary_text": found.get("salary_text"), "text": text}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 0))))
    try:
        page = get(source["url"], expect="html")
        rows = parse_listing(page.body.decode("utf-8", errors="replace"), source["url"])
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit. Nothing was changed.")

    def read(row):
        return parse_job_page(get(row["url"], expect="html").body.decode("utf-8", errors="replace"))
    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=page.sha256, limit=limit)
