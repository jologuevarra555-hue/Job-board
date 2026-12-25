"""Employers whose job site is HRSmart, now Deltek Talent Management (<employer>.hua.hrsmart.com, or ...mua.hrdepartment.com): York Region,
Whitehorse, the BC Public Service, Royal Victoria Regional Health Centre (Barrie). Written from their real pages of 2026-12-25. The sites' robots.txt allows nobody, so
only employers with "read_anyway" (the owner's yes, pipeline/anyway.py) can be read.

 * the list, /hr/ats/JobSearch/viewAll: a plain table, up to 100 jobs a page here. Its columns differ from one employer to the next and are
   found by their names; "1 - 25 of 37" says how many jobs there are;
 * one job, /hr/ats/Posting/view/<number>: pairs of a label and a value, one of them the description.
sources.json gives "url" (the list) and, optional, "title_prefix": a pattern cut from the start of titles (BC: "ADMN O 18R - "). Nothing is signed in to. No HTTP happens in the parse functions."""
import re
import time
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..locations import CITIES, key
from ..urls import canonical
from . import listed_jobs
from .listed_jobs import ParseError

SIZE = 100
JOB = re.compile(r"/hr/ats/Posting/view/(\d+)")
COLUMNS = {"job title": "title", "title": "title", "location": "location", "department": "department", "organizational unit": "department",
           "program & department": "department", "job category": "category", "category": "category", "status": "employment_status",
           "job type": "employment_status", "full / part time": "employment_status", "date opened": "posted_date", "date posted": "posted_date",
           "close date": "closing_date", "closing date": "closing_date", "date closed": "closing_date"}
STATUS = re.compile(r"(?i)status(?: of position)?|job type|employment (?:type|status)|full ?/ ?part.?time|position type")
PAY = re.compile(r"(?i)\b(?:salary|wage|pay|rate|range|remuneration|compensation)\b")
LEFT = re.compile(r"(?i)requisition (?:id|number)|openings? remaining|recruiter|hiring manager|contact|posted by")


def _words(tag) -> str:
    return " ".join(tag.get_text(" ").split()) if tag else ""


def page_address(url: str, page: int) -> str:
    return f"{url.rstrip('/')}/jobSearchPaginationExternal_pageSize:{SIZE}/jobSearchPaginationExternal_page:{page}"


def _day(text: str):
    """"August 25, 2026" or, on some of these sites, 12/22/2026: the month first, as this American system writes it."""
    for shape in ("%B %d, %Y", "%b %d, %Y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, shape).date().isoformat()
        except ValueError:
            pass
    return None


def _town(name: str, province: str) -> str:
    """"Youth Centre - Newmarket" and "Multiple Community Newmarket" -> "Newmarket": the last words that are a town of that province."""
    words = re.sub(r"^CA ", "", name.strip(" -")).split()
    for i in range(len(words)):
        if province in CITIES.get(key(" ".join(words[i:])), {}):
            return " ".join(words[i:]).strip(" -")
    return " ".join(words)


def _place(text: str):
    """"145 Harry Walker Parkway, - Newmarket, ON L3Y 7B3 CA (Primary) Hybrid" -> "Newmarket, ON"."""
    towns = re.findall(r"([^,\d()]+), ([A-Z]{2})\b(?=,? (?:CA\b|[A-Z]\d[A-Z]))", text or "")
    names = dict.fromkeys(f"{_town(town, province)}, {province}" for town, province in towns)
    some = [n for n in names if not n.startswith("Multiple Locations")]                    # BC: "Multiple Locations, BC CA (Primary)"
    return "; ".join(some or [n.rpartition(", ")[2] for n in names]) or None


def parse_list(html: str, base: str) -> tuple:
    """(rows, how many jobs there are in all)"""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("#jobSearchResultsGrid_table")
    if table is None:
        raise ParseError("the job list was not found: the site layout may have changed")
    names = [COLUMNS.get(_words(th).lower().rstrip(":")) for th in table.select("th")]
    rows = {}
    for tr in table.select("tr"):
        link = tr.find("a", href=JOB)
        if not link:
            continue
        url = canonical(urljoin(base, link["href"]))
        row = {"url": url, "job_id": JOB.search(url)[1], "title": _words(link)}
        for name, td in zip(names, tr.find_all("td")):
            value = _words(td)
            if not name or not value or name == "title":
                continue
            if name == "closing_date":
                row["closing_text"] = value
            row[name] = _day(value) if name.endswith("_date") else _place(value) if name == "location" else value
        rows[url] = row
    said = re.search(r"\b\d+ - \d+ of (\d+)\b", _words(soup))
    if not said and rows:
        raise ParseError("the list does not say how many jobs there are: the site layout may have changed")
    return list(rows.values()), int(said[1]) if said else 0


def parse_job(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    job, lines, long = {}, [], []
    for label in soup.select(".job-detail-label"):
        value = label.find_next_sibling(class_="job-detail-input")
        name, text = _words(label).rstrip(": "), html_to_text(str(value)).strip() if value else ""
        if not name or not text or LEFT.search(name):
            continue
        if len(text) > 200:
            long.append(f"{name.removesuffix(' (E)')}\n{text}")
            continue
        text = " ".join(text.split())
        if value.get("id") == "job_details_ats_requisition_title":
            continue
        if value.get("id") == "job_details_hua_location_id" or name.lower() == "location":
            job["location"] = _place(text)
        if STATUS.fullmatch(name):
            job.setdefault("employment_status", text)
        lines.append(f"{name}: {text.replace(' -> ', ', ')}")
    text = "\n\n".join(filter(None, ("\n".join(lines), *long)))
    if len(text) < 200:
        raise ParseError("the job's text was not found in the page: it may have just closed, or the site layout changed")
    pay = [x.partition(": ") for x in lines if PAY.search(x.partition(": ")[0])]
    amount = next((v for _, _, v in pay if "$" in v), None)
    if amount:
        unit = next((v for _, _, v in pay if re.fullmatch(r"(?i)(?:per|an?) (?:hour|year|month|week|annum)|hourly|annual(?:ly)?|yearly", v)), "")
        top = re.findall(r"\$ ?([\d,]+(?:\.\d+)?)", amount)
        if not unit and not re.search(r"[A-Za-z]", amount) and top and float(top[-1].replace(",", "")) < 200:
            unit = "an hour"                       # Whitehorse: "$45.65 - $53.71" and no word about it
        job["salary_text"] = f"{amount} {unit.lower()}".strip()
    found, _ = extract_fields(text)
    for k in ("closing_date", "closing_date_text", "salary_text"):
        if found.get(k):
            job.setdefault(k, found[k])
    return {**job, "text": text[:listed_jobs.MAX_CHARS]}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, delay=1.0, limit=None):
    from ..run import RunResult      # imported here to avoid a circular import
    kept = "Saved postings were kept unchanged."
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, 2.0, float(source.get("crawl_delay", 0))))
    rows, total, page, sha = {}, None, 1, None
    try:
        while total is None or len(rows) < total:
            got = get(page_address(source["url"], page), expect="html")
            found, total = parse_list(got.body.decode("utf-8", errors="replace"), source["url"])
            sha, before = sha or got.sha256, len(rows)
            rows.update({r["url"]: {**r, "title": re.sub(f"^(?:{source['title_prefix']})", "", r["title"]) if source.get("title_prefix") else r["title"]}
                         for r in found})
            if len(rows) == before:
                break
            page += 1
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. {kept}")
    if not rows:
        return RunResult("no_postings_found", f"The list shows no jobs. Not treating that as 'all closed'. {kept}")
    return listed_jobs.save(source, out_root, list(rows.values()), listing_sha=sha, limit=limit, complete=len(rows) >= total,
                            read=lambda r: parse_job(get(r["url"], expect="html").body.decode("utf-8", errors="replace")))
