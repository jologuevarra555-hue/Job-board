"""Older ("classic") Oracle PeopleSoft careers sites that only work inside a browser: McMaster University (staff and
faculty). Checked against the real pages on 2026-12-21, with the links the owner gave.

McMaster's careers portal (careers.mcmaster.ca/psp/...) shows its job list in a frame served by hrprd.mcmaster.ca. The list
shows 25 jobs a page and the next 25 come from the page's own "Show next set of Job Postings" button (a form request, no
address of its own). A job page opens only in a visitor's browser that has seen the list (opened directly, it asks to sign
in). So this reader uses the real browser (pipeline/browser.py) for one visit:
 * the list: the portal page sources.json "url", read inside its "TargetContent" frame; the "next" button is pressed until
   it is gone. Each row: POSTINGLINK$i ("<title> - <job id>"), JOBATTRIBUTES$i ("Department: ... | Location: ... | Posted
   Date: 2026/12/18"), and "37 matches found" above the rows;
 * each job: sources.json "job_base" (the hrprd address) + ?Page=HRS_APP_JBPST&...&JobOpeningId=<id>&PostingSeq=1 (2 or 3
   for a job posted again), opened in the same visit and read by calgary_peoplesoft.parse_job_page.
That job address is the job's key only: a visitor cannot open it on its own, so the board's "Open on employer site"
button goes to the list ("posting_url"). Nothing is typed, submitted or signed in to; robots.txt is honoured for both hosts
(neither has one on 2026-12-21). No HTTP happens in the parse functions."""
import re
import time
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .. import browser
from ..fetch import FetchError, robots_allows as default_robots
from . import calgary_peoplesoft, listed_jobs
from .peoplesoft_cg import us_date

FRAME = "TargetContent"
ROW_LINK = '[id^="POSTINGLINK$"]'
NEXT_BUTTON = '[id="HRS_AGNT_RSLT_I$hdown$0"]'
MAX_JOBS = 1000
MAX_POSTING_SEQ = 3


class ParseError(Exception):
    pass


def _clean(s) -> str:
    return " ".join((s or "").split())


def job_url(source, job_id, seq=1) -> str:
    return (f"{source['job_base']}?Page=HRS_APP_JBPST&Action=U&FOCUS=Applicant&SiteId={source['site_id']}"
            f"&JobOpeningId={job_id}&PostingSeq={seq}")


def parse_list(htmls, make_url, posting_url) -> tuple:
    """([row, ...], stated total) from the list pages. Raises ParseError when the first page is not the job list."""
    rows, seen, total = [], set(), None
    for n, html in enumerate(htmls):
        soup = BeautifulSoup(html, "html.parser")
        text = _clean(soup.get_text(" "))
        m = re.search(r"\b(\d[\d,]*) match(?:es)? found\b", text)
        if m and total is None:
            total = int(m.group(1).replace(",", ""))
        links = soup.find_all(id=re.compile(r"^POSTINGLINK\$\d+$"))
        if n == 0 and not m and not links:
            if re.search(r"\bno (?:matches|jobs|results)\b", text, re.I):
                return [], 0
            raise ParseError("the job list ('matches found') was not found: the site layout may have changed")
        for link in links:
            i = link["id"].rsplit("$", 1)[1]
            lm = re.fullmatch(r"(.+?)\s*-\s*(\d+)", _clean(link.get_text(" ")))
            if not lm or lm.group(2) in seen:
                continue
            jid = lm.group(2)
            seen.add(jid)
            attrs = soup.find(id=f"JOBATTRIBUTES${i}")
            facts = {}
            for part in _clean(attrs.get_text(" ") if attrs else "").split("|"):
                k, _, v = part.partition(":")
                if v.strip():
                    facts[k.strip().lower()] = v.strip()
            rows.append({"url": make_url(jid), "posting_url": posting_url, "job_id": jid, "title": lm.group(1),
                         "department": facts.get("department"), "location": facts.get("location"),
                         "posted_date": us_date(facts.get("posted date"))})
    return rows, total


def read_job(html: str, job_id: str) -> dict:
    job = calgary_peoplesoft.parse_job_page(html)
    if job["source_job_id"] != job_id:
        raise ParseError(f"the page is for job {job['source_job_id']}, not {job_id}")
    for k in ("category", "posted_date"):                  # these come from the list
        job.pop(k, None)
    if not job.get("closing_date"):
        job.pop("closing_date", None)
        job.pop("closing_date_text", None)
    return job


def fetch_source(source, out_root, *, fetch_fn=None, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0, visit=None):
    from ..run import RunResult      # imported here to avoid a circular import
    visit = visit or browser.visit
    wait = max(delay, float(source.get("crawl_delay", 1)))
    for url in (source["url"], job_url(source, "1")):
        if not robots_fn(url):
            return RunResult("blocked_by_robots", f"robots.txt of {urlsplit(url).netloc} does not allow reading "
                                                  "this page. Saved postings were kept unchanged.")
    try:
        with visit() as v:
            htmls = v.pages(source["url"], frame=FRAME, wait_for=ROW_LINK, next_button=NEXT_BUTTON)
            try:
                rows, total = parse_list(htmls, lambda j: job_url(source, j), source["url"])
            except ParseError as e:
                return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
            if not rows:
                return RunResult("no_postings_found", "The job list shows no jobs. Not treating that as 'all closed'. "
                                                      "Saved postings were kept unchanged.")
            if len(rows) > MAX_JOBS:
                return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit of {MAX_JOBS}. "
                                                 "Saved postings were kept unchanged.")
            complete = total is None or len(rows) >= total

            def read(row):
                for seq in range(1, MAX_POSTING_SEQ + 1):
                    sleep(wait)
                    html = v.html(job_url(source, row["job_id"], seq), wait_for="#HRS_SCH_WRK2_POSTING_TITLE")
                    try:
                        return read_job(html, row["job_id"])
                    except calgary_peoplesoft.SessionRefused:
                        raise
                    except (ParseError, calgary_peoplesoft.ParseError):
                        if seq == MAX_POSTING_SEQ:
                            raise

            note = "" if complete else f"The list showed {len(rows)} of the {total} jobs it states."
            return listed_jobs.save(source, out_root, rows, read=read, complete=complete, limit=limit,
                                    parse_errors=(ParseError, calgary_peoplesoft.ParseError,
                                                  calgary_peoplesoft.SessionRefused), note=note)
    except FetchError as e:
        return RunResult("fetch_failed", f"{e}. Saved postings were kept unchanged.")
