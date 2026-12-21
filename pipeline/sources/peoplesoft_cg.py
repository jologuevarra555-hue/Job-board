"""Oracle PeopleSoft "Candidate Gateway" careers sites: City of Winnipeg, City of Surrey, Metro Vancouver, Calgary Board of
Education, Edmonton Public Schools (business staff). Checked against the real pages on 2026-12-21. The City of Calgary's
site is PeopleSoft too but its job list is on calgary.ca, so it keeps its own reader; its job-page parser is reused here.

How it works, read-only, the same two kinds of public page a visitor opens, with the anonymous guest-session cookies a
browser keeps (fetch.cookie_session(): in memory for one run, nothing signed in to):
 * the job list, the site's "View All Jobs" page:
     https://<host>/psc/<site>/EMPLOYEE/<node>/c/HRS_HRAM_FL.HRS_CG_SEARCH_FL.GBL?Page=HRS_APP_SCHJOB_FL&Action=U&SiteId=<n>
   one row per job with fields SCH_JOB_TITLE$i, HRS_APP_JBSCH_I_HRS_JOB_OPENING_ID$i, LOCATION$i,
   HRS_APP_JBSCH_I_HRS_DEPT_DESCR$i, JOB_FAMILY_LABEL$i, SCH_OPENED$i (posted, mm/dd/yyyy) and HRS_CLS_DT_DESCR$i (close
   date, when the site shows one), and "28 jobs found." above them;
 * one job: the same address with Page=HRS_APP_JBPST_FL&JobOpeningId=<id>&PostingSeq=1 (2 or 3 for a job posted again), read by
   calgary_peoplesoft.parse_job_page (title, job ID, location, full/part time, posting text).
sources.json gives "host", "site" (after /psc/), "node" (after /EMPLOYEE/) and "site_id". Never requested: the apply,
sign-in, account or search-form actions. robots.txt is honoured. No HTTP happens in the parse functions."""
import re
import time
from datetime import datetime

from bs4 import BeautifulSoup

from ..fetch import FetchError, cookie_session, fetch as default_fetch, robots_allows as default_robots
from . import calgary_peoplesoft, listed_jobs

PATH = "/psc/{site}/EMPLOYEE/{node}/c/HRS_HRAM_FL.HRS_CG_SEARCH_FL.GBL"
MAX_JOBS = 1000
MAX_POSTING_SEQ = 3
FIELDS = {"title": "SCH_JOB_TITLE", "job_id": "HRS_APP_JBSCH_I_HRS_JOB_OPENING_ID", "location": "LOCATION",
          "department": "HRS_APP_JBSCH_I_HRS_DEPT_DESCR", "category": "JOB_FAMILY_LABEL", "opened": "SCH_OPENED",
          "closes": "HRS_CLS_DT_DESCR"}


class ParseError(Exception):
    pass


def _clean(s) -> str:
    return " ".join((s or "").split())


def base_url(source) -> str:
    return "https://" + source["host"] + PATH.format(site=source["site"], node=source["node"])


def list_url(source) -> str:
    return f"{base_url(source)}?Page=HRS_APP_SCHJOB_FL&Action=U&FOCUS=Applicant&SiteId={source['site_id']}"


def job_url(source, job_id) -> str:
    return (f"{base_url(source)}?Page=HRS_APP_JBPST_FL&Action=U&FOCUS=Applicant&SiteId={source['site_id']}"
            f"&JobOpeningId={job_id}&PostingSeq=1")


def us_date(s):
    """'12/18/2026' -> '2026-12-18'. Anything else -> None."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", _clean(s))
    if not m:
        return None
    try:
        return datetime(int(m.group(3)), int(m.group(1)), int(m.group(2))).date().isoformat()
    except ValueError:
        return None


def parse_listing(html: str, make_url) -> tuple:
    """([row, ...], stated total). Raises ParseError when the page is not the job list (layout changed, error page)."""
    soup = BeautifulSoup(html, "html.parser")
    m = re.search(r"\b(\d[\d,]*) jobs? found\b", _clean(soup.get_text(" ")))
    if not m and soup.find(id="HRS_APP_JBSCH_I_HRS_JOB_OPENING_ID$0") is None:
        if re.search(r"\bno (?:jobs|results)\b", _clean(soup.get_text(" ")), re.I):
            return [], 0
        raise ParseError("the job list ('jobs found') was not found: the site layout may have changed")
    total = int(m.group(1).replace(",", "")) if m else None
    rows, seen = [], set()
    for el in soup.find_all(id=re.compile(r"^HRS_APP_JBSCH_I_HRS_JOB_OPENING_ID\$\d+$")):
        i = el["id"].rsplit("$", 1)[1]

        def field(name):
            e = soup.find(id=f"{FIELDS[name]}${i}")
            return _clean(e.get_text(" ")) or None if e else None
        jid = field("job_id")
        if not jid or not jid.isdigit() or jid in seen:
            continue
        seen.add(jid)
        closes = field("closes")
        rows.append({"url": make_url(jid), "job_id": jid, "title": field("title") or f"Job {jid}",
                     "location": field("location"), "department": field("department"), "category": field("category"),
                     "posted_date": us_date(field("opened")), "closing_date": us_date(closes), "closing_text": closes})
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


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    if fetch_fn is default_fetch:
        fetch_fn = cookie_session()   # tests pass their own downloader; real runs keep guest cookies for this run only
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        got = get(list_url(source), expect="html")
        rows, total = parse_listing(got.body.decode("utf-8", errors="replace"), lambda j: job_url(source, j))
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job list shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit of {MAX_JOBS}. "
                                         "Saved postings were kept unchanged.")
    complete = total is None or len(rows) >= total      # a list shorter than its stated total marks nothing closed

    def read(row):
        # A job posted again keeps its job ID with a higher posting number (PostingSeq=2, 3): when posting 1 is not a
        # job page, the next ones are tried, and the job's link points at the one that is.
        for seq in range(1, MAX_POSTING_SEQ + 1):
            url = row["url"] if seq == 1 else row["url"].replace("&PostingSeq=1", f"&PostingSeq={seq}")
            page = get(url, expect="html")
            try:
                job = read_job(page.body.decode("utf-8", errors="replace"), row["job_id"])
            except calgary_peoplesoft.SessionRefused:
                raise
            except (ParseError, calgary_peoplesoft.ParseError):
                if seq == MAX_POSTING_SEQ:
                    raise
                continue
            if seq > 1:
                job["application_url"] = url
            return job

    note = "" if complete else f"The list showed {len(rows)} of the {total} jobs it states."
    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=got.sha256, complete=complete, limit=limit,
                            parse_errors=(ParseError, calgary_peoplesoft.ParseError), note=note)
