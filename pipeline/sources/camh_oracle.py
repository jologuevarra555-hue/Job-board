"""CAMH, Centre for Addiction and Mental Health (https://iaemup.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CAMH/jobs).
Checked against the real data on 2026-12-14 (tests/fixtures/camh_*).

CAMH's careers site is Oracle Recruiting Cloud. The page itself is built in the browser from Oracle's public job data,
which this reads directly, read-only, the same two requests the page makes:
 * the job list: /hcmRestApi/resources/latest/recruitingCEJobRequisitions?finder=findReqs;siteNumber=<site>,limit,offset
   (title, id, location, posting date), 100 at a time;
 * one job: /hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?finder=ById;Id="<id>",siteNumber=<site>
   (description, responsibilities, qualifications, department, posting end date, job status).
The site number (CX_1) is in sources.json ("site_number"); the job's own page is /hcmUI/CandidateExperience/en/sites/<site
name>/job/<id>. "country": "CA" (optional, for an employer hiring worldwide: Hilton, Linamar) keeps only the jobs the list
places in Canada, by their main place or another of their places; "max_jobs" is the longest list read (default 2000).
Nothing is applied to and nothing is signed in to. No HTTP happens in the parse functions."""
import json
import re
import time
from urllib.parse import quote

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

API = "https://{host}/hcmRestApi/resources/latest"
PAGE = 100
MAX_JOBS = 2000             # "max_jobs" in sources.json raises it (Saskatchewan Health Authority lists more)


def list_url(host, site, offset):
    return (f"{API.format(host=host)}/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations"
            f"&finder=findReqs;siteNumber={site},limit={PAGE},offset={offset},sortBy=POSTING_DATES_DESC")


def detail_url(host, site, job_id):
    return (f"{API.format(host=host)}/recruitingCEJobRequisitionDetails?expand=all&onlyData=true"
            f"&finder=ById;Id={quote(chr(34) + str(job_id) + chr(34))},siteNumber={site}")


def _s(v):
    v = " ".join(str(v).split()) if v not in (None, "") else ""
    return v or None


def _place(loc):
    """'Toronto, ON, Canada' -> 'Toronto, ON'."""
    loc = _s(loc) or ""
    return re.sub(r",\s*Canada$", "", loc) or None


def _load(body: bytes, what: str):
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
        return data["items"]
    except (ValueError, KeyError, TypeError) as e:
        raise ParseError(f"the CAMH {what} is not readable data ({e}): Oracle's format may have changed") from e


def parse_list(body: bytes, job_url):
    """(rows, total jobs the site states)."""
    items = _load(body, "job list")
    if not items:
        return [], 0
    block = items[0]
    rows = []
    for r in block.get("requisitionList") or []:
        jid = _s(r.get("Id"))
        if not jid or not _s(r.get("Title")):
            continue
        places = [(_s(r.get("PrimaryLocationCountry")), _place(r.get("PrimaryLocation")))]
        places += [(_s(x.get("CountryCode")), _place(x.get("Name"))) for x in r.get("secondaryLocations") or [] if isinstance(x, dict)]
        rows.append({"url": job_url(jid), "job_id": jid, "title": _s(r.get("Title")), "places": places,
                     "location": _place(r.get("PrimaryLocation")), "posted_date": _s(r.get("PostedDate")),
                     "closing_date": (_s(r.get("PostingEndDate")) or "")[:10] or None})
    return rows, block.get("TotalJobsCount")


def in_country(rows, country: str) -> list:
    """The rows with a place in this country ("CA"); their location names those places only."""
    out = []
    for r in rows:
        here = [name for code, name in r["places"] if code == country and name]
        if here:
            out.append(dict(r, location="; ".join(dict.fromkeys(here)), location_is_from_list=True))
    return out


def _flex(d, prompt):
    for f in d.get("requisitionFlexFields") or []:
        if isinstance(f, dict) and (f.get("Prompt") or "").strip().lower() == prompt:
            return _s(f.get("Value"))
    return None


def parse_detail(body: bytes) -> dict:
    items = _load(body, "job details")
    if not items:
        raise ParseError("Oracle answered with no details for this job (it may have just closed)")
    d = items[0]
    parts = []
    for head, key in ((None, "ExternalDescriptionStr"), ("Responsibilities", "ExternalResponsibilitiesStr"),
                      ("Qualifications", "ExternalQualificationsStr"), ("About the employer", "CorporateDescriptionStr")):
        t = html_to_text(d.get(key) or "")
        if t:
            parts.append(f"{head}\n{t}" if head else t)
    end = (_s(d.get("ExternalPostedEndDate")) or "")[:10] or None
    status = _flex(d, "job status")
    info = [f"{k}: {v}" for k, v in (("Department", _s(d.get("Department"))), ("Job status", status),
                                     ("Workplace", _s(d.get("WorkplaceType"))), ("Openings", _s(d.get("NumberOfOpenings"))))
            if v]
    return {
        "title": _s(d.get("Title")),
        "department": _s(d.get("Department")),
        "category": _s(d.get("Category")),
        "employment_status": status,
        "location": _place(d.get("PrimaryLocation")),
        "work_town": "; ".join(dict.fromkeys(", ".join(filter(None, (_s(w.get("TownOrCity")), _s(w.get("Region2")))))
                                             for w in d.get("workLocation") or [] if isinstance(w, dict) and w.get("Country") == "CA"
                                             and _s(w.get("TownOrCity")))) or None,
        "posted_date": (_s(d.get("ExternalPostedStartDate")) or "")[:10] or None,
        "closing_date": end,
        "closing_date_text": f"Posting ends {end}" if end else None,
        "text": "\n".join(info + parts) or None,
    }


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0):
    from ..run import RunResult
    host = source.get("host", "iaemup.fa.ocs.oraclecloud.com")
    site, name = source.get("site_number", "CX_1"), source.get("site_name", "CAMH")
    job_url = lambda jid: f"https://{host}/hcmUI/CandidateExperience/en/sites/{name}/job/{jid}"   # noqa: E731
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay)
    rows, seen, total, complete, sha = [], set(), None, True, None
    for offset in range(0, int(source.get("max_jobs", MAX_JOBS)), PAGE):
        try:
            got = get(list_url(host, site, offset))
            page, stated = parse_list(got.body, job_url)
        except (FetchError, ParseError) as e:
            if offset == 0:
                kind = "fetch_failed" if isinstance(e, FetchError) else "parse_failed"
                return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
            complete = False
            break
        sha = sha or got.sha256
        total = stated if total is None else total
        rows.extend(r for r in page if r["url"] not in seen)
        seen.update(r["url"] for r in page)
        if len(page) < PAGE or (total is not None and len(rows) >= total):
            break
    else:
        complete = False             # more jobs than the limit: the rest of the list was not read
    if not rows:
        return RunResult("no_postings_found", "The CAMH job list answered with no jobs. Not treating that as 'all "
                                              "closed'. Saved postings were kept unchanged.")

    if total and len(rows) < total * 0.95:
        complete = False
    if source.get("country"):
        rows, everywhere = in_country(rows, source["country"]), len(rows)
        if not rows:
            return RunResult("no_postings_found", f"None of the {everywhere} jobs listed is in {source['country']}. Not treating "
                                                  "that as 'all closed'. Saved postings were kept unchanged.")

    def read(row):
        job = parse_detail(get(detail_url(host, site, row["job_id"])).body)
        if row.get("location_is_from_list"):
            job["location"] = (job.pop("work_town", None) if row["location"] == "Canada" else None) or row["location"]
            # ^ the list, because the job's own page names its main place first, which may be abroad; when the list only says
            #   "Canada" (Nokia), the town of the Canadian office the job page names
        job.pop("work_town", None)
        return job

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=complete, limit=limit)
