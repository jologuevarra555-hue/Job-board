"""The job board: every saved job that is still listed and not closed, from every source, with its full posting text.

This is all Job Finder shows: the published site (scripts/build_site.py) and the Codespace page (python -m pipeline.web).
It reads data/normalized/jobs.json, which the Collect jobs workflow keeps up to date. No profile, no matching.
"""
import re
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .categories import category, read_lists
from .description import posting_text
from .filtering import DEFAULTS, load_filters, today_in
from .french import language, pay as french_pay
from .pay import pay, shown as pay_shown
from .locations import LOCAL, PROVINCES as PROVINCE_NAMES, resolve, work_fields
from .storage import read_jobs, read_json
from .urls import canonical
from .workers import spread

ROOT = Path(__file__).resolve().parent.parent
DISPLAY_ZONE = "America/Edmonton"      # the owner's time zone: every time shown on screen is Edmonton time
NAMES = {"vpd-civilian": "Vancouver Police (civilian)", "edmonton": "City of Edmonton", "alberta": "Government of Alberta",
         "calgary": "City of Calgary", "bissell": "Bissell Centre", "strathcona": "Strathcona County",
         "beaumont": "City of Beaumont", "grandeprairie": "City of Grande Prairie", "cfseu": "CFSEU-BC",
         "assembly": "Legislative Assembly of Alberta", "ahs": "Alberta Health Services", "camh": "CAMH",
         "gcjobs": "Government of Canada"}
SOURCE_CITY = {"edmonton": "Edmonton", "vpd-civilian": "Vancouver", "calgary": "Calgary",   # one city per source
               "bissell": "Edmonton", "strathcona": "Sherwood Park", "beaumont": "Beaumont", "grandeprairie": "Grande Prairie",
               "cfseu": "Surrey", "assembly": "Edmonton", "camh": "Toronto"}
VARIOUS = "Various / across Alberta"
PROVINCES = {"AB", "BC", "SK", "MB", "ON", "QC", "NB", "NS", "PE", "NL", "YT", "NT", "NU", "CANADA"}


# Jobs read from these sites are never shown, saved ones included (owner's decision, 2026-12-22): third parties post there and it is
# hard to tell which employers are real. See "Where jobs may come from" in docs/HANDOFF.md.
NOT_SHOWN_FROM = ("jobbank.gc.ca", "guichetemplois.gc.ca", "linkedin.com", "indeed.com")


class Refusal(Exception):
    pass


def from_open_board(url) -> bool:
    """Whether a job page is on one of the sites in NOT_SHOWN_FROM."""
    host = (urlsplit(url).hostname or "") if isinstance(url, str) else ""
    return any(host == d or host.endswith("." + d) for d in NOT_SHOWN_FROM)


def closing_zone(root) -> str:
    """The zone filters.toml uses to decide when a closing date has passed, so a job is "closed" at the same moment
    everywhere (the keyword filter and this board)."""
    try:
        return load_filters(Path(root) / "filters.toml")["closing"]["timezone"]
    except Exception:
        return DEFAULTS["closing"]["timezone"]


def get_today(arg=None, root=ROOT) -> date:
    if arg:
        try:
            return date.fromisoformat(arg)
        except ValueError:
            raise Refusal(f"'{arg}' is not a date. Use the form 2026-10-14.")
    try:
        return today_in(closing_zone(root))
    except Exception:
        return date.today()


def split_places(loc: str, source: str = "") -> list:
    """The towns a posting names, for the Location filter: 'Calgary, Edmonton or Red Deer' -> Calgary, Edmonton, Red Deer;
    'TD Tower, 10088 102 Avenue NW, Edmonton' -> Edmonton; 'Various Locations across Alberta' -> 'Various / across Alberta'."""
    if source in SOURCE_CITY:
        return [SOURCE_CITY[source]]
    loc = re.sub(r"\([^)]*\)?", " ", loc or "")
    out = []
    for b in re.split(r",|/|;|&|\bor\b|\band\b|\s[-–—]\s", loc):
        b = re.sub(r"\s+(AB|BC|SK|MB|ON|QC|NB|NS|PE|NL|YT|NT|NU)\.?$", "", b.strip(" .")).strip()
        if not b or re.search(r"\d", b) or b.upper() in PROVINCES or re.search(r"\b(building|tower|floor|office)\b", b, re.I):
            continue
        if re.search(r"\bvarious\b|\bremote\b|^alberta$|across alberta|^canada$", b, re.I):
            b = VARIOUS
        if len(b.split()) <= 4 and b not in out:
            out.append(b)
    return out or ([loc.strip()] if loc.strip() else [])


def load_jobs(root: Path, today: date, jobs_file=None) -> list:
    """Every saved job that is still listed, whose closing date has not passed and that is not from an open board."""
    path = Path(jobs_file) if jobs_file else Path(root) / "data" / "normalized" / "jobs.json"
    try:
        norm = read_jobs(path)
    except (ValueError, OSError) as e:
        raise Refusal(f"{path} could not be read ({e}). Nothing was changed.")
    if not norm:
        raise Refusal("No saved jobs yet. Wait for the next Collect jobs run (or run it from the Actions tab).")
    out = []
    records = norm["jobs"]
    if jobs_file is None and (Path(root) / "pipeline" / "browser_jobs.json").is_file():
        from .browser_feed import merge_browser_jobs
        sources = read_json(Path(root) / "sources.json", default=None) or {}
        configured = {s["id"]: s for s in sources.get("sources", [])}
        records = merge_browser_jobs(root, records, configured, today)
    for j in records:
        if not j.get("listed_now", True) or from_open_board(j.get("posting_url")):
            continue
        cd = j.get("closing_date")
        if cd and date.fromisoformat(cd) < today:
            continue
        out.append(j)
    return out


def _page(url):
    """Which job page an address opens, whatever its title or language part says: SuccessFactors ends in the job's number
    (/job/<any words>/608254017/), Workday in _<requisition>. Other addresses count as they are."""
    parts = urlsplit(canonical(url)) if safe_url(url) else None
    if not parts:
        return None
    last = parts.path.rstrip("/").rpartition("/")[2]
    number = re.fullmatch(r"\d{6,}", last) or (re.search(r"(?<=_)[A-Za-z]*-?\d[\w-]*$", last)
                                               if parts.netloc.endswith("myworkdayjobs.com") else None)
    return parts.netloc, number[0] if number else parts.path.rstrip("/") + "?" + parts.query


def without_copies(jobs: list, sources: dict) -> list:
    """GC Jobs also lists jobs of agencies that hire on a site of their own and only links there (Bank of Canada, CMHC).
    When that site is read as well, the job is shown once: the employer's own copy, which has the full posting."""
    lists_others = {sid for sid, s in sources.items() if s.get("links_vetted_by_source")}
    direct = {_page(j.get("posting_url")) for j in jobs if j.get("source_id") not in lists_others} - {None}
    return [j for j in jobs if j.get("source_id") not in lists_others or _page(j.get("application_url")) not in direct]


def safe_url(v) -> str:
    """A link the board may show: an absolute http(s) address with a host, and nothing else. A scraped page could
    carry javascript:, data: or vbscript: links (they run code when clicked) or addresses hidden with spaces and
    control characters; those become "" and the button is not drawn."""
    if not isinstance(v, str):
        return ""
    v = v.strip()
    if not v or len(v) > 2048 or re.search(r"[\x00-\x20\x7f<>\"'`\\]", v):
        return ""
    m = re.match(r"(?i)^https?://([^/?#]+)", v)
    if not m or "@" in m.group(1):          # user@host addresses disguise where a link really goes
        return ""
    return v


def _text(v):
    return v.strip() if isinstance(v, str) and v.strip() else ""


def _salary(saved: str, text: str, lang: str) -> str:
    """The pay shown for a job: what its employer's site gave, or else the pay its text names (french.py, pay.py). Words without any
    amount in the site's pay field ("Subject to Qualifications") stay only when the text names no pay either."""
    given = saved if "$" in saved else pay_shown(saved)
    if given:
        return given
    return (french_pay(text) if lang else "") or (pay(text) if lang != "fr" else "") or saved


def _job(j: dict) -> dict:
    fields = work_fields(_text(j.get("description")))
    regions, unresolved = resolve(*(_text(j.get(field)) for field in
                                  ("source_id", "location", "description", "posting_url", "title")), fields=fields)
    text = posting_text(_text(j.get("description")))
    lang = language(_text(j.get("title")), text)
    job = {
        "key": j["job_key"], "title": _text(j.get("title")) or "(no title)", "company": _text(j.get("company")),
        "source": j.get("source_id") or "", "location": "; ".join(fields) or _text(j.get("location")),
        "regions": regions, "unresolved": unresolved,
        "places": list(dict.fromkeys(city for towns in regions.values() for city in towns)),
        "employment": _text(j.get("employment_status")), "salary": _salary(_text(j.get("salary_text")), text, lang),
        "department": _text(j.get("division")), "closing_date": j.get("closing_date"),
        "closing_text": _text(j.get("closing_date_text")), "first_seen": (j.get("first_seen") or "")[:10],
        "url": safe_url(j.get("posting_url")), "apply_url": safe_url(j.get("application_url")),
        "email": _text(j.get("application_email")), "description": text,
    }
    if lang == "fr":                 # the board marks it "French"
        job["lang"] = "fr"
    return job


def _entry(j: dict, known: tuple) -> tuple:
    """(the job as the board shows it, None), or (None, why it is left out)."""
    from .trust import check_job
    srcs, bad_sources = known
    sid = j.get("source_id") or ""
    verdict, reasons = check_job(j, srcs.get(sid, {}))
    if sid in bad_sources:
        verdict, reasons = "hide", [f"the site failed the check: {'; '.join(bad_sources[sid])}"]
    if verdict == "hide":
        return None, {"title": _text(j.get("title")), "source": sid, "url": safe_url(j.get("posting_url")), "reasons": reasons}
    x = _job(j)
    if "browser_observation" in j.get("warnings", []):
        x["browser_checked"] = j["retrieved_at"]
    if reasons:
        x["check"] = reasons
    return x, None


def build_board(root: Path = ROOT, today=None, jobs_file=None, workers=1) -> dict:
    """The board. Jobs that fail the scam check (pipeline/trust.py) are left out and listed in "hidden"; jobs with a
    weaker warning carry "check" (the reasons), shown as "Check before applying". Working out tens of thousands of jobs
    takes minutes: with workers=None, every processor of the computer takes a share (pipeline/workers.py)."""
    from .trust import check_source
    today = today or get_today(None, root)
    srcs = {s["id"]: s for s in (read_json(Path(root) / "sources.json", default=None) or {}).get("sources", [])}
    bad_sources = {sid: p for sid, s in srcs.items() if (p := check_source(s))}
    entries = spread(_entry, without_copies(load_jobs(Path(root), today, jobs_file), srcs), (srcs, bad_sources), workers)
    out = [x for x, _ in entries if x]
    hidden = [left_out for _, left_out in entries if left_out]
    out.sort(key=lambda x: (x["closing_date"] or "9999-12-31", x["title"].lower()))
    counts = {}
    for x in out:
        counts[x["source"]] = counts.get(x["source"], 0) + 1
    sources = read_json(Path(root) / "sources.json", default=None) or {}
    enabled = [s["id"] for s in sources.get("sources", []) if s.get("enabled")]
    ids = enabled + sorted(set(counts) - set(enabled))
    lists = read_lists(root)
    kinds = {s: category(srcs.get(s, {}), lists) for s in ids}
    return {
        "kind": "board", "made": datetime.now(ZoneInfo(DISPLAY_ZONE)).strftime("%Y-%m-%d %H:%M"), "today": today.isoformat(),
        "count": len(out), "with_text": sum(1 for x in out if x["description"]),
        "sources": [{"id": s, "name": NAMES.get(s) or srcs.get(s, {}).get("company") or s, "count": counts.get(s, 0),
                     "category": kinds[s] or "private", **({"homeTown": LOCAL[s][-2:] + "|" + LOCAL[s][:-3]} if s in LOCAL else {})}
                    for s in ids],
        "unsorted": [s for s in ids if not kinds[s]],          # employers whose category nobody has said yet
        "provinces": PROVINCE_NAMES,
        "locations": sorted({p for x in out for p in x["places"]}, key=lambda p: (p == VARIOUS, p)),
        "jobs": out,
        "hidden": hidden,
    }
