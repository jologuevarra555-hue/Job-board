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
sources.json gives "host", "site" (after /psc/), "node" (after /EMPLOYEE/) and "site_id". Optional, for sites that name
their fields differently (Western University, checked 2026-12-21): "list_fields" (list field name -> element id prefix, over
FIELDS) and "job_fields" (job field -> element id on the job page; "salary": [low id, high id], labelled by the page).
"job_id_hidden": true (Peel police, checked 2026-12-23): the site's own job ID field is missing on its job pages. The ID comes from the
table of facts in the posting's text, with the pay and the kind of work; a posting without that table must have the list's title.
"browser_list": true reads the list with a real browser (pipeline/browser.py) when the plain page shows only part of it
(Western shows 50 of its jobs until you scroll); without the browser, the partial list is used and nothing is marked closed.
"browser_jobs": true (TransLink; the owner allowed it on 2026-12-22): a job whose own address answers with the job list
again is opened in that browser by pressing it in the list, and the ones after it with the page's "Next Job" button.
Never requested: the apply, sign-in, account or search-form actions. robots.txt is honoured. No HTTP happens in the parse functions."""
import re
import time
from datetime import datetime
from html import escape

from bs4 import BeautifulSoup

from ..fetch import FetchError, cookie_session, fetch as default_fetch, robots_allows as default_robots
from .. import browser
from . import calgary_peoplesoft, listed_jobs

PATH = "/psc/{site}/EMPLOYEE/{node}/c/HRS_HRAM_FL.HRS_CG_SEARCH_FL.GBL"
MAX_JOBS = 1000
MAX_POSTING_SEQ = 3
ROW = "HRS_AGNT_RSLT_I$0_row_"                       # one job in the list
JOB_ID = "HRS_SCH_WRK2_HRS_JOB_OPENING_ID"            # the job ID on a job page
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
    """'12/18/2026' or '2026/12/18' -> '2026-12-18'. Anything else -> None."""
    s = _clean(s)
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        y, mo, d = m.group(3), m.group(1), m.group(2)
    else:
        m = re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", s)
        if not m:
            return None
        y, mo, d = m.groups()
    try:
        return datetime(int(y), int(mo), int(d)).date().isoformat()
    except ValueError:
        return None


def parse_listing(html: str, make_url, fields=None) -> tuple:
    """([row, ...], stated total). Raises ParseError when the page is not the job list (layout changed, error page)."""
    fields = {**FIELDS, **(fields or {})}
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
            e = soup.find(id=f"{fields[name]}${i}")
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


def _job_extras(html: str, job_fields: dict) -> dict:
    """The site's own job-page fields (Western: department, appointment type and status, employee group, pay)."""
    soup = BeautifulSoup(html, "html.parser")

    def text(i):
        e = soup.find(id=i)
        return _clean(e.get_text(" ")) or None if e else None
    out = {}
    for key, ids in job_fields.items():
        if key == "salary":
            lo, hi = (text(i) for i in ids[:2])
            label = text(f"win0div{ids[0]}lbl") or "Pay"
            if lo and hi and lo != hi:
                out["salary_text"] = f"{label}: {lo} to {hi}"
            elif lo or hi:
                out["salary_text"] = f"{label}: {lo or hi}"
        elif text(ids):
            out[key] = text(ids)
    return out


def fact_table(html: str) -> tuple:
    """Peel police writes a posting's facts in a table inside its text, two to a row: "Status:" | "Temporary, Full-Time" |
    "Hourly Range" | "$35.46 - $55.61". Gives the page with a line for each of them, and the facts themselves."""
    soup, facts = BeautifulSoup(html, "html.parser"), {}
    for table in soup.select('[id^="HRS_SCH_PSTDSC_DESCRLONG$"] table'):
        found = {}
        for tr in table.find_all("tr"):
            cells = tr.find_all("td")
            for label, value in zip(cells[::2], cells[1::2]):
                if label.find("strong") and _clean(label.get_text(" ")) and _clean(value.get_text(" ")):
                    found[_clean(label.get_text(" ")).rstrip(": ")] = _clean(value.get_text(" "))
        if "Job Id" in found:
            facts.update(found)
            table.replace_with(BeautifulSoup("".join(f"<p>{escape(k)}: {escape(v)}</p>" for k, v in found.items()), "html.parser"))
    return str(soup), facts


def read_job(html: str, job_id: str, job_fields=None, hidden_id_title=None) -> dict:
    """`hidden_id_title`: the job's title in the list, for a site whose job pages do not show the job ID ("job_id_hidden")."""
    facts = {}
    if hidden_id_title is not None:
        html, facts = fact_table(html)
    job = calgary_peoplesoft.parse_job_page(html, needs_id=hidden_id_title is None)
    job.update(_job_extras(html, job_fields or {}))      # the site's own fields are more exact than the labels
    if hidden_id_title is not None and not job["source_job_id"]:
        if not facts.get("Job Id") and job["title"] != hidden_id_title:
            raise ParseError(f"the page is for the job \"{job['title']}\", not \"{hidden_id_title}\"")
        job["source_job_id"] = facts.get("Job Id") or job_id
        job["employment_status"] = job["employment_status"] or facts.get("Status")
        pay = next((k for k, v in facts.items() if "$" in v), None)
        job["salary_text"] = job["salary_text"] or (f"{pay}: {facts[pay]}" if pay else None)
    if job["source_job_id"] != job_id:
        raise ParseError(f"the page is for job {job['source_job_id']}, not {job_id}")
    for k in ("category", "posted_date"):                  # these come from the list
        job.pop(k, None)
    if not job.get("closing_date"):
        job.pop("closing_date", None)
        job.pop("closing_date_text", None)
    return job


class OpenedJobs:
    """Job pages that open only when pressed in the list ("browser_jobs"). One browser visit, started by the first job that
    needs it, walks down the list from there and keeps each page it passes; it goes no further than the jobs asked for."""

    def __init__(self, source, rows, visit=browser.visit):
        self.source, self.order, self._visit = source, [r["job_id"] for r in rows], visit
        self.pages, self._context, self._walk, self._why = {}, None, None, None

    def _start(self, job_id):
        self._context = self._visit()
        self._walk = self._context.__enter__().open_each(
            list_url(self.source), row=f'[id="{ROW}{self.order.index(job_id)}"]', rows=f'[id^="{ROW}"]', shown=f"#{JOB_ID}",
            next_button="#DERIVED_HRS_FLU_HRS_NEXT_PB", max_pages=len(self.order))

    def html(self, job_id) -> str:
        """The page of one job. FetchError when the browser cannot start or the walk ended before it."""
        if self._why:
            raise self._why
        try:
            if self._walk is None:
                self._start(job_id)
            while job_id not in self.pages:
                if listed_jobs.exhausted():
                    raise FetchError(f"job {job_id} was not opened this run: the time budget was used")
                page = next(self._walk, None)
                if page is None:
                    raise FetchError(f"job {job_id} did not come up in the list's \"Next Job\" order")
                e = BeautifulSoup(page, "html.parser").find(id=JOB_ID)
                self.pages[_clean(e.get_text()) if e else ""] = page
        except FetchError as e:
            if self._walk is None:
                self._why = e                      # no browser: not tried again for every job
            raise
        return self.pages.pop(job_id)

    def close(self):
        if self._walk is not None:
            self._walk.close()
        if self._context is not None:
            context, self._context = self._context, None
            try:
                context.__exit__(None, None, None)
            except FetchError:
                pass                               # closing only: every page that was read is already kept


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0, render=None, visit=browser.visit):
    from ..run import RunResult      # imported here to avoid a circular import
    if fetch_fn is default_fetch:
        fetch_fn = cookie_session()   # tests pass their own downloader; real runs keep guest cookies for this run only
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        got = get(list_url(source), expect="html")
        make_url, list_fields = (lambda j: job_url(source, j)), source.get("list_fields")
        rows, total = parse_listing(got.body.decode("utf-8", errors="replace"), make_url, list_fields)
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
    browser_note = ""
    if source.get("browser_list") and total is not None and len(rows) < total:
        # The plain page shows only the first rows; the rest load as a visitor scrolls. robots.txt was checked above
        # for this same address.
        render = render or browser.pages
        try:
            htmls = render(list_url(source), wait_for='[id^="HRS_APP_JBSCH_I_HRS_JOB_OPENING_ID$"]',
                           scroll_rows='[id^="HRS_APP_JBSCH_I_HRS_JOB_OPENING_ID$"]')
            more, _ = parse_listing(htmls[-1], make_url, list_fields)
            if len(more) > len(rows):
                rows = more
        except (FetchError, ParseError, IndexError) as e:
            browser_note = f" The browser could not read the rest of the list ({e})."
    complete = total is None or len(rows) >= total      # a list shorter than its stated total marks nothing closed

    opened = OpenedJobs(source, rows, visit) if source.get("browser_jobs") else None

    def read(row):
        # A job posted again keeps its job ID with a higher posting number (PostingSeq=2, 3): when posting 1 is not a
        # job page, the next ones are tried, and the job's link points at the one that is.
        last = int(source.get("max_posting_seq", MAX_POSTING_SEQ))      # TransLink posts some jobs again and again
        for seq in range(1, last + 1):
            url = row["url"] if seq == 1 else row["url"].replace("&PostingSeq=1", f"&PostingSeq={seq}")
            page = get(url, expect="html")
            try:
                job = read_job(page.body.decode("utf-8", errors="replace"), row["job_id"], source.get("job_fields"),
                               row["title"] if source.get("job_id_hidden") else None)
            except calgary_peoplesoft.SessionRefused:
                raise
            except (ParseError, calgary_peoplesoft.ParseError):
                if seq < last:
                    continue
                if opened is None:
                    raise
                return read_job(opened.html(row["job_id"]), row["job_id"], source.get("job_fields"))
            if seq > 1:
                job["application_url"] = url
            return job

    note = ("" if complete else f"The list showed {len(rows)} of the {total} jobs it states.") + browser_note
    try:
        return listed_jobs.save(source, out_root, rows, read=read, listing_sha=got.sha256, complete=complete, limit=limit,
                                parse_errors=(ParseError, calgary_peoplesoft.ParseError), note=note)
    finally:
        if opened:
            opened.close()
