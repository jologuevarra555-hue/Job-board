"""UKG (UltiPro) job pages of employers whose OWN website lists its jobs with a link to each one: the District Municipality of
Muskoka. Written from its real pages of 2026-12-22.

UKG's robots.txt allows the job pages (/<company>/JobBoard/<board>/OpportunityDetail?opportunityId=<id>) but forbids
JobBoardView, the service that fills in the board's list. So an employer that only links to its board cannot be read, and this
reader never opens a board: the list is the employer's own page.
 * the list: "url" in sources.json, on the employer's website: every link to a UKG job page, with the job's title;
 * one job: the page holds the whole posting as data (CandidateOpportunityDetail): title, text, place, pay, posted date. The
   supervisor's name in that data is not read.
Jobs outside Canada are left off. robots.txt is honoured for both sites. No HTTP happens in the parse functions."""
import json
import re
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import canonical
from . import listed_jobs
from .listed_jobs import ParseError

JOB = re.compile(r"^https://recruiting\d*\.ultipro\.(?:ca|com)/\w+/JobBoard/[0-9a-f-]{36}/OpportunityDetail\?opportunityId=([0-9a-f-]{36})$", re.I)
DATA = re.compile(r"new US\.Opportunity\.CandidateOpportunityDetail\(")


def parse_listing(html: str, base_url: str) -> list:
    soup, rows = BeautifulSoup(html, "html.parser"), {}
    if len(soup.get_text(" ", strip=True)) < 200:
        named = " ".join(soup.title.get_text(" ").split())[:80] if soup.title else ""
        raise ParseError(f'the careers page has no text (its title: "{named}"): a robot check, or the site changed')
    for a in soup.find_all("a", href=True):
        url = canonical(urljoin(base_url, a["href"].strip()))
        m = JOB.match(url)
        if m:
            card = a.find_parent("article")                  # YW Calgary: a card with the title, and a link "Learn More"
            head = card and card.find(["h2", "h3", "h4", "h5", "h6"])
            title = " ".join((head or a).get_text(" ").split())
            row = rows.setdefault(url, {"url": url, "job_id": m[1], "title": title})
            row["title"] = max(row["title"], title, key=len)
    return [r for r in rows.values() if r["title"]]


def _pay(d):
    low, high = ((d.get("PayRange") or {}).get(k) for k in ("PayRangeMinimum", "PayRangeMaximum"))
    try:
        low, high = float(low or 0), float(high or 0)
    except ValueError:
        return None
    if not d.get("PayRangeVisible") or not (low or high):
        return None
    amounts = " - ".join(f"${v:,.2f}" for v in dict.fromkeys(v for v in (low, high) if v))
    return f"{amounts} per {'hour' if max(low, high) < 300 else 'year'}"


def parse_job(html: str) -> dict:
    m = DATA.search(html)
    if not m:
        raise ParseError("the page carries no job: it may have been taken down, or the site changed")
    try:
        d, _ = json.JSONDecoder().raw_decode(html, m.end())
    except ValueError as e:
        raise ParseError("the job's data could not be read: the site layout may have changed") from e
    places, countries = [], set()
    for x in d.get("Locations") or []:
        where = x.get("Address") or {}
        country = (where.get("Country") or {}).get("Code") or "CAN"
        countries.add(country)
        if country == "CAN" and where.get("City"):
            places.append(", ".join(filter(None, (where["City"], (where.get("State") or {}).get("Code")))))
    if countries and "CAN" not in countries:
        raise listed_jobs.Elsewhere(sorted(countries))
    text = html_to_text(d.get("Description") or "").strip()
    found, _ = extract_fields(text)
    return {"title": d.get("Title"), "text": text, "location": "; ".join(dict.fromkeys(places)) or None,
            "category": d.get("JobCategoryName"), "posted_date": (d.get("PostedDate") or "")[:10] or None,
            "employment_status": found.get("employment_status") or {True: "Full time", False: "Part time"}.get(d.get("FullTime")),
            "salary_text": _pay(d) or found.get("salary_text"), "closing_date": found.get("closing_date"),
            "closing_date_text": found.get("closing_date_text")}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        page = get(source["url"], expect="html")
        rows = parse_listing(page.body.decode("utf-8", errors="replace"), source["url"])
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The careers page shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    return listed_jobs.save_in_countries(
        source, out_root, rows, wanted=["Canada"], listing_sha=page.sha256, limit=limit, parse_errors=(ParseError,),
        read=lambda row: parse_job(get(row["url"], expect="html").body.decode("utf-8", errors="replace")))
