"""Stage 3: filter normalized jobs into matches. Reads files only; no network, no AI.

 * Reads data/normalized/jobs.json and NEVER changes it.
 * Writes data/matches.json: every job is either a match or excluded, each with its reasons,
   so changing filters.toml never needs a re-fetch and you can always see why.
 * A missing closing date is "unknown", never "open". Only a stated date that has not passed is
   "open_until_date" (and even that only means the posting's own date has not passed).
 * A bad filters.toml stops the run before anything is written."""
import copy
import difflib
import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python older than 3.11
    tomllib = None

from .fetch import utcnow
from .relevance import focus_text, plain
from .storage import read_jobs, read_json, read_list, write_list

DEFAULTS = {
    "keywords": {"include": [], "include_in": ["title", "description"], "exclude_title": [], "exclude_anywhere": [],
                 "scope": "focused"},
    "location": {"include": [], "exclude": [], "unknown": "keep"},
    "employment": {"include": [], "exclude": [], "unknown": "keep"},
    "closing": {"expired": "drop", "unknown": "keep", "timezone": "America/Vancouver", "include_not_listed": False},
}
CHOICES = {("keywords", "scope"): ("focused", "full"), ("location", "unknown"): ("keep", "drop"), ("employment", "unknown"): ("keep", "drop"),
           ("closing", "expired"): ("drop", "keep"), ("closing", "unknown"): ("keep", "drop")}
STATUS_ORDER = {"open_until_date": 0, "unknown": 1, "expired": 2}
IGNORED_WHEN_COMPARING = {"generated_at", "evaluated_on"}   # these change daily without any real change


class FilterError(Exception):
    def __init__(self, messages):
        self.messages = [messages] if isinstance(messages, str) else list(messages)
        super().__init__("; ".join(self.messages))


# ------------------------------------------------------------------ configuration
def _suggest(word, options):
    close = difflib.get_close_matches(word, options, n=1)
    return f" Did you mean '{close[0]}'?" if close else f" Allowed: {', '.join(options)}."


def load_filters(path) -> dict:
    p = Path(path)
    if not p.exists():
        raise FilterError(f"{p.name} was not found.")
    if tomllib is None:
        raise FilterError("Reading filters.toml needs Python 3.11 or newer.")
    try:
        raw = tomllib.loads(p.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise FilterError(f"{p.name} is not valid: {e}")
    cfg, errors = copy.deepcopy(DEFAULTS), []
    for section, values in raw.items():
        if section not in DEFAULTS:
            errors.append(f"Unknown section [{section}]." + _suggest(section, list(DEFAULTS)))
            continue
        if not isinstance(values, dict):
            errors.append(f"[{section}] must be a section, not a single value.")
            continue
        for key, val in values.items():
            if key not in DEFAULTS[section]:
                errors.append(f"[{section}] has an unknown setting '{key}'." + _suggest(key, list(DEFAULTS[section])))
                continue
            default = DEFAULTS[section][key]
            if isinstance(default, list):
                if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
                    errors.append(f'[{section}] {key} must be a list of words in quotes, like ["a", "b"].')
                    continue
                val = [x.strip() for x in val]
            elif isinstance(default, bool):
                if not isinstance(val, bool):
                    errors.append(f"[{section}] {key} must be true or false (no quotes).")
                    continue
            elif (section, key) in CHOICES:
                if val not in CHOICES[(section, key)]:
                    errors.append(f"[{section}] {key} must be one of: "
                                  + ", ".join(f'"{c}"' for c in CHOICES[(section, key)]) + ".")
                    continue
            elif not isinstance(val, str) or not val.strip():
                errors.append(f"[{section}] {key} must be text in quotes.")
                continue
            cfg[section][key] = val
    bad = [x for x in cfg["keywords"]["include_in"] if x not in ("title", "description")]
    if bad or not cfg["keywords"]["include_in"]:
        errors.append('[keywords] include_in may only contain "title" and "description".')
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(cfg["closing"]["timezone"])
    except Exception:
        errors.append(f"[closing] timezone '{cfg['closing']['timezone']}' was not recognised "
                      '(examples: "America/Vancouver", "America/Edmonton", "UTC").')
    if errors:
        raise FilterError(errors)
    return cfg


def today_in(tz_name: str, now: datetime = None) -> date:
    """The calendar date in tz_name. `now` (a timezone-aware moment) is only for tests; normally it is the real clock.

    This date decides when a closing date has "passed": a job is closed only once its closing date is BEFORE this date.
    Most postings give a date and no time, so the posted day is treated as running to its very end in this zone. That is why
    filters.toml uses the LATEST employer zone (Pacific): a date-only deadline is then never counted as passed early."""
    from zoneinfo import ZoneInfo
    return (now.astimezone(ZoneInfo(tz_name)) if now else datetime.now(ZoneInfo(tz_name))).date()


# ------------------------------------------------------------------ matching
def find_terms(text: str, terms) -> list:
    """Whole words or phrases, any capitalisation: 'analyst' matches 'Crime Analyst' but not 'analytics'."""
    text = text or ""
    # A plain "is it in there at all" is about 50 times faster than the pattern, and rules out most words. With 31,000
    # postings that matters: the patterns alone took 40 seconds, in which another save could get in first (2026-12-22).
    low = plain(text) if terms else ""
    return [t for t in terms if (not t.isascii() or t.lower() in low)
            and re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", text, re.I)]


def closing_info(job: dict, today: date) -> dict:
    cd, note = job.get("closing_date"), job.get("closing_date_text")
    if not cd:
        return {"closing_status": "unknown", "days_left": None,
                "closing_note": f"no date; posting says: {note}" if note else None}
    days = (date.fromisoformat(cd) - today).days
    return {"closing_status": "expired" if days < 0 else "open_until_date", "days_left": days, "closing_note": None}


def evaluate(job: dict, cfg: dict, today: date) -> dict:
    """Checks every rule (does not stop at the first failure) so all reasons are visible."""
    reasons, flags, matched = [], [], []
    title, desc = job.get("title") or "", job.get("description") or ""
    k = cfg["keywords"]
    # What the keyword rules read: the title plus the job-specific parts of the posting (duties, qualifications...).
    # The saved posting itself is never changed. scope = "full" in filters.toml restores reading all of it.
    if k["scope"] == "focused":
        body, scope = focus_text(desc)
        body = body or ""
    else:
        body, scope = desc, ("full" if desc else "none")

    if k["include"]:
        scoped = "\n".join(t for t, name in ((title, "title"), (body, "description")) if name in k["include_in"])
        matched = find_terms(scoped, k["include"])
        if not matched:
            if "description" in k["include_in"] and not desc:
                # Without the posting text a mismatch can't be known. It is flagged, never dropped for it.
                flags.append("keywords_unchecked_no_text")
            else:
                reasons.append("keywords: none of " + ", ".join(k["include"]) + " found in " + " or ".join(k["include_in"]))
    hit = find_terms(title, k["exclude_title"])
    if hit:
        reasons.append(f"keywords: title contains excluded word '{hit[0]}'")
    hit = find_terms(title + "\n" + body, k["exclude_anywhere"])
    if hit:
        reasons.append(f"keywords: excluded word '{hit[0]}' appears in the posting")
    elif k["exclude_anywhere"] and not desc:
        flags.append("exclusions_unchecked_no_text")

    status_text = " ".join(x for x in (job.get("employment_status"), job.get("listing_section")) if x)
    for name, text, label, flag in (("location", job.get("location") or "", "location", "location_unknown"),
                                    ("employment", status_text, "employment type", "employment_type_unknown")):
        c = cfg[name]
        if not text:
            if c["unknown"] == "drop":
                reasons.append(f"{label}: not stated")
            else:
                flags.append(flag)
            continue
        hit = find_terms(text, c["exclude"])
        if hit:
            reasons.append(f"{label}: '{text}' contains excluded word '{hit[0]}'")
        if c["include"] and not find_terms(text, c["include"]):
            reasons.append(f"{label}: '{text}' matches none of " + ", ".join(c["include"]))

    info = closing_info(job, today)
    cl = cfg["closing"]
    if info["closing_status"] == "expired":
        if cl["expired"] == "drop":
            reasons.append(f"closed: closing date {job['closing_date']} has passed")
        else:
            flags.append("closing_date_passed")
    elif info["closing_status"] == "unknown":
        if cl["unknown"] == "drop":
            reasons.append("closing date not stated (unknown)")
        else:
            flags.append("closing_date_unknown")
    if not job.get("listed_now", True):
        if cl["include_not_listed"]:
            flags.append("no_longer_listed")
        else:
            reasons.append("no longer listed on the source page")
    if not job.get("description"):
        flags.append("no_document_text")
    if scope == "full_text_fallback" and matched:
        flags.append("keywords_matched_in_unfocused_text")
    return {"match": not reasons, "reasons": reasons, "flags": flags, "matched_terms": matched,
            "match_scope": scope, **info}


def _snapshot(job: dict, d: dict) -> dict:
    # days_left is deliberately not stored: it changes every day, which would rewrite the file daily.
    return {
        "job_key": job["job_key"], "source_id": job["source_id"], "title": job["title"], "company": job["company"],
        "location": job.get("location"), "employment_status": job.get("employment_status"),
        "listing_section": job.get("listing_section"), "salary_text": job.get("salary_text"),
        "closing_date": job.get("closing_date"), "closing_status": d["closing_status"],
        "closing_note": d["closing_note"], "posting_url": job["posting_url"],
        "application_email": job.get("application_email"), "first_seen": job["first_seen"],
        "matched_terms": d["matched_terms"], "match_scope": d["match_scope"], "flags": d["flags"],
    }


@dataclass
class FilterResult:
    wrote: bool = False
    evaluated_on: str = ""
    matches: list = field(default_factory=list)
    excluded: list = field(default_factory=list)


def run_filters(data_root, filters_path, today=None) -> FilterResult:
    root = Path(data_root)
    cfg = load_filters(filters_path)                 # raises before anything is written
    try:
        norm = read_jobs(root / "normalized" / "jobs.json")
    except (ValueError, OSError) as e:
        raise FilterError(f"data/normalized/jobs.json could not be read ({e}). Nothing was changed.")
    if norm is None:
        raise FilterError("No normalized jobs yet. Run:  python -m pipeline.cli normalize")
    try:
        today_d = date.fromisoformat(today) if today else today_in(cfg["closing"]["timezone"])
    except ValueError:
        raise FilterError(f"'{today}' is not a date. Use the form 2026-10-14.")

    matches, excluded = [], []
    for job in norm["jobs"]:
        d = evaluate(job, cfg, today_d)
        if d["match"]:
            matches.append(_snapshot(job, d))
        else:
            excluded.append({"job_key": job["job_key"], "title": job["title"], "reasons": d["reasons"],
                             "closing_status": d["closing_status"]})
    matches.sort(key=lambda m: m["first_seen"], reverse=True)
    matches.sort(key=lambda m: (STATUS_ORDER[m["closing_status"]], m["closing_date"] or ""))

    doc = {
        "generated_at": utcnow(), "evaluated_on": today_d.isoformat(),
        "filters_sha256": hashlib.sha256(repr(cfg).encode()).hexdigest()[:16], "filters": cfg,
        "counts": {"normalized": len(norm["jobs"]), "matches": len(matches), "excluded": len(excluded)},
        "matches": matches, "excluded": excluded,
    }
    out = root / "matches.json"
    try:
        old = read_list(out, "matches", "excluded")
    except (ValueError, OSError):
        old = None                                   # derived file: safe to regenerate
    strip = lambda d: {k: v for k, v in d.items() if k not in IGNORED_WHEN_COMPARING}
    same = old is not None and strip(old) == strip(doc)
    if not same:
        write_list(out, doc, "matches", "excluded")
    return FilterResult(wrote=not same, evaluated_on=today_d.isoformat(), matches=matches, excluded=excluded)
