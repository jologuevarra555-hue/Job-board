"""Alberta Health Services (https://careers.albertahealthservices.ca/jobs/search/152196086). Checked against the real
pages on 2026-12-14 (tests/fixtures/ahs_*).

The careers site is plain HTML, ten jobs to a page: the search address in sources.json is page 1, and <search>/page2,
<search>/page3, ... follow until a page has no jobs or the total the site states ("1160 results") is reached. Each job row
has the title link (/jobs/<title-slug>-<number>), the location ("North Zone, Mayerthorpe, Mayerthorpe Health Centre")
and the category. A job page has the posting text with labelled lines ("Posting End Date: 07-JAN-2027", "Employee
Class: Regular Full Time", "Minimum Salary: $44.93", ...) and the requisition number.

AHS lists over a thousand jobs, so sources.json sets max_pages_per_run: the job pages fill in over a few runs, and a job
waiting for its page shows its list row until then. No HTTP happens in parse_listing or parse_job_page."""
import re
import time
from datetime import datetime
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import absolute, canonical
from . import listed_jobs
from .listed_jobs import ParseError

HOST = "careers.albertahealthservices.ca"
# the same platform: Covenant Health (2026-12-21), Recovery Alberta and Primary Care Alberta (2026-12-25)
HOSTS = {HOST, "careers.covenanthealth.ca", "careers.recoveryalberta.ca", "careers.primarycarealberta.ca"}
JOB_PATH = re.compile(r"^/jobs/([a-z0-9-]+)-(\d{4,})/?$")
MAX_LIST_PAGES = 250


def _clean(s) -> str:
    return " ".join((s or "").split())


def job_link(href, base_url):
    url = canonical(absolute(base_url, href))
    s = urlsplit(url)
    m = JOB_PATH.match(s.path)
    if s.netloc not in HOSTS or s.netloc != urlsplit(base_url).netloc or not m:
        return None
    return f"https://{s.netloc}{s.path.rstrip('/')}", m.group(2)


def place(loc: str):
    """'North Zone, Mayerthorpe, Mayerthorpe Health Centre' -> ('Mayerthorpe, AB', 'Mayerthorpe Health Centre')."""
    parts = [p.strip() for p in (loc or "").split(",") if p.strip()]
    if parts and re.search(r"\bzone\b", parts[0], re.I):
        parts = parts[1:]
    if not parts:
        return None, None
    return f"{parts[0]}, AB", ", ".join(parts[1:]) or None


def parse_listing(html: str, base_url: str):
    """(rows, total the page states or None)."""
    soup = BeautifulSoup(html, "html.parser")
    box = soup.find(id="job_results_list_hldr")
    if box is None:
        raise ParseError("the job results list (job_results_list_hldr) was not found: the page layout may have changed")
    total = box.find(class_="total_results")
    total = int(re.sub(r"\D", "", total.get_text()) or 0) if total else None
    rows = []
    for row in box.find_all("div", class_="job_list_row"):
        a = row.find("a", class_="job_link", href=True) or row.find("a", href=True)
        got = job_link(a["href"], base_url) if a else None
        if not got:
            continue
        loc = row.find(class_="location")
        cat = row.find(class_="category")
        town, site = place(_clean(loc.get_text(" ")) if loc else "")
        rows.append({"url": got[0], "job_id": got[1], "title": _clean(a.get_text(" ")), "location": town,
                     "department": site, "category": _clean(cat.get_text(" ")) if cat else None})
    return rows, total


def _labels(text: str) -> dict:
    """'Label:\\nvalue' pairs in the posting text."""
    out, lines = {}, [l.strip() for l in text.splitlines()]
    for i, line in enumerate(lines[:-1]):
        m = re.fullmatch(r"([A-Z][A-Za-z /&'-]{1,40}):", line)
        if m and lines[i + 1] and m.group(1) not in out:
            out[m.group(1)] = lines[i + 1]
    return out


def _date(s):
    try:
        return datetime.strptime((s or "").strip().title(), "%d-%b-%Y").date().isoformat()
    except ValueError:
        return None


def parse_job_page(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    desc = soup.find(class_="job_description")
    if desc is None:
        raise ParseError("no posting text (job_description) in the page: the layout may have changed")
    text = html_to_text(str(desc))
    lab = _labels(text)
    h1 = soup.find("h1")
    req = soup.find(class_="job_external_id")
    req = req.find(class_="field_value") if req else None
    lo, hi = lab.get("Minimum Salary"), lab.get("Maximum Salary")
    salary = f"{lo} to {hi} per hour" if lo and hi and float(re.sub(r"[^\d.]", "", hi) or 0) < 500 else \
        (f"{lo} to {hi}" if lo and hi else lo or hi)
    end = lab.get("Posting End Date")
    lines = [f"Requisition #: {_clean(req.get_text())}"] if req else []
    return {
        "title": _clean(h1.get_text(" ")) if h1 else None,
        "source_job_id": _clean(req.get_text()) if req else None,
        "employment_status": lab.get("Employee Class"),
        "classification": lab.get("Classification"),
        "department": lab.get("Primary Location") or lab.get("Unit and Program"),
        "salary_text": salary,
        "closing_date": _date(end),
        "closing_date_text": f"{end} (23:59 Mountain Time)" if end else None,
        "text": "\n".join(lines + [text]) if text else None,
    }


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0):
    from ..run import RunResult
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 0))))
    base = source["url"].rstrip("/")
    rows, seen, total, complete, sha = [], set(), None, True, None
    for n in range(1, MAX_LIST_PAGES + 1):
        url = base if n == 1 else f"{base}/page{n}"
        try:
            page = get(url, expect="html")
            got, stated = parse_listing(page.body.decode("utf-8", errors="replace"), page.final_url or url)
        except (FetchError, ParseError) as e:
            if n == 1:
                kind = "fetch_failed" if isinstance(e, FetchError) else "parse_failed"
                return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
            complete = False       # a later page failed: keep what was read, mark nothing as gone
            break
        sha = sha or page.sha256
        if n == 1 and page.final_url and page.final_url.rstrip("/") != base:
            base = page.final_url.rstrip("/")     # Covenant Health: /jobs/search makes a fresh search address each time
        total = total if total is not None else stated
        new = [r for r in got if r["url"] not in seen]
        seen.update(r["url"] for r in new)
        rows.extend(new)
        if not new or (total and len(rows) >= total) or (limit and len(rows) >= limit):
            break
    else:
        complete = False
    if not rows:
        return RunResult("no_postings_found", "The job list loaded but held no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if total and len(rows) < total * 0.95:
        complete = False

    def read(row):
        page = get(row["url"], expect="html")
        return parse_job_page(page.body.decode("utf-8", errors="replace"), row["url"])

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=complete, limit=limit)
