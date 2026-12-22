"""Cadient Talent careers sites (cta.cadienttalent.com): Costco Canada. Checked against the real pages on 2026-12-22
(tests/fixtures/cadient_*.html). The site has no robots.txt (404).

How Costco hires: its site does not list openings one by one. It lists each position (Baker, Cashier Assistant, ...) with every
warehouse that takes applications for it, and says so itself: "these opportunities are to apply for a pool of candidates for
hiring needs Costco may have in the next 90 days". So the board shows one posting per position, with all its towns, "(candidate
pool)" in its title and Costco's own sentence as the first line of the text: nobody should take it for a dated opening in one
town. "*ANY POSITION" (138 warehouses) is not a position and is left out.
 * the list: index.jsp?seq=allOpenJobs&applicationName=<name>&locale=en_US&allOpenJobs=true, one link per position;
 * one position: index.jsp?POSTING_ID=<number>&locale=en_US&SEQ=positionDetails&applicationName=<name>: towns and text.
sources.json gives "application" (the site's name for the employer's list). No HTTP happens in the parse functions."""
import re
import time
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import canonical
from . import listed_jobs
from .listed_jobs import ParseError

SITE = "https://cta.cadienttalent.com/index.jsp"
POOL = re.compile(r"(these opportunities are to apply for a pool of candidates[^.]*\.)", re.I)
PROVINCES = {"alberta": "AB", "british columbia": "BC", "manitoba": "MB", "new brunswick": "NB", "newfoundland and labrador": "NL",
             "nova scotia": "NS", "ontario": "ON", "prince edward island": "PE", "quebec": "QC", "québec": "QC", "saskatchewan": "SK",
             "northwest territories": "NT", "nunavut": "NU", "yukon": "YT"}
# Costco's own names for its warehouses, where they are not a town's name
TOWNS = {"e. gwillimbury": "East Gwillimbury", "e. windsor": "Windsor", "nw toronto": "Toronto", "north oshawa": "Oshawa",
         "north london": "London", "south london": "London", "gloucester new": "Gloucester", "sherbrooke - ancien": "Sherbrooke",
         "trois-rivières o.": "Trois-Rivières", "sherwood": "Sherwood Park", "thorncliffe park (toronto)": "Toronto",
         "st-catharines": "St. Catharines", "sainte-foy": "Québec", "anjou": "Montréal"}
SMALL = {"de", "du", "la", "le", "les", "des", "sur", "of", "and"}


def _s(el):
    return " ".join(el.get_text(" ").split()) if el is not None else ""


def town(text: str) -> "tuple | None":
    """"ST. JOHN'S, Newfoundland and Labrador" -> ("NL", "St. John's")"""
    name, _, region = " ".join(text.split()).rpartition(",")
    code = PROVINCES.get(region.strip().casefold())
    if not code or not name.strip():
        return None
    name = name.strip()
    known = TOWNS.get(name.casefold()) or TOWNS.get(re.sub(r"\s*\([^)]*\)$", "", name).casefold())
    name = known or re.sub(r"\s*\([^)]*\)$", "", name)
    if name.isupper():
        name = " ".join(w.lower() if w.lower() in SMALL and i else "-".join(
            p.lower() if p.lower() in SMALL and k else p.capitalize() for k, p in enumerate(w.split("-")))
            for i, w in enumerate(name.split()))
    return code, name


def parse_list(html: str, application: str) -> list:
    soup, rows = BeautifulSoup(html, "html.parser"), {}
    note = POOL.search(_s(soup))
    for a in soup.select('a[href*="POSTING_ID="]'):
        q = {k.lower(): v[0] for k, v in parse_qs(urlsplit(a["href"]).query).items()}
        title = _s(a.select_one("h6")) or _s(a)
        if q.get("seq") != "positionDetails" or not q.get("posting_id", "").isdigit() or not title:
            continue
        if re.sub(r"\W+", " ", title).strip().casefold() == "any position":
            continue
        jid = q["posting_id"]
        rows[jid] = {"url": canonical(f"{SITE}?POSTING_ID={jid}&locale=en_US&SEQ=positionDetails&applicationName={application}"),
                     "job_id": jid, "title": title + (" (candidate pool)" if note else ""), "position": title,
                     "note": note.group(1) if note else None}
    if not rows:
        raise ParseError("the page lists no positions: the site may have changed")
    return list(rows.values())


def parse_job(html: str, row: dict) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    if row["position"].casefold() not in (_s(h).casefold() for h in soup.select("h1")):
        raise ParseError("the page is not the position's page: it may have been taken down")
    body = soup.select_one("#jobDetails .formattedContent") or soup.select_one(".formattedContent")
    text = html_to_text(str(body)) if body is not None else ""
    if not text:
        raise ParseError("the position's page has no description: the site may have changed")
    places = sorted({t for t in (town(_s(x)) for x in soup.select(".job-locations-container .location-item")) if t})
    if not places:
        raise ParseError("the position's page names no places: the site may have changed")
    said = f"Costco says: {row['note'][0].upper()}{row['note'][1:]}\n" if row.get("note") else ""
    return {"title": row["title"], "location": "; ".join(f"{name}, {code}" for code, name in places), "text": said + text}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        got = get(f"{SITE}?seq=allOpenJobs&applicationName={source['application']}&locale=en_US&allOpenJobs=true", expect="html")
        rows = parse_list(got.body.decode("utf-8", errors="replace"), source["application"])
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, rows, listing_sha=got.sha256, limit=limit, parse_errors=(ParseError,),
                            read=lambda row: parse_job(get(row["url"], expect="html").body.decode("utf-8", errors="replace"), row))
