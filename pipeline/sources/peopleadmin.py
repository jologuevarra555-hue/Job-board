"""Employers whose job site is PeopleAdmin (<name>.peopleadmin.ca, or their own name such as urcareers.uregina.ca): the universities of
Lethbridge and Regina, Dalhousie and the City of Kelowna. Written from the real pages of 2026-12-30. The sites' robots.txt forbids the job
list, so they are read only with "read_anyway" (the owner's rule, pipeline/anyway.py).

 * the list, /postings/search?page=<n>: a div.job-item per job, 30 a page; "next" links lead on while there are more. The list's columns
   have no names and differ per employer, so only the title and the address are taken from it;
 * one job, /postings/<number>: tables of a label (th) and a value (td).
sources.json gives "url" (the list). Nothing is signed in to. No HTTP happens in the parse functions."""
import re
import time
from datetime import datetime
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..locations import CITIES, key
from ..urls import canonical
from . import listed_jobs
from .listed_jobs import ParseError

JOB = re.compile(r"/postings/(\d+)$")
MOST_PAGES = 40
CLOSES = re.compile(r"(?i)(?:job |posting |competition )?(?:clos(?:e|es|ing)(?: date)?|deadline)(?: date)?|application deadline")
OPENS = re.compile(r"(?i)(?:job |posting )?(?:open(?:ing)?|posted|posting) date|date posted")
PAY = re.compile(r"(?i)\b(?:salary|pay|wage|hourly rate|compensation)\b")
STATUS = re.compile(r"(?i)(?:employment|appointment|position|job) (?:type|status)|full[- ]time ?/ ?part[- ]time")
PLACE = re.compile(r"(?i)(?:work |job |position )?(?:location|campus|city)")
LEFT = re.compile(r"(?i)job title|position title|posting title|quick ?link.*|.*\bcontact\b.*")


def _words(tag) -> str:
    return " ".join(tag.get_text(" ").split()) if tag else ""


def _day(text: str):
    for shape in ("%m/%d/%Y", "%Y-%m-%d", "%B %d, %Y", "%b %d, %Y"):        # the month first, as this American system writes it
        try:
            return datetime.strptime(text, shape).date().isoformat()
        except ValueError:
            pass
    return None


def _place(text: str, province: str):
    """"Calgary" on a university's page -> "Calgary, AB"; "Truro, NS" stays; anything that names no town of the province is left out."""
    town = re.split(r"[,;(]", text)[0].strip()
    name = CITIES.get(key(town), {}).get(province) if town else None
    return f"{name}, {province}" if name else None


def parse_list(html: str, base: str) -> tuple:
    """(rows, the number of the next page or None)"""
    soup = BeautifulSoup(html, "html.parser")
    if soup.select_one("#postings_search, #search_results, .job-item") is None:
        raise ParseError("the job list was not found: the site layout may have changed")
    rows = {}
    for item in soup.select(".job-item"):
        link = next((a for a in item.find_all("a", href=JOB) if _words(a)), None)
        if link:
            url = canonical(urljoin(base, link["href"]))
            rows[url] = {"url": url, "job_id": JOB.search(url)[1], "title": item.get("data-posting-title") or _words(link)}
    if soup.select(".job-item") and not rows:
        raise ParseError("the jobs in the list have no address: the site layout may have changed")
    here = int((parse_qs(urlsplit(base).query).get("page") or ["1"])[0])
    pages = {int(n) for a in soup.find_all("a", href=True) if "/postings/search" in a["href"] for n in parse_qs(urlsplit(a["href"]).query).get("page", []) if n.isdigit()}
    return list(rows.values()), here + 1 if here + 1 in pages else None


def parse_job(html: str, province: str = "") -> dict:
    soup = BeautifulSoup(html, "html.parser")
    job, lines, long = {}, [], []
    for row in soup.select("table tr"):
        label, value = row.find("th"), row.find("td")
        name, text = _words(label).rstrip(": "), html_to_text(str(value)).strip() if value else ""
        if not name or not text or LEFT.fullmatch(name):
            continue
        line = " ".join(text.split())
        if CLOSES.fullmatch(name):
            job.setdefault("closing_date_text", line)
            job.setdefault("closing_date", _day(line))
        elif OPENS.fullmatch(name):
            job.setdefault("posted_date", _day(line))
        elif PAY.search(name) and "$" in line and len(line) < 160:
            job.setdefault("salary_text", line)
        elif STATUS.fullmatch(name) and len(line) < 80:
            job.setdefault("employment_status", line)
        elif PLACE.fullmatch(name) and len(line) < 80:
            job.setdefault("location", _place(line, province))
        if len(text) > 200:
            long.append(f"{name}\n{text}")
        else:
            lines.append(f"{name}: {line}")
    text = "\n\n".join(filter(None, ("\n".join(lines), *long)))
    if len(text) < 200:
        raise ParseError("the job's text was not found in the page: it may have just closed, or the site layout changed")
    found, _ = extract_fields(text)
    for k in ("closing_date", "closing_date_text", "salary_text"):
        if found.get(k) and not job.get(k):
            job[k] = found[k]
    return {**job, "text": text[:listed_jobs.MAX_CHARS]}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, delay=1.0, limit=None):
    from ..run import RunResult      # imported here to avoid a circular import
    kept = "Saved postings were kept unchanged."
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, 2.0, float(source.get("crawl_delay", 0))))
    province = (source.get("default_location") or "").rpartition(", ")[2]
    rows, page, sha = {}, 1, None
    try:
        while page and page <= MOST_PAGES:
            address = f"{source['url']}?page={page}"
            got = get(address, expect="html")
            found, following = parse_list(got.body.decode("utf-8", errors="replace"), address)
            sha, before = sha or got.sha256, len(rows)
            rows.update({r["url"]: r for r in found})
            if len(rows) == before:
                break
            page = following
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. {kept}")
    if not rows:
        return RunResult("no_postings_found", f"The list shows no jobs. Not treating that as 'all closed'. {kept}")
    return listed_jobs.save(source, out_root, list(rows.values()), listing_sha=sha, limit=limit, complete=not page,
                            read=lambda r: parse_job(get(r["url"], expect="html").body.decode("utf-8", errors="replace"), province))
