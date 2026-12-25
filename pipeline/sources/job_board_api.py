"""Job boards that publish their jobs as public data: Greenhouse, Lever, Ashby, Workable, HireHive, Gem, Breezy and Recruitee.

Many employers' careers pages are hosted by one of these job-board services. Each service offers an official, public,
read-only job list (made for employers to show their jobs on their own websites), so one request returns every open
job with its full posting text. No page scraping is involved, and nothing is ever applied to or signed in to.

A source in sources.json names the service and the employer's board name, the part of the address after the service's
host (jobs.lever.co/acme -> "acme"):

    {"id": "acme", "company": "Acme", "adapter": "job_board_api", "platform": "lever", "board": "acme",
     "url": "https://jobs.lever.co/acme", "enabled": true, "default_location": "Calgary, AB"}

board_from_url() finds the service and board name in a pasted address, or in a careers page that embeds the board.
"canada_only": true leaves out a job whose country the board names as another one. "canadian_places_only": true is for an
employer that writes towns without a country ("Chennai", "Japan, Tokyo"; Achievers, Cloudflare): only jobs with a place that is
Canadian by its own words stay. "max_jobs" raises the safety limit for a large employer (Cloudflare lists 558).
These services list no closing date, so their jobs show "Closing date not confirmed" until they leave the list.

No HTTP happens in the parsing functions, only in fetch_source."""
import hashlib
import html
import json
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots, utcnow
from ..htmltext import html_to_text
from ..storage import read_json, write_json_atomic
from ..urls import canonical
from ..abroad import names_canada
from .sf_rmk import CLOSING, parse_date

MAX_JOBS = 500            # more than this means the board is not one employer's list (or the data changed): stop
MAX_CHARS = 60_000
PLATFORMS = {"greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "workable": "Workable",
             "hirehive": "HireHive", "gem": "Gem", "breezy": "Breezy", "recruitee": "Recruitee"}
BOARD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")


class ParseError(Exception):
    pass


class ExtractError(Exception):
    pass


# ------------------------------------------------------------------ recognising a board in an address or a page
_HOSTED = [   # (platform, host pattern, path pattern whose first group is the board)
    ("greenhouse", re.compile(r"^(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io$"), re.compile(r"^/([^/?#]+)")),
    ("lever", re.compile(r"^jobs(?:\.eu)?\.lever\.co$"), re.compile(r"^/([^/?#]+)")),
    ("ashby", re.compile(r"^jobs\.ashbyhq\.com$"), re.compile(r"^/([^/?#]+)")),
    ("workable", re.compile(r"^apply\.workable\.com$"), re.compile(r"^/([^/?#]+)")),
    ("gem", re.compile(r"^jobs\.gem\.com$"), re.compile(r"^/([^/?#]+)")),
]
_IN_PAGE = [  # links or embed scripts on an employer's own careers page
    ("greenhouse", re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/embed/job_board(?:/js)?\?for=([A-Za-z0-9._-]+)")),
    ("greenhouse", re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?!embed\b)([A-Za-z0-9._-]+)(?:/jobs)?[\"'/?]")),
    ("lever", re.compile(r"jobs(?:\.eu)?\.lever\.co/([A-Za-z0-9._-]+)")),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9._%-]+)")),
    ("workable", re.compile(r"apply\.workable\.com/([A-Za-z0-9._-]+)")),
    ("gem", re.compile(r"jobs\.gem\.com/([A-Za-z0-9._-]+)")),
    ("breezy", re.compile(r"//(?!www\.|app\.|api\.|assets)([A-Za-z0-9-]+)\.breezy\.hr")),
    ("recruitee", re.compile(r"//(?!www\.|app\.|api\.|docs\.)([A-Za-z0-9-]+)\.recruitee\.com")),
    ("hirehive", re.compile(r"<hirehive-job-listing\b[^>]*\bsubdomain=[\"']([A-Za-z0-9-]+)")),
    ("hirehive", re.compile(r"//(?!cdn|www\.|api\.)([A-Za-z0-9-]+)\.hirehive\.com")),
]
_NOT_BOARDS = {"embed", "j", "api", "v0", "v1", "static", "assets", "favicon.ico", "robots.txt", "posting-api"}


def _ok_board(b):
    return bool(b) and b.lower() not in _NOT_BOARDS and bool(BOARD.fullmatch(b))


def board_from_url(url: str):
    """(platform, board) for an address on a job-board service, else None."""
    s = urlsplit(url.strip())
    host = (s.hostname or "").lower()
    if host.endswith(".hirehive.com"):              # the board is the first part of the host
        b = host[:-len(".hirehive.com")]
        return ("hirehive", b) if _ok_board(b) and "." not in b and b not in ("www", "api", "cdn1") else None
    for platform, end in (("breezy", ".breezy.hr"), ("recruitee", ".recruitee.com")):
        if host.endswith(end):
            b = host[:-len(end)]
            return (platform, b) if _ok_board(b) and "." not in b and b not in ("www", "api", "app") else None
    for platform, host_rx, path_rx in _HOSTED:
        if host_rx.match(host):
            if platform == "greenhouse" and s.path.startswith("/embed/"):
                b = (parse_qs(s.query).get("for") or [""])[0]
            else:
                m = path_rx.match(s.path)
                b = m.group(1) if m else ""
            return (platform, b) if _ok_board(b) else None
    return None


def boards_in_page(page_html: str) -> list:
    """[(platform, board)] embedded in or linked from a careers page, most-mentioned first."""
    counts = {}
    for platform, rx in _IN_PAGE:
        for m in rx.finditer(page_html or ""):
            b = m.group(1)
            if _ok_board(b):
                counts[(platform, b)] = counts.get((platform, b), 0) + 1
    return sorted(counts, key=lambda k: -counts[k])


def api_url(platform: str, board: str, eu: bool = False) -> str:
    b = quote(board, safe="")
    if platform == "greenhouse":
        return f"https://boards-api.greenhouse.io/v1/boards/{b}/jobs?content=true"
    if platform == "lever":
        return f"https://api{'.eu' if eu else ''}.lever.co/v0/postings/{b}?mode=json"
    if platform == "ashby":
        return f"https://api.ashbyhq.com/posting-api/job-board/{b}?includeCompensation=true"
    if platform == "workable":                  # the list Workable gives employers for their own websites
        return f"https://apply.workable.com/api/v1/widget/accounts/{b}?details=true"
    if platform == "hirehive":                  # the list its widget shows on the employer's own page
        return f"https://{b}.hirehive.com/api/v1/jobs"
    if platform == "gem":
        return f"https://api.gem.com/job_board/v0/{b}/job_posts/"
    if platform == "breezy":
        return f"https://{b}.breezy.hr/json?verbose=true"
    if platform == "recruitee":
        return f"https://{b}.recruitee.com/api/offers/"
    raise ParseError(f"unknown job board service {platform!r}")


def source_entry(platform: str, board: str, company: str, url: str) -> dict:
    """The sources.json entry for a board (the id is made from the board name)."""
    sid = re.sub(r"[^a-z0-9]+", "-", board.lower()).strip("-")[:40] or platform
    return {"id": sid, "company": company or board, "adapter": "job_board_api", "platform": platform,
            "board": board, "url": url, "enabled": True}


# ------------------------------------------------------------------ reading the data
def _s(v):
    v = " ".join(str(v).split()) if v not in (None, "") else ""
    return v or None


def _text(*html_parts):
    parts = [html_to_text(p) for p in html_parts if p]
    t = "\n".join(p for p in parts if p).strip()
    return t[:MAX_CHARS] or None


def _date(v):
    if isinstance(v, (int, float)) and v > 0:                   # Lever: milliseconds since 1970
        from datetime import datetime, timezone
        return datetime.fromtimestamp(v / 1000, timezone.utc).date().isoformat()
    m = re.match(r"(\d{4}-\d{2}-\d{2})", str(v or ""))
    return m.group(1) if m else None


def _job(job_id, title, url, **k):
    if not job_id or not _s(title) or not url:
        raise ParseError("a job without an id, title or address: the data format may have changed")
    out = {"source_job_id": str(job_id), "title": _s(title), "url": canonical(url), "category": None,
           "employment_status": None, "department": None, "classification": None, "location": None,
           "salary_text": None, "posted_date": None, "closing_date": None, "closing_date_text": None,
           "application_url": None, "text": None}
    out.update(k)
    return out


def _greenhouse(data):
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        raise ParseError("Greenhouse answer has no job list")
    out = []
    for j in jobs:
        depts = [_s(d.get("name")) for d in j.get("departments") or [] if isinstance(d, dict)]
        # Greenhouse sends the posting's HTML with its tags escaped (&lt;p&gt;): unescape once, then read as HTML
        out.append(_job(j.get("id"), j.get("title"), j.get("absolute_url"),
                        department=", ".join(d for d in depts if d) or None,
                        location=_s((j.get("location") or {}).get("name")),
                        names_canada=bool(re.search(r"\b(?:Canada|North America)\b", str((j.get("location") or {}).get("name")))),
                        posted_date=_date(j.get("first_published") or j.get("updated_at")),
                        application_url=_s(j.get("absolute_url")),
                        text=_text(html.unescape(j.get("content") or ""))))
    return out


def _lever(data):
    if not isinstance(data, list):
        raise ParseError("Lever answer is not a job list")
    out = []
    for j in data:
        c = j.get("categories") or {}
        lists = "".join(f"<h3>{html.escape(str(x.get('text') or ''))}</h3><ul>{x.get('content') or ''}</ul>"
                        for x in j.get("lists") or [] if isinstance(x, dict))
        sr = j.get("salaryRange") or {}
        salary = None
        if sr.get("min") or sr.get("max"):
            per = {"per-year-salary": "per year", "per-hour-wage": "per hour", "per-month-salary": "per month"}
            salary = f"{sr.get('currency') or ''} {sr.get('min') or ''} to {sr.get('max') or ''} " \
                     f"{per.get(sr.get('interval'), '')}"
        out.append(_job(j.get("id"), j.get("text"), j.get("hostedUrl"),
                        department=_s(c.get("department") or c.get("team")),
                        employment_status=_s(c.get("commitment")),
                        location=_s(c.get("location")),
                        salary_text=_s(salary),
                        posted_date=_date(j.get("createdAt")),
                        application_url=_s(j.get("applyUrl")),
                        text=_text(j.get("description") or html.escape(j.get("descriptionPlain") or ""), lists,
                                   j.get("additional"))))
    return out


def _ashby(data):
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        raise ParseError("Ashby answer has no job list")
    out = []
    for j in jobs:
        if j.get("isListed") is False:
            continue
        comp = j.get("compensation") or {}
        out.append(_job(j.get("id"), j.get("title"), j.get("jobUrl"),
                        department=_s(j.get("department") or j.get("team")),
                        employment_status=_s(j.get("employmentType")),
                        location=_s(j.get("location")),
                        salary_text=_s(comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary")),
                        posted_date=_date(j.get("publishedAt")),
                        application_url=_s(j.get("applyUrl")),
                        text=_text(j.get("descriptionHtml") or html.escape(j.get("descriptionPlain") or ""))))
    return out


COPY = re.compile(r"\b(?:(?P<n1>\d{2,5})\s*-?\s*(?P<l1>EN|FR)|(?P<l2>EN|FR)\s*-?\s*(?P<n2>\d{2,5}))\b")


def without_french_copies(jobs: list) -> list:
    """Export Development Canada posts every job twice, "Administrator ... - EN 386" and "Administrateur ... - FR386":
    the French copy is left out when the English one with the same number is on the board."""
    marks = [(m["l1"] or m["l2"], m["n1"] or m["n2"]) if (m := COPY.search(j["title"])) else None for j in jobs]
    return [j for j, mark in zip(jobs, marks) if not (mark and mark[0] == "FR" and ("EN", mark[1]) in marks)]


def _workable(data):
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        raise ParseError("Workable answer has no job list")
    out = []
    for j in jobs:
        places = [p for p in j.get("locations") or [] if isinstance(p, dict) and not p.get("hidden")] or [
            {"city": j.get("city"), "region": j.get("state"), "country": j.get("country")}]
        names = [", ".join(filter(None, (_s(p.get("city")), _s(p.get("region")) or _s(p.get("country"))))) for p in places]
        text = _text(j.get("description"))
        closes = CLOSING.search(text or "")         # Workable has no field for it; some employers write it in the text
        posted, ends = _date(j.get("published_on")), parse_date(closes.group(1)) if closes else None
        if posted and ends and ends < posted:       # EDC: "January 6, 2026" on a job posted in December 2026
            closes = ends = None
        out.append(_job(j.get("shortcode"), j.get("title"), j.get("url"),
                        closing_date=ends,
                        closing_date_text=closes.group(0) if closes else None,
                        department=_s(j.get("department")),
                        employment_status=None if j.get("employment_type") == "Other" else _s(j.get("employment_type")),
                        location="; ".join(dict.fromkeys(n for n in names if n)) or None,
                        posted_date=posted, countries=[_s(p.get("country")) for p in places if _s(p.get("country"))],
                        application_url=_s(j.get("application_url")),
                        text=text))
    return out


def _hirehive(data):
    """House of Friendship, 2026-12-22. One answer holds all jobs unless it names a next page, which has not been seen yet."""
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        raise ParseError("HireHive answer has no job list")
    if data.get("nextPage"):
        raise ParseError("the HireHive list has a second page, which this reader does not read yet")
    out = []
    for j in jobs:
        text = _text((j.get("description") or {}).get("html"))
        closes, country = CLOSING.search(text or ""), _s((j.get("country") or {}).get("name"))
        out.append(_job(j.get("id"), j.get("title"), j.get("hostedUrl"),
                        closing_date=parse_date(closes.group(1)) if closes else None,
                        closing_date_text=closes.group(0) if closes else None,
                        department=_s(j.get("category")), employment_status=_s((j.get("type") or {}).get("name")),
                        location=_s(j.get("location")), salary_text=_s(j.get("salary")),
                        posted_date=_date((j.get("publishedDate") or 0) * 1000), countries=[country] if country else [],
                        text=text))
    return out


def _gem(data):
    """Index Exchange, 2026-12-25: a plain list, "Toronto, Canada" as the place, and every office of a job under "offices"."""
    if not isinstance(data, list):
        raise ParseError("Gem answer is not a job list")
    out = []
    for j in data:
        first = _s((j.get("location") or {}).get("name"))
        offices = [_s((o.get("location") or {}).get("name")) for o in j.get("offices") or [] if isinstance(o, dict)]
        places = list(dict.fromkeys(p for p in [first, *offices] if p))
        here = [p for p in places if re.search(r"\bCanada\b", p)]
        out.append(_job(j.get("id"), j.get("title"), j.get("absolute_url"),
                        department=", ".join(filter(None, (_s(d.get("name")) for d in j.get("departments") or []))) or None,
                        employment_status=_s((j.get("employment_type") or "").replace("_", " ").capitalize()),
                        location="; ".join(here or places) or None, names_canada=bool(here),
                        posted_date=_date(j.get("first_published_at") or j.get("created_at")),
                        application_url=_s(j.get("absolute_url")),
                        text=_text(j.get("content") or html.escape(j.get("content_plain") or ""))))
    return out


def _breezy(data):
    """Technica Mining, 2026-12-25: a plain list with every job's text; a job can stand at several places, each with its country."""
    if not isinstance(data, list):
        raise ParseError("Breezy answer is not a job list")
    out = []
    for j in data:
        places = [p for p in [j.get("location"), *(j.get("locations") or [])] if isinstance(p, dict)]
        countries = [_s((p.get("country") or {}).get("name")) for p in places]
        here = [p for p, c in zip(places, countries) if c == "Canada"] or places
        out.append(_job(j.get("id"), j.get("name"), j.get("url"), department=_s(j.get("department")),
                        employment_status=_s((j.get("type") or {}).get("name")), salary_text=_s(j.get("salary")),
                        location="; ".join(dict.fromkeys(filter(None, (_s(p.get("name")) for p in here)))) or None,
                        posted_date=_date(j.get("published_date")), countries=[c for c in countries if c],
                        text=_text(j.get("description"))))
    return out


def _recruitee(data):
    """lg2, 2026-12-25: "offers", the text in two parts (the job, what is asked)."""
    jobs = data.get("offers") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        raise ParseError("Recruitee answer has no job list")
    out = []
    for j in jobs:
        places = [p for p in j.get("locations") or [] if isinstance(p, dict)]
        countries = [_s(p.get("country")) for p in places] or [_s(j.get("country"))]
        here = [p for p in places if _s(p.get("country")) == "Canada"]
        names = [", ".join(filter(None, (_s(p.get("city")), _s(p.get("state")), _s(p.get("country"))))) for p in here]
        pay = j.get("salary") or {}
        amounts = " - ".join(str(v) for v in (pay.get("min"), pay.get("max")) if v)
        out.append(_job(j.get("id"), j.get("title"), j.get("careers_url"), department=_s(j.get("department")),
                        employment_status=_s((j.get("employment_type_code") or "").replace("_", " ").replace("fulltime", "Full time")
                                             .replace("parttime", "Part time")),
                        location="; ".join(dict.fromkeys(filter(None, names))) or _s(j.get("location")),
                        salary_text=_s(f"{amounts} {pay.get('currency') or ''} per {pay.get('period') or 'year'}") if amounts else None,
                        posted_date=_date(j.get("published_at")), closing_date=_date(j.get("close_at")),
                        closing_date_text=_s(j.get("close_at")), countries=[c for c in countries if c],
                        text=_text(j.get("description"), j.get("requirements"))))
    return out


READERS = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby, "workable": _workable, "hirehive": _hirehive, "gem": _gem, "breezy": _breezy,
           "recruitee": _recruitee}


def parse_board(platform: str, body: bytes) -> list:
    """The jobs in a board's answer, as dicts with the same fields the other readers give. Raises ParseError."""
    if platform not in READERS:
        raise ParseError(f"unknown job board service {platform!r}")
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
    except ValueError as e:
        raise ParseError(f"the {PLATFORMS[platform]} answer is not readable data: {e}") from e
    try:
        jobs = READERS[platform](data)
    except (AttributeError, TypeError) as e:
        raise ParseError(f"the {PLATFORMS[platform]} data format was not as expected: {e}") from e
    seen, out = set(), []
    for j in jobs:
        if j["url"] not in seen:
            seen.add(j["url"])
            out.append(j)
    return out


# ------------------------------------------------------------------ the fetch step
def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots,
                 sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    out_dir = Path(out_root) / "raw" / source["id"]
    out_file = out_dir / "postings.json"
    existing = read_json(out_file, default=None) or {}
    old = {p["canonical_url"]: p for p in existing.get("postings", [])}
    kept_msg = f"Kept {len(old)} existing postings unchanged."
    platform, board = source.get("platform"), str(source.get("board") or "")
    if platform not in READERS or not _ok_board(board):
        return RunResult("parse_failed", f'sources.json needs "platform" (one of {", ".join(READERS)}) and "board". '
                                         f"{kept_msg}")
    url = api_url(platform, board, eu=bool(source.get("eu")))
    try:
        if not robots_fn(url):
            return RunResult("blocked_by_robots", f"robots.txt does not allow fetching {url}")
        got = fetch_fn(url)
    except FetchError as e:
        return RunResult("fetch_failed", f"{e}. {kept_msg}")
    try:
        jobs = parse_board(platform, got.body)
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. {kept_msg}")
    # Greenhouse has no field for the country. An employer that writes it in the place ("Oakville, Ontario - Canada", Geotab)
    # does so for all its places: there a place that does not name Canada is abroad.
    listed, writes_canada = len(jobs), any(j.get("names_canada") for j in jobs)
    for j in list(jobs):
        countries = j.pop("countries", None)
        if j.pop("names_canada", None) is False and writes_canada:
            countries = ["not Canada"]
        if source.get("canada_only") and countries and "Canada" not in countries:
            jobs.remove(j)                          # an office abroad (EDC: Seoul)
        elif source.get("canadian_places_only") and not names_canada(j.get("location")):
            jobs.remove(j)
    if source.get("french_copies"):
        jobs = without_french_copies(jobs)
    if not jobs:
        return RunResult("no_postings_found", f"The {PLATFORMS[platform]} board answered with no jobs. Not treating "
                                              f"that as 'all closed'. {kept_msg}")
    if listed > (most := int(source.get("max_jobs", MAX_JOBS))):
        return RunResult("parse_failed", f"The board lists {listed} jobs, more than the safety limit of {most}. "
                                         f"Nothing was changed. {kept_msg}")
    now, records = utcnow(), {}
    for job in jobs[:limit] if limit else jobs:
        prior = old.get(job["url"], {})
        text = job.pop("text")
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None
        records[job["url"]] = {
            "canonical_url": job["url"], "source_job_id": job["source_job_id"], "title": job["title"],
            "section": job.get("department"), "company": source["company"], "posting_url": job["url"],
            "listing_url": source["url"], "application_url": job.get("application_url"),
            "first_seen": prior.get("first_seen", now), "last_seen": now, "listed_now": True,
            "document_text": text, "document_sha256": sha, "document_pages": None,
            "document_fetched_at": prior.get("document_fetched_at") if prior.get("document_sha256") == sha and sha
            else got.fetched_at,
            "retrieval_error": None if text else "the board gives no posting text for this job",
            "structured": job,
        }
    kept = []
    for u, prior in old.items():
        if u not in records:
            prior = dict(prior)
            prior["listed_now"] = False       # no longer on the board: kept, not deleted
            kept.append(prior)
    postings = list(records.values()) + kept
    write_json_atomic(out_file, {"source_id": source["id"], "company": source["company"], "listing_url": source["url"],
                                 "retrieved_at": now, "listing_sha256": got.sha256, "postings": postings})
    errors = sum(1 for p in records.values() if p["retrieval_error"])
    return RunResult("ok", f"{len(records)} postings read from the {PLATFORMS[platform]} board, {errors} without "
                           f"posting text, {len(kept)} no longer listed.", postings)
