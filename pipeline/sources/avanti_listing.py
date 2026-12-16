"""Employers whose own careers page lists their jobs in a table that links to an Avanti job board
(<name>.myavanti.ca): the City of Spruce Grove (https://www.sprucegrove.org/careers, checked 2026-12-16).

Avanti's robots.txt does not allow automated reading, so the Avanti pages themselves are never requested. Only the
employer's own careers page is read: each table row gives the job title (linking to the posting on Avanti, where
people read and apply), a department or location, and the closing date. Those details are what the board shows, with
the link to the full posting. No HTTP happens in parse_listing."""
import re
import time
from datetime import datetime
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..urls import canonical
from . import listed_jobs
from .listed_jobs import ParseError

AVANTI = re.compile(r"^https://[a-z0-9-]+\.myavanti\.ca/careers/Job/Details/([A-Za-z0-9-]+)/?$")


def _t(el):
    return " ".join(el.get_text(" ").split()) if el else ""


def parse_date(s):
    """'Dec 21, 2026 11:59 PM' -> '2026-12-21'."""
    m = re.search(r"([A-Z][a-z]{2})[a-z]*\.? (\d{1,2}), (\d{4})", s or "")
    if not m:
        return None
    try:
        return datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%b %d %Y").date().isoformat()
    except ValueError:
        return None


def parse_listing(html: str, page_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    rows, seen, tables = [], set(), 0
    for table in soup.find_all("table"):
        head = [_t(td).lower() for td in (table.find("tr") or soup.new_tag("tr")).find_all(["td", "th"])]
        if not head or "job title" not in head[0]:
            continue
        tables += 1
        col = {name: i for i, name in enumerate(head)}
        for tr in table.find_all("tr")[1:]:
            cells = tr.find_all(["td", "th"])
            a = cells[0].find("a", href=True) if cells else None
            m = AVANTI.match((a["href"] if a else "").strip())
            if not m:
                continue
            url = canonical(a["href"].strip())
            if url in seen:
                continue
            seen.add(url)
            get = lambda name: _t(cells[col[name]]) if name in col and col[name] < len(cells) else ""   # noqa: E731
            place, closing = get("location"), get("closing date")
            text = "\n".join(x for x in (
                _t(a),
                f"Department / location: {place}" if place else "",
                f"Closing date: {closing}" if closing else "",
                "The full posting and the application are on the employer's job board (link above).") if x)
            rows.append({"url": url, "job_id": m.group(1), "title": _t(a), "location": None, "department": place or None,
                         "closing_date": parse_date(closing), "closing_text": closing or None, "text": text})
    if not tables:
        raise ParseError("the jobs table (Job title / Location / Closing date) was not found: the page may have changed")
    return rows


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0):
    from ..run import RunResult
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay)
    try:
        page = get(source["url"], expect="html")
        rows = parse_listing(page.body.decode("utf-8", errors="replace"), page.final_url or source["url"])
    except FetchError as e:
        return RunResult("fetch_failed", f"{e}. Saved postings were kept unchanged.")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, rows, listing_sha=page.sha256, complete=True, limit=limit,
                            note="" if rows else f"{source['company']} has no open jobs right now.")
