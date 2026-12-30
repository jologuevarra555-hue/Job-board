"""Employers whose job site is the "offerlist" system (jobs.cfm?offerlist, job pages with ?offerId=<number>): Surrey Police Service and the
Société québécoise des infrastructures (SQI) and WorkSafeBC, checked against their real pages on 2026-12-25. The sites refuse automatic readers, so they
are read only with "read_anyway" (the owner's yes, pipeline/anyway.py).

 * the list ("url" in sources.json) links every job; the links hold a long code that changes at every visit, so only the job's number
   ("offerid=564") is taken from them, and the heading's own count ("10 Job Requisitions") is compared when there is one;
 * one job: "job_url" in sources.json with {id}, the address the page itself calls its lasting one. Its facts stand in a list
   (#divDrawJobPostingHeader: place, unit, reference number, last day) and its text in #reJobPostingDescriptionContent.
York University and the City of Coquitlam have the same system (checked 2026-12-30). York's list shows 50 jobs; the link behind its own "More
results" gives the rest.
"day_first": true when the last day is written 05/01/2027 for January 5 (SQI); without it the month comes first (Surrey: 01-15-2027).
"towns": see _town.
Nothing is signed in to or filled in. No HTTP happens in the parse functions."""
import re
import time
from datetime import date
from html import unescape
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

NUMBER = re.compile(r"[?&]offerid=(\d+)", re.I)


def _words(tag) -> str:
    return " ".join(tag.get_text(" ").split()) if tag else ""


def more_link(html: str) -> str:
    """The page's own "More results" link, up to its page number (York University shows 50 jobs at a time); "" when it has none."""
    m = re.search(r'myUrl="(\?[^"]+pagenumber=)"', html)
    return unescape(m[1]) if m and "loadMoreJob" in html else ""


def total(html: str) -> int:
    """How many jobs the page itself says there are (York); 0 when it does not say."""
    field = BeautifulSoup(html, "html.parser").select_one("input#hidNbJob")
    value = (field.get("value") or "") if field else ""
    return int(value) if value.isdigit() else 0


def parse_list(html: str, job_url: str, more=False) -> tuple:
    """(rows, whether the list is whole). `more`: what "More results" sends, table lines without the page around them."""
    soup = BeautifulSoup(html, "html.parser")
    box = soup if more else soup.select_one("#CTG_JOB_RESULT, #CTG_JOB_LIST, #joblistresult")
    if box is None:
        raise ParseError("the job list was not found: the site layout may have changed")
    rows = {}
    for a in box.find_all("a", href=NUMBER):
        number, title = NUMBER.search(a["href"])[1], _words(a)
        if title and (number not in rows or re.fullmatch(r"(?:[A-Z\d]+-)?\d+", rows[number]["title"])):      # Revenu Québec links "115E-26000489" before the title, York "115097"
            first = _words(a.find_parent("tr").find("td")) if a.find_parent("tr") else ""
            last = {"closing_date": first, "closing_text": first} if re.fullmatch(r"\d{4}-\d\d-\d\d", first) else {}      # its first column
            rows[number] = {"url": job_url.format(id=number), "job_id": number, "title": title, **last}
    said = re.match(r"(\d+)\b", _words(box.select_one(".listheader")))
    return list(rows.values()), (int(said[1]) if said else total(html)) <= len(rows)


def _day(text, day_first):
    m = re.fullmatch(r"(\d\d?)[-/](\d\d?)[-/](\d{4})", text or "")
    try:
        return date(int(m[3]), int(m[2 if day_first else 1]), int(m[1 if day_first else 2])).isoformat() if m else None
    except ValueError:
        return None


def _town(place, towns):
    """An employer of one town names its buildings ("City Hall Annex"): `towns` in sources.json has the few that stand in another
    town ({"Markham Campus": "Markham, ON"}); for all others the employer's default_location is used."""
    return next((town for name, town in towns.items() if name in (place or "")), None)


def _place(text):
    """"Canada / - 03 - Capitale-Nationale - 06 - Montréal" names regions with their numbers: "Capitale-Nationale; Montréal"."""
    rest = re.sub(r"^Canada\s*/?\s*", "", text or "")
    parts = re.split(r"(?:^|\s)-?\s*\d\d ?- ?", rest) if re.search(r"\b\d\d ?- ?", rest) else rest.split(" / ")
    names = [p.strip(" -/") for p in parts if p.strip(" -/")]
    return "QC" if len(names) > 5 else "; ".join(names) or None          # Revenu Québec names all 17 regions for a job anywhere in Quebec


def parse_job(html: str, day_first=False) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    body = soup.select_one("#reJobPostingDescriptionContent")
    text = html_to_text(re.sub(r"\s*\n\s*", " ", str(body))).strip() if body else ""        # a line break in the code is no new line
    if len(text) < 100:
        raise ParseError("the job's text was not found in the page: it may have just closed, or the site layout changed")
    facts, lines = {}, []
    for li in soup.select("#divDrawJobPostingHeader li"):
        label, value = _words(li.find("label")), _words((li.find_all("div") or [None])[-1])
        if label and value and value != label:
            facts[(li.get("id") or "").removeprefix("djph")] = value
            if li.get("id") not in ("djphJOB_TITLE", "djphEXT_END_DATE"):
                lines.append(f"{label}: {value}")
    found, _ = extract_fields(text)
    closes = facts.get("EXT_END_DATE") or (re.search(r"\bto (\S+)$", facts.get("AFF_EXT", "")) or ["", None])[1]     # "From 12/04/2026 to 12/31/2026"
    pay = facts.get("RJP_DIREXE", "")
    job = {"text": ("\n".join(lines) + "\n\n" + text).strip()[:listed_jobs.MAX_CHARS], "location": _place(facts.get("REGION")),
           "department": facts.get("ENTREPRISE_NAME"), "salary_text": re.sub(r"/hourly$", "/hour", pay) if "$" in pay else found.get("salary_text"),
           "employment_status": facts.get("CONTRACT_TYPE"),
           "closing_date": _day(closes, day_first) or found.get("closing_date"), "closing_date_text": closes or found.get("closing_date_text")}
    return job


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, delay=1.0, limit=None):
    from ..run import RunResult      # imported here to avoid a circular import
    kept = "Saved postings were kept unchanged."
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, 2.0, float(source.get("crawl_delay", 0))))
    try:
        got = get(source["url"], expect="html")
        first = got.body.decode("utf-8", errors="replace")
        rows, whole = parse_list(first, source["job_url"])
        link, note = more_link(first), ""
        for n in range(2, 41) if link and not whole else ():
            try:
                page = get(urljoin(source["url"], f"{link}{n}"), expect="html").body.decode("utf-8", errors="replace")
            except FetchError as e:                                          # the jobs read so far are kept; none is called closed
                note = f"Page {n} of the list could not be read ({e})."
                break
            known = {r["url"] for r in rows}
            new = [r for r in parse_list(page, source["job_url"], more=True)[0] if r["url"] not in known]
            rows += new
            whole = 0 < total(first) <= len(rows)
            if whole or not new:
                break
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. {kept}")
    if not rows:
        return RunResult("no_postings_found", f"The list shows no jobs. Not treating that as 'all closed'. {kept}")

    def read(row):
        job = parse_job(get(row["url"], expect="html").body.decode("utf-8", errors="replace"), bool(source.get("day_first")))
        return dict(job, location=_town(job["location"], source["towns"])) if "towns" in source else job
    return listed_jobs.save(source, out_root, rows, listing_sha=got.sha256, limit=limit, complete=whole, read=read, note=note)
