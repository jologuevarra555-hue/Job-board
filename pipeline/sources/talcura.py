"""Talcura careers sites: Sunnybrook Health Sciences Centre (sunnybrook.talcura.com), checked 2026-12-22. The hospital's own
careers page shows this site in a frame; the site has no robots.txt (HTTP 404), so nothing is forbidden.

How it works, read-only, the same public pages a visitor sees:
 * the job list, /cands/jobs.aspx?view=1&reset=1&lang=en: ten jobs a page, "Jobs 1 to 10 of 455". The next pages have no address of
   their own, so a real browser (pipeline/browser.py) presses the list's "Next Page" button. Opened by itself in a browser the
   list goes to the hospital's own page and shows there in a frame, so that page ("page_url") is opened. Without the browser
   only the first page is read, and then nothing is marked closed;
 * one job: /Cands/Job.aspx?JobId=<number>, a plain page whose fields have fixed ids (titleLabel, locationLabel, lSalaryRange ...).
sources.json gives "url" (the job list) and "page_url". Never requested: sign-in, the search form, applying. No HTTP happens in the parse functions."""
import re
import time
from datetime import datetime
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from .. import browser
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

ROW_LINK = 'li a[href*="Job.aspx?JobId="]'
NEXT_BUTTON = "button.rdpPageNext"
MAX_PAGES = 120
MAX_JOBS = 1200
FIELD = '[id$="_ContentPlaceHolder1_{}"]'
MONEY = re.compile(r"\$\s*(\d[\d,]*(?:\.\d+)?)")


def _t(el):
    return " ".join(el.get_text(" ").split()) or None if el else None


def _day(s, *forms):
    for form in forms:
        try:
            return datetime.strptime(" ".join((s or "").split()), form).date().isoformat()
        except ValueError:
            continue
    return None


def _without_number(title, number):
    """'Respiratory Therapist 2026-18258' -> 'Respiratory Therapist': the reference number is a field of its own."""
    return re.sub(rf"[\s-]*{re.escape(number)}\s*$", "", title) or title if title and number else title


def parse_listing(html: str, page_url: str) -> tuple:
    """([row], number of jobs the page states or None)."""
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for a in soup.select(ROW_LINK):
        url = urljoin(page_url, a["href"])
        job = (parse_qs(urlsplit(url).query).get("JobId") or [""])[0]
        title = a.select_one(".title")
        for flag in title.select(".featured") if title else []:
            flag.decompose()
        name = re.sub(r"[\s-]*\b20\d\d-\d+$", "", _t(title) or "")
        if not job.isdigit() or urlsplit(url).hostname != urlsplit(page_url).hostname or not name:
            continue
        date = a.select_one(".date")
        posted = _day(re.sub(r"^Posted on\s*", "", _t(date) or ""), "%B %d, %Y")
        if date:
            date.decompose()
        rows.append({"url": url, "job_id": job, "title": name, "employment_status": _t(a.select_one(".desc")), "posted_date": posted})
    m = re.search(r"Jobs \d+ to \d+ of (\d+)", soup.get_text(" "))
    if not rows and re.search(r"there are no current opportunities", soup.get_text(" "), re.I):      # Canada Deposit Insurance Corporation
        return [], 0
    if not rows and not m:
        raise ParseError("this doesn't look like a Talcura job list: the site layout may have changed")
    return rows, int(m.group(1)) if m else None


def _pay(s):
    """'$41.150 - $58.980/hr' -> '$41.15 to $58.98 per hour'; anything else stays as written."""
    amounts = [float(x.replace(",", "")) for x in MONEY.findall(s or "")]
    if not amounts or len(amounts) > 2:
        return s
    per = "per hour" if re.search(r"/\s*h(ou)?r", s, re.I) else "per year" if re.search(r"/\s*y(ea)?r|annual", s, re.I) else ""
    return " ".join(x for x in (" to ".join(f"${a:,.2f}" for a in dict.fromkeys(amounts)), per) if x) if per else s


def parse_job_page(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    field = lambda name: _t(soup.select_one(FIELD.format(name)))
    number, desc = field("jobTagLabel"), soup.select_one(".job-desc")
    title = _without_number(field("titleLabel"), number)
    if not title or desc is None:
        raise ParseError("job details not found in the page: the job may be closed or the layout has changed")
    facts = [line for p in soup.select(".job-info-wrp p") if (label := p.select_one(".job-info-l")) and not desc.find(lambda x: x is p)
             and (line := _t(p)) and not re.search(r":\s*$", line) and _t(label)]
    text = "\n".join(x for x in ("\n".join(re.sub(r"\s+:\s*", ": ", f) for f in facts), html_to_text(str(desc))) if x)
    return {"title": title, "location": re.sub(r",\s*Canada$", "", field("locationLabel") or "") or None,
            "department": field("lDepartment"), "employment_status": field("jobTypeLabel"), "salary_text": _pay(field("lSalaryRange")),
            "posted_date": _day(field("postedDateLabel"), "%m/%d/%Y"), "text": text[:listed_jobs.MAX_CHARS]}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0,
                 render=None):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        first = get(source["url"], expect="html")
        rows, total = parse_listing(first.body.decode("utf-8", errors="replace"), first.final_url or source["url"])
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    note = ""
    if total is not None and len(rows) < total and not (limit and len(rows) >= limit):
        try:
            found = {r["url"]: r for r in rows}
            if not robots_fn(source["page_url"]):
                raise FetchError(f"robots.txt does not allow {source['page_url']}")
            pages = (render or browser.pages)(source["page_url"], wait_for=ROW_LINK, next_button=NEXT_BUTTON, max_pages=MAX_PAGES,
                                              frame=re.compile("//" + re.escape(urlsplit(source["url"]).hostname) + "[:/]"))
            for n, html in enumerate(pages, 1):
                try:
                    more = parse_listing(html, source["url"])[0]
                except ParseError:
                    shown = " ".join(BeautifulSoup(html, "html.parser").get_text(" ").split())[:160]
                    note = f" Page {n} in the browser was not a job list, but: {shown!r}."
                    break
                for r in more:
                    found.setdefault(r["url"], r)
            rows = list(found.values())
        except FetchError as e:
            note = f" The browser could not read the rest of the list ({e})."
    if not rows:
        return RunResult("no_postings_found", "The job list showed no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit. Nothing was changed.")

    def read(row):
        return parse_job_page(get(row["url"], expect="html").body.decode("utf-8", errors="replace"))
    result = listed_jobs.save(source, out_root, rows, read=read, listing_sha=first.sha256, limit=limit, parse_errors=(ParseError,),
                              complete=total is not None and len(rows) >= total)
    result.message += note + (f" {len(rows)} of {total} listed jobs were found." if total and len(rows) < total else "")
    return result
