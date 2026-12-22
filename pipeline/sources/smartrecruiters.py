"""SmartRecruiters careers sites (careers.smartrecruiters.com/<company>): Aecon, Indigo, Reitmans, Sodexo Canada, Videotron.

SmartRecruiters gives every employer's public job ads as data, made for showing them on other sites, which this reads:
 * the job list, 100 at a time: https://api.smartrecruiters.com/v1/companies/<company>/postings?limit=100&offset=<n>&country=ca
   -> {"totalFound": 57, "content": [{"id", "name", "refNumber", "releasedDate", "location": {"city", "region", "country"},
       "department": {"label"}, "typeOfEmployment": {"label"}, ...}]}
 * one job: https://api.smartrecruiters.com/v1/companies/<company>/postings/<id>
   -> the same, plus "jobAd": {"sections": {"jobDescription": {"title", "text" (HTML)}, "qualifications": ...}},
      "postingUrl" (the job's own page) and "applyUrl".
sources.json gives "board" (the company's name in the address) and, for an employer that also hires abroad, nothing more:
only jobs in Canada are asked for ("country": "ca" is the default). A job posted in English and in French is shown once when
both carry the same reference number ("french_copies": true). SmartRecruiters states no closing date; one written in the
posting is read. robots.txt is honoured. No HTTP happens in the parse functions."""
import json
import re
import time
from urllib.parse import quote

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .sf_rmk import CLOSING, parse_date

API = "https://api.smartrecruiters.com/v1/companies"
PAGE = 100
MAX_JOBS = 3000
SECTIONS = ("companyDescription", "jobDescription", "qualifications", "additionalInformation")
FRENCH = re.compile(r"\b(?:nous|vous|votre|notre|emploi|poste|équipe|avec|dans|pour|des|les)\b", re.I)


class ParseError(Exception):
    pass


def _s(v):
    v = " ".join(str(v).split()) if v not in (None, "") else ""
    return v or None


def _label(v):
    return _s(v.get("label")) if isinstance(v, dict) else None


def _data(body: bytes) -> dict:
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
    except ValueError as e:
        raise ParseError(f"the SmartRecruiters answer is not readable data: {e}") from e
    if not isinstance(data, dict):
        raise ParseError("the SmartRecruiters answer is not what it used to be")
    return data


def place(loc) -> "str | None":
    if not isinstance(loc, dict):
        return None
    where = ", ".join(x for x in (_s(loc.get("city")), _s(loc.get("region"))) if x)
    return where or ("Remote" if loc.get("remote") else None)


def job_page(company: str, job_id: str) -> str:
    return f"https://jobs.smartrecruiters.com/{quote(company, safe='')}/{job_id}"


def parse_list(body: bytes, company: str) -> tuple:
    """(rows, how many jobs there are in all)"""
    data = _data(body)
    content = data.get("content")
    if not isinstance(content, list):
        raise ParseError("the SmartRecruiters answer has no job list")
    rows = []
    for j in content:
        jid, title = _s(j.get("id")), _s(j.get("name"))
        if not jid or not title:
            continue
        rows.append({"url": job_page(company, jid), "job_id": jid, "title": title, "location": place(j.get("location")),
                     "department": _label(j.get("department")), "employment_status": _label(j.get("typeOfEmployment")),
                     "posted_date": (_s(j.get("releasedDate")) or "")[:10] or None, "reference": _s(j.get("refNumber"))})
    return rows, int(data.get("totalFound") or 0)


def parse_job(body: bytes) -> dict:
    data = _data(body)
    sections = ((data.get("jobAd") or {}).get("sections") or {})
    parts = []
    for name in SECTIONS:
        s = sections.get(name) or {}
        text = html_to_text(s.get("text") or "")
        if text:
            parts.append(f"{_s(s.get('title')) or ''}\n{text}".strip())
    text = "\n".join(parts)
    if not text:
        raise ParseError("the job has no posting text")
    closes = CLOSING.search(text)
    return {"title": _s(data.get("name")), "location": place(data.get("location")), "department": _label(data.get("department")),
            "employment_status": _label(data.get("typeOfEmployment")),
            "posted_date": (_s(data.get("releasedDate")) or "")[:10] or None,
            "closing_date": parse_date(closes.group(1)) if closes else None,
            "closing_date_text": closes.group(0) if closes else None,
            "application_url": _s(data.get("applyUrl")), "text": text}


def without_french_copies(rows: list) -> list:
    """The same reference number in the same place, once in English and once in French: the English one is kept."""
    groups = {}
    for r in rows:
        groups.setdefault((r.get("reference") or r["job_id"], r.get("location")), []).append(r)
    out = []
    for r in rows:
        twins = groups[(r.get("reference") or r["job_id"], r.get("location"))]
        if len(twins) == 2 and FRENCH.search(r["title"]) and not all(FRENCH.search(t["title"]) for t in twins):
            continue
        out.append(r)
    return out


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    company = source["board"]
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    base = f"{API}/{quote(company, safe='')}/postings"
    rows, seen, total, complete, sha = [], set(), None, True, None
    for offset in range(0, MAX_JOBS, PAGE):
        try:
            got = get(f"{base}?limit={PAGE}&offset={offset}&country={source.get('country', 'ca')}")
            page, stated = parse_list(got.body, company)
        except (FetchError, ParseError) as e:
            if not rows:
                kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
                return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
            complete = False
            break
        sha, total = sha or got.sha256, stated if total is None else total
        rows += [r for r in page if r["url"] not in seen]
        seen.update(r["url"] for r in page)
        if len(page) < PAGE or len(rows) >= total:
            break
    if not rows:
        return RunResult("no_postings_found", "The SmartRecruiters list answered with no jobs in Canada. Not treating that as "
                                              "'all closed'. Saved postings were kept unchanged.")
    if total and len(rows) < total * 0.95:
        complete = False
    if source.get("french_copies"):
        rows = without_french_copies(rows)

    def read(row):
        return parse_job(get(f"{base}/{row['job_id']}").body)

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=complete, limit=limit,
                            parse_errors=(ParseError,))
