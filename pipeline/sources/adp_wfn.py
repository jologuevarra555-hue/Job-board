"""ADP Workforce Now careers centres (workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid=<id>):
City of Markham and City of Moncton, checked 2026-12-21.

The careers page is filled in from ADP's public, read-only job data, the same addresses every visitor's browser uses
(no sign-in, no token):
 * the job list: .../careercenter/public/events/staffing/v1/job-requisitions?cid=<cid>&ccId=<ccId>&lang=en_CA
   &$top=20&$skip=<n> -> {"jobRequisitions": [{"itemID", "requisitionTitle", "postDate", "requisitionLocations",
   "payGradeRange", ...}], "meta": {"totalNumber": 34}};
 * one job: .../job-requisitions/<itemID>?cid=...: the same fields plus "requisitionDescription" (HTML).
A job's link is the careers page with &jobId=<itemID>, the form of ADP's own share links. sources.json gives "cid" and
"ccId" (both in the careers page address the employer links to) and "url" (that page). workforcenow.adp.com has no
robots.txt (it redirects to ADP's sign-in page), which the robots check reads as allowing. No HTTP happens in the
parse functions.

Optional: "skip_titles", a pattern (upper or lower case alike) for jobs that are never read or saved. Robin Hood
Association (2026-12-22) uses it for home support jobs whose text describes the one person the worker would live with.

Languages: a job is only on the list of the language it was posted in, and nothing on the page says there is another list.
So the Canadian English list is read and then the French one, for the jobs that are not on the first (2026-12-22: Leon's 7,
L'Arche 4, The Brick 2, Tennis Canada 1); when both are empty, the U.S. English one too (e4c). A job on two lists is saved
once, from the first.
Optional: "lang", to read one list only: "fr_CA" (Renaissance Québec), or "en_US" where that one has them all (Parkland CLASS).
"""
import json
import re
import time
from html import unescape

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .sf_rmk import CLOSING, parse_date

API = "https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/job-requisitions"
PAGE = "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html"
LANGUAGES = ("en_CA", "fr_CA", "en_US")      # the last one only when the others are empty
PER_PAGE = 20
MAX_JOBS = 500


def _lang(source) -> str:
    return source.get("lang") or LANGUAGES[0]


def _query(source) -> str:
    return f"cid={source['cid']}&ccId={source.get('ccId', '19000101_000001')}&lang={_lang(source)}&locale={_lang(source)}"


def list_url(source, skip: int) -> str:
    return f"{API}?{_query(source)}&$top={PER_PAGE}&$skip={skip}"


def detail_url(source, item_id: str) -> str:
    return f"{API}/{item_id}?{_query(source)}"


def job_link(source, item_id: str) -> str:
    return f"{PAGE}?cid={source['cid']}&ccId={source.get('ccId', '19000101_000001')}&jobId={item_id}&lang={_lang(source)}"


def _place(req) -> str:
    for loc in req.get("requisitionLocations") or []:
        addr = loc.get("address") or {}
        prov = (addr.get("countrySubdivisionLevel1") or {}).get("codeValue")
        city = re.sub(r"(?<=[a-z])['’]S\b", "'s", unescape(addr.get("cityName") or "").strip().title())      # "St. John&apos;s"
        if city:
            return ", ".join(x for x in (city, prov) if x)
        name = ((loc.get("nameCode") or {}).get("shortName") or "").strip()
        if name:
            return name
    return None


def _pay(req):
    rng = req.get("payGradeRange") or {}
    lo = (rng.get("minimumRate") or {}).get("amountValue")
    hi = (rng.get("maximumRate") or {}).get("amountValue")
    kind = next((f.get("shortName") for f in ((req.get("customFieldGroup") or {}).get("codeFields") or [])
                 if (f.get("nameCode") or {}).get("codeValue") == "SalaryType"), None)
    unit = {"Hourly": " an hour", "Salary": " a year", "Salaried": " a year"}.get(kind or "", "")
    if lo and hi and lo != hi:
        return f"${lo:,.2f} to ${hi:,.2f}{unit}"
    if hi or lo:
        return f"Up to ${hi or lo:,.2f}{unit}" if hi else f"${lo:,.2f}{unit}"
    return None


def parse_list(body: bytes) -> tuple:
    try:
        data = json.loads(body)
    except ValueError as e:
        raise ParseError(f"the job list is not JSON ({e}): the site may have changed") from e
    reqs = data.get("jobRequisitions")
    if not isinstance(reqs, list):
        raise ParseError("the job list has no 'jobRequisitions': the site may have changed")
    return reqs, (data.get("meta") or {}).get("totalNumber")


def row(source, req) -> dict:
    item = req["itemID"]
    return {"url": job_link(source, item), "lang": _lang(source), "job_id": req.get("clientRequisitionID") or item, "item_id": item,
            "title": (req.get("requisitionTitle") or "").strip(), "location": _place(req), "salary_text": _pay(req),
            "posted_date": (req.get("postDate") or "")[:10] or None}


def parse_detail(body: bytes) -> dict:
    try:
        req = json.loads(body)
    except ValueError as e:
        raise ParseError(f"the job's data is not JSON ({e})") from e
    if not isinstance(req, dict) or "requisitionTitle" not in req:
        raise ParseError("the job's data was not found: the site may have changed")
    text = html_to_text(req.get("requisitionDescription") or "")
    out = {"title": (req.get("requisitionTitle") or "").strip() or None, "text": text or None,
           "location": _place(req), "salary_text": _pay(req)}
    m = CLOSING.search(text)
    if m:
        out["closing_date"], out["closing_date_text"] = parse_date(m.group(1)), m.group(0).strip()
    return {k: v for k, v in out.items() if v}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    skip = re.compile(source["skip_titles"], re.I) if source.get("skip_titles") else None
    try:
        rows, seen, listed, total, sha = [], set(), 0, 0, None
        for lang in [source["lang"]] if source.get("lang") else LANGUAGES:
            if rows and lang == LANGUAGES[-1]:
                break
            here, ids, stated = dict(source, lang=lang), set(), None
            while len(rows) < MAX_JOBS + 1:
                got = get(list_url(here, len(ids)))
                sha = sha or got.sha256
                reqs, says = parse_list(got.body)
                stated = says if stated is None else stated
                new = [r for r in reqs if r.get("itemID") and r["itemID"] not in ids]
                ids.update(r["itemID"] for r in new)
                rows += [row(here, r) for r in new if r["itemID"] not in seen]
                seen |= ids
                if not new or (stated is not None and len(ids) >= stated):
                    break
            listed, total = listed + len(ids), total + max(stated or 0, len(ids))
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job list shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"more than {MAX_JOBS} jobs listed (the safety limit). "
                                         "Saved postings were kept unchanged.")
    complete = listed >= total      # over all lists read, counted before the skipped titles are left out
    if skip:
        rows = [r for r in rows if not skip.search(r["title"])]
        if not rows:
            return RunResult("no_postings_found", "Every job listed is one this source skips. "
                                                  "Saved postings were kept unchanged.")

    def read(r):
        return parse_detail(get(detail_url(dict(source, lang=r["lang"]), r["item_id"])).body)

    note = "" if complete else f"The list showed {listed} of the {total} jobs it states."
    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=complete, limit=limit,
                            parse_errors=(ParseError,), note=note)
