"""Conestoga College (employment.conestogac.on.ca, the college's own job site). Checked against the real pages on 2026-12-22:
 * the list is the front page: three tables (faculty, support staff, administration), one row per job with the requisition
   number (a link to ViewCompetition.aspx?id=<number>), the title, the campus and the closing date;
 * one job: ViewCompetition.aspx?id=..., labelled fields ("Payband Range:", "Hours/Week:", "Vacancy Type:") and the text.
No HTTP happens in the parse functions."""
import re
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .sf_rmk import parse_date

PAGE = "contentPlaceHolderBody_CompetitionDetails_"
FIELD = PAGE + "formCompetitionDetails_"
PARTS = ("postitionSummary", "headerResponsibilities", "headerQualifications")      # the site's own spelling


def _s(v):
    return " ".join(str(v).split()) or None if v not in (None, "") else None


def parse_listing(html: str, base_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    if not soup.select_one('table[id*="gridCurrent"]'):
        raise ParseError("the page shows no table of openings: the site layout may have changed")
    rows = {}
    for a in soup.select('table[id*="gridCurrent"] a[href*="ViewCompetition.aspx?id="]'):
        cells = [_s(td.get_text(" ")) for td in a.find_parent("tr").find_all("td")]
        number = re.search(r"[?&]id=(\d+)", a["href"])
        if len(cells) < 4 or not number or not cells[1]:
            raise ParseError("a row of the job list has another layout than expected")
        url = urljoin(base_url, f"ViewCompetition.aspx?id={number.group(1)}")
        rows[url] = {"url": url, "job_id": cells[0], "title": cells[1], "location": town(cells[2]), "closing_text": cells[3]}
    return list(rows.values())


def day(s):
    """"Sunday, January 3, 2027 at 11:59 PM EST" -> "2027-01-03"; "Posted until position is filled" -> None."""
    m = re.search(r"[A-Z][a-z]+ \d{1,2}, \d{4}", s or "")
    return parse_date(m.group(0)) if m else None


def town(campus):
    """"Kitchener" -> "Kitchener, ON"; "Various" and "Off-Campus" name no town."""
    return f"{campus}, ON" if campus and not re.search(r"\b(?:various|multiple|campus|remote|other)\b", campus, re.I) else None


def parse_job(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    said = {}
    for label in soup.select(f'label[id^="{FIELD}label"]'):
        value = soup.find(id=label.get("for") or "-")
        said[(_s(label.get_text(" ")) or "").rstrip(":").strip().lower()] = _s(value.get_text(" ")) if value else None
    if not said.get("job title"):
        raise ParseError("the job's title was not found: it may have closed, or the site layout has changed")
    boxes = []
    for part in PARTS:
        heading = soup.find(id=PAGE + part)
        box = heading.find_parent("div", class_="col-12") if heading else None
        if box is not None and not any(box is b for b in boxes):
            boxes.append(box)
    text = "\n".join(html_to_text(str(b)).strip() for b in boxes)
    if len(text) < 200:
        raise ParseError("the job's text was not found: the site layout may have changed")
    pay, closing = said.get("payband range"), said.get("closing date")
    facts = [f"{name}: {said[key]}" for name, key in (("Starting rate", "starting rate"), ("Hours per week", "hours/week"),
                                                      ("Vacancy type", "vacancy type")) if said.get(key)]
    return {"title": said["job title"], "location": town(said.get("location")), "salary_text": pay or said.get("starting rate"),
            "posted_date": day(said.get("posting date")), "closing_date": day(closing), "closing_date_text": closing,
            "employment_status": said.get("vacancy type"), "text": "\n".join(facts + ["", text]) if facts else text}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 0))))
    try:
        page = get(source["url"], expect="html")
        rows = parse_listing(page.body.decode("utf-8", errors="replace"), source["url"])
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The list shows no jobs. Not treating that as 'all closed'. Saved postings were "
                                              "kept unchanged.")
    return listed_jobs.save(source, out_root, rows, listing_sha=page.sha256, limit=limit, parse_errors=(ParseError,),
                            read=lambda row: parse_job(get(row["url"], expect="html").body.decode("utf-8", errors="replace")))
