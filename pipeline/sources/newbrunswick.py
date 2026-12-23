"""Government of New Brunswick (https://www.ere.gnb.ca/competition.aspx, "Open Competitions"), checked against the real page of
2026-12-22. The site has no robots.txt (HTTP 404), so nothing is forbidden.

One plain table (dgCompetition) lists every open competition: title, competition number, department code, place, closing date.
A posting opens only when its title is pressed in the list, which sends the page's form back; the owner allowed that for this site on
2026-12-23 (browser.press_title). The opened posting names its own address ("competition.aspx?compno=26185&lang=E"): it is saved, so
each job is pressed once, read as an ordinary page after that, and visitors get that link. A job's key is the list's address and its
competition number.
The government is moving to a new Career Portal, an entry of its own; "portal" in sources.json names it. A job with a number of the
portal ("18163"; the others look like "R76-2026-27-39") only leads there when pressed, so it is left to that entry. Five of them were not
on the portal any more on 2026-12-23, neither listed nor under their number: closed, and still on the old list.
Never requested: CompetitionStatus.aspx (closed competitions back to 2015) and the sign-in pages.
The department codes ("DTI") are left out: the page that explained them is gone (HTTP 404). No HTTP happens in the parse functions."""
import json
import re
import time
from contextlib import ExitStack
from pathlib import Path

from bs4 import BeautifulSoup

from .. import browser
from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..storage import read_json
from . import listed_jobs
from .listed_jobs import ParseError

TABLE = "table#dgCompetition"
PORTAL_NUMBER = re.compile(r"\d+")
OWN_ADDRESS = re.compile(r"https://www\.ere\.gnb\.ca/competition\.aspx\?compno=\d+&lang=E")
COLUMNS = {"title": "competition title", "number": "competition no.", "place": "location", "closing": "closing date"}
# "Fredericton Bus Repair Facility", "Robinsonville Division": the town is what stands before these words
WORKPLACE = re.compile(r"\s+(?:(?:heavy|bus)\s+)?(?:repair facility|division|district)$", re.I)
ANYWHERE = re.compile(r"\b(?:various|multiple|flexible)\b|^(?:new brunswick|nb)$", re.I)


def _t(el):
    return " ".join(el.get_text(" ").split())


def place(written: str) -> str:
    """'Tide Head Repair Facility' -> 'Tide Head, NB'. "Various locations" names no town: the province is all that is known."""
    if not written or ANYWHERE.search(written):
        return "New Brunswick"
    return f"{WORKPLACE.sub('', written)}, NB"


def parse_list(html: str, url: str) -> list:
    table = BeautifulSoup(html, "html.parser").select_one(TABLE)
    lines = [[_t(c) for c in tr.find_all(["td", "th"], recursive=False)] for tr in table.find_all("tr")] if table else []
    heads = [h.lower() for h in lines[0]] if lines else []
    if not all(name in heads for name in COLUMNS.values()):
        raise ParseError("the table of open competitions was not found: the site layout may have changed")
    at = {k: heads.index(name) for k, name in COLUMNS.items()}
    rows, used = [], set()
    for cells in lines[1:]:
        if len(cells) != len(heads):
            continue                                      # the table's own page numbers, should it ever have them
        title, number, where, closing = (cells[at[k]] for k in COLUMNS)
        if not title:
            continue
        said = number if re.search(r"\d", number) else ""                      # "N/A"
        key = base = re.sub(r"[^a-z0-9]+", "-", (said or title).lower()).strip("-")
        n = 1
        while key in used:
            n += 1
            key = f"{base}-{n}"
        used.add(key)
        same = sum(r["written"] == (title, number) for r in rows)
        rows.append({"url": f"{url}#{key}", "posting_url": url, "written": (title, number), "nth": same + 1, "job_id": said or None, "title": title, "location": place(where),
                     "closing_text": closing or None,
                     "closing_date": extract_fields(f"Closing date: {closing}")[0]["closing_date"] if closing else None})
    return rows


def title_of(row) -> str:
    """The CSS selector of a row's title: found by its words and number, because the list may have changed since it was read."""
    title, number = (json.dumps(x, ensure_ascii=False) for x in row["written"])
    return f":nth-match({TABLE} tr:has(td:text-is({number})) a:text-is({title}), {row['nth']})"


def parse_job(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    said, link = soup.select_one("#lblCompDetail"), soup.select_one("a#hlDirect")
    if said is None or link is None:
        raise ParseError("the posting was not found on its page: it may have just closed")
    if said.select_one("a#aManual"):
        raise ParseError("the posting says it has moved to the new Career Portal")
    address = link.get("href") or ""
    return {"text": html_to_text(str(said)) or None, "application_url": address if OWN_ADDRESS.fullmatch(address) else None}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0, visit=None):
    from ..run import RunResult      # imported here to avoid a circular import
    get, raw = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay), Path(out_root) / "raw"
    try:
        got = get(source["url"], expect="html")
        rows = parse_list(got.body.decode("utf-8", errors="replace"), source["url"])
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The list of open competitions was empty. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    def saved(entry):
        return (read_json(raw / entry / "postings.json", default=None) or {}).get("postings", []) if entry else []
    portal = {p.get("source_job_id") for p in saved(source.get("portal")) if p.get("listed_now")}
    moved = {r["job_id"] for r in rows if portal and PORTAL_NUMBER.fullmatch(r["job_id"] or "")}      # an unread portal hides nothing
    known = {p["canonical_url"]: p["application_url"] for p in saved(source["id"]) if OWN_ADDRESS.fullmatch(p.get("application_url") or "")}
    here = [dict(r, posting_url=known.get(r["url"], r["posting_url"])) for r in rows if r["job_id"] not in moved]
    note = (f"{len(moved)} more belong to the new Career Portal ({source['portal']}); {len(moved - portal)} of them are closed there."
            if moved else "")

    with ExitStack() as stack:                                # one browser visit for all jobs, started by the first that needs it
        opened = []

        def read(row):
            if row["url"] in known:
                return parse_job(get(known[row["url"]], expect="html").body.decode("utf-8", errors="replace"))
            if not opened:
                opened.append(stack.enter_context((visit or browser.visit)()))
            _, parts = opened[0].press_title(source["url"], title_of(row), rows=TABLE, settle_ms=1000)
            return parse_job(parts[0])
        return listed_jobs.save(source, out_root, here, read=read, listing_sha=got.sha256, limit=limit, note=note)
