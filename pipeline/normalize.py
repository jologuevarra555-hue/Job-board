"""Stage 2: turn raw retrieved postings (data/raw/*/postings.json) into validated job records
(data/normalized/jobs.json). Reads files only: no network, so it cannot fail because a site is down,
and it never modifies the raw data.

Safety rules:
 * A source whose raw file is missing or unreadable keeps its previous normalized records.
 * A record that fails validation is written to rejected.json, never silently dropped;
   if an older valid version exists it is kept. "listed_now": false there marks an old copy of a job that is closed anyway
   (Circle K, 2026-12-23: ten addresses saved with a hidden space): listed, but no reason to call the run a failure.
   "not_read": true marks a job without a name because its page could not be read: the same.
 * jobs.json is rewritten only when its contents actually change. It holds no posting texts (storage.read_jobs adds them).
 * This board is for jobs in Canada: a job whose every place is clearly abroad (abroad.py) is left out of jobs.json. Its raw
   record stays, and the run says how many were left out and whose they are.
 * A job address saved for two employers is shown once (once_each).
 * A posting its employer's "skip_titles" leaves out (left_out.py) is not in jobs.json either, whichever reader saved it.
 * A paused source ("enabled": false) keeps its saved jobs: its raw file is still read, and having none is not an error."""
import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from html import unescape
from pathlib import Path

from .abroad import abroad, places_here
from .extract import check_fields, extract_fields, french_closing
from .fetch import utcnow
from .left_out import left_out
from .storage import PostingTexts, read_json, read_list, with_texts, without_texts, write_jobs, write_json_atomic
from .validate import validate_job

EXTRACTOR_VERSION = 2
GAP_FIELDS = ("source_job_id", "employment_status", "location", "salary_text", "closing_date", "application_email")


@dataclass
class NormalizeResult:
    total: int = 0
    wrote: bool = False
    problems: list = field(default_factory=list)
    rejected: list = field(default_factory=list)
    abroad: dict = field(default_factory=dict)      # {source id: how many of its jobs are outside Canada}


def _year_typo(posted, closing) -> bool:
    """A deadline nine months or more before the day the job was posted: the employer typed the old year ("closes January 4,
    2026", posted December 17, 2026). The date is then not used, or the job would be hidden as closed; the employer's words
    stay. A deadline shortly before the posting date can be a real one on a job that was posted again."""
    try:
        return (date.fromisoformat(str(posted)[:10]) - date.fromisoformat(closing)).days >= 270
    except (TypeError, ValueError):
        return False


def _old_year(first_seen, closing) -> bool:
    """The same slip when the posting has no date of its own: "closes January 5, 2026", first seen on December 21, 2026. Only when one year
    later is at most five weeks ahead: with any other old deadline (March 2026) it is a posting nobody took down."""
    try:
        return 330 <= (date.fromisoformat(str(first_seen)[:10]) - date.fromisoformat(closing)).days <= 366
    except (TypeError, ValueError):
        return False


def _no_deadline(posted, closing) -> bool:
    """A deadline 20 years or more after the job was posted is a site's way to say that it has none (Accor: 100 years to the
    second). GC Jobs' inventories really stay open for some years, so only such a date is left out."""
    try:
        start = date.fromisoformat(str(posted)[:10]) if posted else date.today()
        return (date.fromisoformat(closing) - start).days >= 20 * 365
    except (TypeError, ValueError):
        return False


def build_job(p: dict, source: dict, raw_meta: dict) -> dict:
    text = p.get("document_text") or None
    st = p.get("structured")
    if st:
        # Sources that publish their fields as data (City of Edmonton): used as given, nothing is guessed from text.
        fields = {"source_job_id": p.get("source_job_id"), "employment_status": st.get("employment_status"),
                  "division": st.get("department"), "unit": st.get("classification"),
                  "salary_text": st.get("salary_text"), "closing_date": st.get("closing_date"),
                  "closing_date_text": st.get("closing_date_text"), "application_email": None,
                  "document_location": st.get("location")}
        if st.get("work_address") and re.fullmatch(r"\d+ possible locations", st.get("location") or "", re.I):
            fields["document_location"] = st["work_address"]      # National Bank: read before avature.py used the towns its page names
        fields = {k: None if isinstance(v, str) and not v.strip() else v for k, v in fields.items()}   # blank = not given
        if text and not fields["closing_date"] and not fields["closing_date_text"]:      # "Date limite pour postuler : 8 janvier 2027"
            fields["closing_date"], fields["closing_date_text"] = french_closing(text)
        if _year_typo(st.get("posted_date"), fields["closing_date"]) or (
                not st.get("posted_date") and _old_year(p.get("first_seen"), fields["closing_date"])):
            fields["closing_date_text"] = fields["closing_date_text"] or fields["closing_date"]
            fields["closing_date"] = None
        if _no_deadline(st.get("posted_date"), fields["closing_date"]):
            fields["closing_date"] = fields["closing_date_text"] = None
        by = {k: "structured" for k, v in fields.items() if v and k != "document_location"}
    else:
        fields, by = extract_fields(text)
    location, basis = fields.pop("document_location"), None
    if location:
        basis = "structured" if st else "document"
    elif source.get("default_location"):
        location, basis = source["default_location"], "source_config"
    warnings = []
    if text is None:
        warnings.append("no_document_text")
    warnings.extend(f"check_{k}" for k in check_fields(fields))
    if p.get("retrieval_error"):
        warnings.append(f"retrieval_error: {p['retrieval_error']}")
    job = {
        "job_key": p["canonical_url"],
        "source_id": source["id"],
        "source_job_id": fields["source_job_id"],
        "title": unescape(p["title"]) if p["title"] else p["title"],       # AtkinsRéalis: "Ing&#233;nieur(e)"
        "company": source["company"],
        "location": location,
        "location_basis": basis,
        "listing_section": p.get("section"),
        "employment_status": fields["employment_status"],
        "division": fields["division"],
        "unit": fields["unit"],
        "salary_text": fields["salary_text"],
        "closing_date": fields["closing_date"],
        "closing_date_text": fields["closing_date_text"],
        "application_email": fields["application_email"],
        "application_url": p.get("application_url"),
        "posting_url": p["posting_url"],
        "source_url": p["listing_url"],
        "description": text,
        "text_hash": hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None,
        "first_seen": p["first_seen"],
        "last_seen": p["last_seen"],
        "listed_now": bool(p.get("listed_now", True)),
        "retrieved_at": p.get("document_fetched_at") or raw_meta.get("retrieved_at"),
        "extracted_by": {**by, **({"location": basis} if basis else {})},
        "extractor_version": EXTRACTOR_VERSION,
    }
    if p.get("withheld"):
        job["withheld"] = p["withheld"]["reasons"]            # pipeline/injection.py; trust.check_job keeps it off the board
    values = {**job, "location": location}
    job["gaps"] = [k for k in GAP_FIELDS if not values.get(k)]
    job["warnings"] = warnings
    return job


def _not_read_yet(p, errors) -> bool:
    """A job whose only fault is that it has no name yet, because its page or document could not be read (a dead link on the
    careers page, 2026-12-28). It waits for its page; the reading step already reports why."""
    return errors == ["title must be non-empty text"] and not p.get("document_text") and bool(p.get("retrieval_error"))


def skipped_place(source, location) -> bool:
    """Whether every place of the job fits the employer's "skip_locations", its own names for places abroad ("Cripple Creek & Victor",
    "NFS VALMONTONE"). The Workday reader leaves such jobs out of the list; here it also counts for jobs saved before."""
    pattern = source.get("skip_locations")
    places = [p.strip() for p in (location or "").split(";") if p.strip()]
    return bool(pattern and places) and all(re.search(pattern, p, re.I) for p in places)


def once_each(jobs, sources) -> list:
    """Each address once. Two employers can share one hiring site: jobs.exxonmobil.com lists Imperial's 22 jobs, which Imperial's
    own part of it (/Imperial) has too (2026-12-22). The job stays with the employer whose "url" is nearest to its address,
    else with the one that comes first in sources.json."""
    home = {s["id"]: str(s.get("url") or "") for s in sources}

    def near(j):
        url = home.get(j["source_id"], "")
        return len(url) if url and j["posting_url"].startswith(url) else 0
    kept = {}
    for j in jobs:
        old = kept.get(j["job_key"])
        if old is None or near(j) > near(old):
            kept[j["job_key"]] = j
    return [j for j in jobs if kept[j["job_key"]] is j]


def normalize_all(data_root, sources, *, now=utcnow) -> NormalizeResult:
    root = Path(data_root)
    out_file = root / "normalized" / "jobs.json"
    saved, texts = (read_list(out_file, "jobs", whole=False) or {}).get("jobs", []), PostingTexts(root)
    existing = with_texts(saved, texts)
    by_key = {j["job_key"]: j for j in existing}
    result = NormalizeResult()
    fresh, ok_sources = [], set()

    for src in sources:
        try:
            raw = read_json(root / "raw" / src["id"] / "postings.json", default=None)
        except (ValueError, OSError) as e:
            result.problems.append(f"{src['id']}: raw file unreadable ({e}). Kept its previous records.")
            continue
        if raw is None:
            # A source that has never been collected yet (new, or its first fetch failed) is not a problem here: the
            # fetch step already reports why. Its jobs simply appear once a fetch works.
            print(f"note: {src['id']}: no jobs collected yet.")
            continue
        built = []
        for p in raw.get("postings", []):
            if isinstance(p, dict) and left_out(src, p.get("title")):
                continue
            try:
                job = build_job(p, src, raw)
                errors = validate_job(job)
            except (KeyError, TypeError) as e:
                job, errors = None, [f"raw record is missing {e}"]
            if errors:
                key = (p or {}).get("canonical_url")
                closed = {} if (p or {}).get("listed_now", True) else {"listed_now": False}
                if _not_read_yet(p, errors):
                    closed["not_read"] = True
                result.rejected.append({"job_key": key, "source_id": src["id"], "errors": errors, **closed})
                if key in by_key:
                    built.append(by_key[key])      # keep the older valid version
                continue
            if abroad(job["location"]) or skipped_place(src, job["location"]):
                result.abroad[src["id"]] = result.abroad.get(src["id"], 0) + 1
                continue
            job["location"] = places_here(job["location"])
            built.append(job)
        ids = {}
        for j in built:
            if j["source_job_id"]:
                ids.setdefault(j["source_job_id"], []).append(j)
        for same in ids.values():
            if len(same) > 1:
                for j in same:
                    w = "same_source_job_id_as_another_posting"
                    if w not in j["warnings"]:
                        j["warnings"].append(w)
        fresh += built
        ok_sources.add(src["id"])

    if result.abroad:
        print(f"note: {sum(result.abroad.values())} jobs outside Canada are not shown: "
              + ", ".join(f"{i} {n}" for i, n in sorted(result.abroad.items(), key=lambda x: -x[1])))
    retained = [j for j in existing if j["source_id"] not in ok_sources]
    final = once_each(fresh + retained, sources)
    if len(final) < len(fresh) + len(retained):
        print(f"note: {len(fresh) + len(retained) - len(final)} jobs saved for two employers with the same address are shown once.")
    result.total = len(final)
    slim = without_texts(final, texts)
    if slim != saved:
        write_jobs(out_file, {"generated_at": now(), "extractor_version": EXTRACTOR_VERSION, "jobs": slim})
        result.wrote = True
    rej_file = root / "normalized" / "rejected.json"
    old_rej = read_json(rej_file, default=None)
    if result.rejected or old_rej:
        if result.rejected != (old_rej or []):
            write_json_atomic(rej_file, result.rejected)
    return result
