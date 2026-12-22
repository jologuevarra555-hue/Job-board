"""PrevueAPS careers sites, used by several Canadian towns and public bodies: North Cowichan, Fraser-Fort George, Martensville,
Columbia Basin Trust, Community Living BC, Qulliq Energy. Checked against the real pages on 2026-12-22; their robots.txt
allows /jobs/ and names a site map of the jobs. Public pages only, no HTTP happens in the parse functions:
 * https://<name>.prevueaps.ca/jobs/ (some: .com), the careers page. It says the site's own number ("domainId : 849");
 * /core/jobs/<number>?getParams=..., the list that page fills itself with: every open job as data;
 * https://<name>.prevueaps.ca/jobs/<job number>, one job, with standard job data (JobPosting).
A job "open until filled" carries an end date five years ahead that nobody chose: it is not shown as a closing date.
sources.json: "title_noise" (optional) is a pattern cut from titles ("(Internal/External- #26/145)", Prince George).
Never requested: sign-in, applying, posts for the employer's own staff ("isInternal")."""
import html
import json
import re
import time
from datetime import datetime
from urllib.parse import quote, urlsplit

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from . import listed_jobs, schema_jobs
from .listed_jobs import ParseError

ASK = '{"isInternal":0,"showLocation":1,"showEmploymentType":1,"showDate":1}'


def _s(v):
    return " ".join(str(v).split()) or None if v not in (None, "") else None


def _day(v):
    try:
        return datetime.strptime(_s(v) or "", "%b %d, %Y").date().isoformat()
    except ValueError:
        return None


def _title(v, noise=None):
    """Some titles come escaped twice ("Safety &amp; Training", Yellowknife)."""
    title = html.unescape(_s(v) or "")
    return _s(re.sub(noise, " ", title)) if noise else _s(title)


def site_number(page: str) -> str:
    m = re.search(r"\bdomainId\s*:\s*\"?(\d+)", page)
    if not m:
        raise ParseError("the careers page does not say its site number (domainId): the site may have changed")
    return m[1]


def _pay(j):
    """'$121,610 to $132,886 per year', when the list gives both ends. One number alone may be only the highest pay: then
    what the posting itself says is used."""
    low, high = (re.sub(r"[^\d.]", "", str(j.get(k) or "")) for k in ("minSalary", "maxSalary"))
    amounts = [f"${float(x):,.2f}".replace(".00", "") for x in dict.fromkeys((low, high)) if x and float(x) > 0]
    per = _s(j.get("payTypeFrame"))
    return f"{' to '.join(amounts)} {per or ''}".strip() if low and high and amounts else None


def parse_list(body: bytes, base_url: str, noise=None) -> list:
    try:
        jobs = json.loads(body.decode("utf-8", errors="replace"))["data"]["jobs"]
    except (ValueError, KeyError, TypeError) as e:
        raise ParseError(f"the PrevueAPS job list is not readable data ({e!r}): the site may have changed") from e
    rows, host = [], urlsplit(base_url).hostname
    for j in jobs or []:
        url, title = _s(j.get("jobUrl")), _title(j.get("title"), noise)
        if not title or not url or urlsplit(url).hostname != host or not re.fullmatch(r"/jobs/\d+", urlsplit(url).path):
            raise ParseError("a job in the PrevueAPS list has no title or address: the site may have changed")
        if (j.get("iso3") or "CAN") != "CAN":
            continue
        open_ended = str(j.get("untilFilled") or 0) not in ("0", "False")
        ends = None if open_ended else _s(j.get("endDateRef"))
        rows.append({"url": url, "job_id": str(j["id"]), "title": title, "department": _s(j.get("orgTitle")),
                     "location": ", ".join(x for x in (_s(j.get("city")), _s(j.get("abbreviation"))) if x) or None,
                     "employment_status": _s(j.get("employmentType")), "salary_text": _pay(j),
                     "posted_date": _day(j.get("startDateRef")), "closing_date": _day(ends), "closing_text": ends})
    return rows


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 0))))
    base = source["url"].rstrip("/") + "/"
    try:
        number = site_number(get(base, expect="html").body.decode("utf-8", errors="replace"))
        got = get(re.sub(r"/jobs/$", "", base) + f"/core/jobs/{number}?getParams={quote(ASK)}")
        rows = parse_list(got.body, base, source.get("title_noise"))
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")

    def read(row):
        page = schema_jobs.parse_job_page(get(row["url"], expect="html").body.decode("utf-8", errors="replace"))
        found, _ = extract_fields(page["text"] or "")               # the list says the rest better: dates, department, place
        return {"title": _title(page["title"], source.get("title_noise")), "text": page["text"], "salary_text": row["salary_text"] or found.get("salary_text")}
    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=got.sha256, limit=limit,
                            parse_errors=(schema_jobs.ParseError,))
