"""Saving step shared by the collectors whose job list is spread over several pages or comes as data (CFSEU-BC, Legislative
Assembly of Alberta, Alberta Health Services, CAMH, GC Jobs). Each of those modules reads its site and hands over:

  rows   one dict per job on the job list, every page of it:
           {"url", "job_id", "title", and whatever the list itself says: "location", "department", "category",
            "employment_status", "salary_text", "closing_date", "closing_text", "posted_date", "application_url",
            and "text" when the list already carries the whole posting (then no job page is opened);
            "title_from_address": True when the title is only a guess from the web address, until the page is read;
            "posting_url" when visitors must open the job somewhere else than "url", which stays the job's key
            (McMaster's job pages only open from its list)}
  read   a function (row) -> {"title", "location", ..., "text", "application_url"} that opens and reads one job page;
         it raises FetchError or ParseError.

The rules are the ones html_pages.py uses for the other careers sites:
 * The job list is the source of truth for "is it listed". A job missing from a list that was read in full is marked no
   longer listed (kept, never deleted). If the list suddenly holds less than half the jobs of last time (and there were at
   least 10), it is not trusted for that, and the run says why.
 * A job page is opened when the job is new, when the saved copy is older than refresh_hours, when the list shows a new
   closing date, or when the last attempt failed. At most max_pages job pages are opened in one run (sources.json
   "max_pages_per_run"), oldest-needed first, so a large site fills in over a few runs instead of making one run too long.
   A job waiting for its page shows what the list says until then.
 * A failed job page keeps the previously saved text; the failure is recorded, never treated as "the job closed".
 * Optional sources.json "list_changed": the day and time ("2026-12-23T02:00") an entry's list was made shorter on purpose, by a
   better filter for Canada. The first count after it is not compared with the one before, else the old jobs would stay for ever.
 * Optional sources.json "skip_titles": a pattern (upper or lower case alike) for jobs that are never opened or saved, such as
   postings that describe the one person with a disability who would be supported."""
import hashlib
import re
from datetime import datetime, timedelta
from pathlib import Path

from ..budget import exhausted
from ..fetch import DEFAULT_REFRESH_HOURS, FetchError, utcnow
from ..htmltext import INVISIBLE
from ..left_out import left_out
from ..storage import read_json, write_json_atomic

MAX_CHARS = 60_000
FIELDS = ("title", "category", "employment_status", "department", "classification", "location", "salary_text",
          "posted_date", "closing_date", "closing_date_text")


class ParseError(Exception):
    pass


class Elsewhere(Exception):
    """Raised by a "read" function: the job's page was read and places it outside the wanted countries."""
    def __init__(self, countries):
        super().__init__("outside the wanted countries: " + (", ".join(countries) or "none named"))
        self.countries = countries


def _age_hours(iso, now_iso):
    try:
        return (datetime.fromisoformat(now_iso) - datetime.fromisoformat(iso)) / timedelta(hours=1)
    except (TypeError, ValueError):
        return None


def _structured(row: dict) -> dict:
    st = {k: row.get(k) for k in FIELDS}
    st["closing_date_text"] = row.get("closing_text") or row.get("closing_date_text")
    st["source_job_id"] = row.get("job_id")
    return st


def _merge(old: dict, new: dict) -> dict:
    """The job page's fields, with anything it leaves empty taken from the list."""
    out = dict(old)
    out.update({k: v for k, v in new.items() if v not in (None, "")})
    return out


def save(source, out_root, rows, *, read=None, listing_sha=None, complete=True, limit=None, parse_errors=(),
         note=""):
    """Saves this run's jobs and returns a RunResult. complete=False means the list may be missing some jobs (a page of
    it failed): then nothing is marked no longer listed. "skip_titles" in sources.json is a pattern (upper or lower case
    alike) for jobs that are never read or saved, such as "(INTERNAL APPLICANTS ONLY)"."""
    from ..run import RunResult      # imported here to avoid a circular import
    rows = [r for r in rows if not left_out(source, r.get("title"))]
    out_dir = Path(out_root) / "raw" / source["id"]
    out_file = out_dir / "postings.json"
    existing = read_json(out_file, default=None) or {}
    old = {p["canonical_url"]: p for p in existing.get("postings", [])}
    refresh = float(source.get("refresh_hours", DEFAULT_REFRESH_HOURS))
    max_pages = int(source.get("max_pages_per_run", 10_000))
    now = utcnow()
    before = existing.get("listing_count") or 0
    changed = str(source.get("list_changed") or "")
    recounted = str(existing.get("recounted_at") or "") >= changed       # the shorter list was already counted once
    if not recounted:
        before = 0
    trusted = complete and not (before >= 10 and len(rows) < before / 2)
    errors_type = (FetchError, ParseError) + tuple(parse_errors)

    todo = rows[:limit] if limit else rows
    # which job pages to open this run: new jobs first, then the ones whose saved copy is oldest
    def needs(r):
        p = old.get(r["url"], {})
        if r.get("text") or read is None:
            return None
        age = _age_hours(p.get("document_checked_at") or p.get("document_fetched_at"), now)
        # a saved "Job 26000583" is no title: Bayshore's list has only numbers, and until 2026-12-23 they replaced the real titles
        changed = (p.get("listing_row") or {}).get("closing_text") != r.get("closing_text") or (
            bool(r.get("title_from_address")) and p.get("title") == f"Job {r.get('job_id')}")
        if p.get("document_text") and not p.get("retrieval_error") and age is not None and age < refresh and not changed:
            return None
        return (0 if not p else 1 if p.get("retrieval_error") or changed else 2, -(age or 0))
    queue = sorted((r for r in todo if needs(r) is not None), key=needs)
    to_open = {r["url"] for r in queue[:max_pages]}
    waiting = len(queue) - len(to_open)

    records, opened, failed = {}, 0, 0
    stopped = False

    def persist(final):
        # Interrupted batches retain every previously known posting and the last trusted count.
        kept = []
        for url, prior in old.items():
            if url not in records and not left_out(source, prior.get("title")):
                gone = final and trusted and not limit
                if gone and not prior.get("title"):      # a copy that never had a name can never be shown: it only fails the checks
                    continue
                kept.append(dict(prior, listed_now=False) if gone else prior)
        postings = list(records.values()) + kept
        write_json_atomic(out_file, {
            "source_id": source["id"], "company": source["company"], "listing_url": source["url"],
            "retrieved_at": now, "listing_sha256": listing_sha if final else existing.get("listing_sha256"),
            "listing_count": len(rows) if final and trusted and not limit else existing.get("listing_count") or 0,
            **({"recounted_at": existing.get("recounted_at") if recounted or not (final and trusted) or limit else now} if changed else {}),
            "postings": postings,
        })
        return postings

    for r in todo:
        url = r["url"]
        prior = old.get(url, {})
        if r.get("title_from_address") and prior.get("document_text") and prior.get("title"):
            r = dict(r, title=prior["title"])        # the job page gave the real title: an address must not replace it
        previous = prior.get("structured") or {}
        st = _merge(previous, _structured(r))
        # A Workday list can say "10 Locations" after the detail page named all ten.
        # Retain the detail until the next successful read, including on rate limits.
        summary = r"\d+\+? locations?"
        if (previous.get("location") and re.fullmatch(summary, r.get("location") or "", re.I)
                and not re.fullmatch(summary, previous["location"], re.I)):
            st["location"] = previous["location"]
        rec = {
            "canonical_url": url, "source_job_id": r.get("job_id") or prior.get("source_job_id"),
            "title": INVISIBLE.sub("", r.get("title") or "") or prior.get("title"), "section": r.get("category") or r.get("department"),
            "company": source["company"], "posting_url": r.get("posting_url") or url, "listing_url": source["url"],
            "application_url": r.get("application_url") or prior.get("application_url"),
            "first_seen": prior.get("first_seen", now), "last_seen": now, "listed_now": True,
            "document_text": prior.get("document_text"), "document_sha256": prior.get("document_sha256"),
            "document_pages": None, "document_fetched_at": prior.get("document_fetched_at"),
            "retrieval_error": prior.get("retrieval_error"), "structured": st,
            "listing_row": {"closing_text": r.get("closing_text")},
        }
        if prior.get("document_checked_at"):
            rec["document_checked_at"] = prior["document_checked_at"]
        text = r.get("text")
        reading = text is None and url in to_open
        if reading and exhausted():
            stopped = True
            break
        if reading:
            opened += 1
            try:
                job = dict(read(r))
                text = (job.pop("text", None) or "").strip()
                rec["application_url"] = job.pop("application_url", None) or rec["application_url"]
                rec["title"] = INVISIBLE.sub("", job.get("title") or "") or rec["title"]
                rec["structured"] = _merge(st, job)
                rec["retrieval_error"] = None if text else "the job page has no posting text"
            except errors_type as e:
                failed += 1
                rec["retrieval_error"] = str(e)      # previous text, if any, is kept
        if text:
            text = text.strip()[:MAX_CHARS]
            sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if sha != rec["document_sha256"] or not rec["document_fetched_at"]:
                rec["document_fetched_at"] = now
                rec.pop("document_checked_at", None)
            elif reading:
                # The content date stays accurate. A successful recheck resets the refresh clock.
                rec["document_checked_at"] = now
            rec.update(document_text=text, document_sha256=sha)
            if r.get("text"):
                rec["retrieval_error"] = None
        elif not rec["document_text"] and not rec["retrieval_error"]:
            rec["retrieval_error"] = "posting text not read yet"
        records[url] = rec
        if reading and opened % 25 == 0 and opened < len(to_open):
            persist(False)

    postings = persist(not stopped)
    if stopped:
        return RunResult("fetch_failed", f"Time budget reached. Saved {opened} detail attempts, kept earlier jobs.", postings)
    no_text = sum(1 for p in records.values() if not p["document_text"])
    msg = f"{len(records)} postings listed, {opened} job pages read ({failed} failed), {no_text} still without text"
    if waiting:
        msg += f", {waiting} waiting for the next run (max_pages_per_run)"
    msg += f", {sum(1 for p in postings if not p['listed_now'])} no longer listed."
    if not complete:
        msg += " Part of the job list could not be read, so nothing was marked as no longer listed."
    elif not trusted:
        msg += (f" WARNING: the list shows {len(rows)} jobs, less than half of the {before} listed last time, so nothing "
                "was marked as no longer listed.")
    return RunResult("ok", msg + (f" {note}" if note else ""), postings)


def save_in_countries(source, out_root, rows, *, read, wanted, lastmods=None, parse_errors=(), one_per_requisition=False, **kw):
    """save() for a list that does not say where a job is, of an employer that also hires abroad (RBC, Teck). Only jobs
    whose page was read and found in a wanted country are kept on the board. The others (read raises Elsewhere) are
    remembered in elsewhere.json and not read again while they stay listed; with lastmods ({url: the sitemap's time for
    it}) not until the site changes them. A job listed once in English and once in French (CN: same "requisition", another
    "language" on the job page) is shown once, in English; the copy is remembered there too, as long as the English one
    stays listed. A job in French only is shown. "one_per_requisition": a job listed once for each of its towns (Stantec) is
    shown once too: the English address first, then the one saved longest. Its places are those of all its addresses ("read"
    gives each address its "own_location")."""
    out_dir = Path(out_root) / "raw" / source["id"]
    elsewhere_file, out_file = out_dir / "elsewhere.json", out_dir / "postings.json"
    listed = {r["url"] for r in rows}
    elsewhere = {u: v for u, v in (read_json(elsewhere_file, default=None) or {}).items()
                 if u in listed and v.get("copy_of", u) in listed
                 and (lastmods is None or v.get("sitemap_lastmod") == lastmods[u])}
    found = {}

    def checked(row):
        try:
            return read(row)
        except Elsewhere as e:
            found[row["url"]] = {"countries": e.countries}
            if lastmods is not None:
                found[row["url"]]["sitemap_lastmod"] = lastmods.get(row["url"])
            raise

    result = save(source, out_root, [r for r in rows if r["url"] not in elsewhere], read=checked,
                  parse_errors=(Elsewhere, *parse_errors), **kw)
    saved = read_json(out_file, default=None) or {}
    facts = {p["canonical_url"]: p.get("structured") or {} for p in saved.get("postings", []) if p.get("listed_now")}
    english = {st["requisition"]: u for u, st in facts.items() if st.get("requisition") and st.get("language") == "en"}
    copies = {u: {"copy_of": english[st["requisition"]]} for u, st in facts.items()
              if st.get("language") not in (None, "en") and st.get("requisition") in english}
    if one_per_requisition:
        since = {p["canonical_url"]: p.get("first_seen") or "" for p in saved.get("postings", [])}
        shown = {}
        for u in sorted(facts, key=lambda u: (facts[u].get("language") == "fr", since[u])):
            if facts[u].get("requisition"):
                shown.setdefault(facts[u]["requisition"], u)
        copies = {u: {"copy_of": shown[st["requisition"]], "location": st.get("own_location")} for u, st in facts.items()
                  if st.get("requisition") and shown[st["requisition"]] != u}
    elsewhere.update(found)
    elsewhere.update(copies)
    write_json_atomic(elsewhere_file, elsewhere)
    here = [p for p in saved.get("postings", []) if p["canonical_url"] not in elsewhere]
    if one_per_requisition:
        towns = {}
        for v in elsewhere.values():
            if v.get("location"):
                towns.setdefault(v.get("copy_of"), []).append(v["location"])
        for p in here:
            own = (p.get("structured") or {}).get("own_location")
            if own:
                every = [t for w in [own, *sorted(towns.get(p["canonical_url"], []))] for t in w.split("; ")]
                p["structured"]["location"] = "; ".join(dict.fromkeys(every))
    keep = [p for p in here if p.get("document_text") or p.get("document_fetched_at") or p.get("withheld")]
    # their country is not known yet: not shown, tried again next run, and named so that a layout change is noticed
    unread = [p for p in here if p not in keep]
    saved["postings"] = keep
    # the next run's list is without the jobs just left off: that must not look like "half the list is gone"
    saved["listing_count"] = max(0, (saved.get("listing_count") or 0) - len(found) - len(copies))
    write_json_atomic(out_file, saved)
    result.postings = keep
    twins = sum("copy_of" in v for v in elsewhere.values())
    result.message += (f" {len(elsewhere) - twins} jobs outside {', '.join(wanted)} left off ({len(found)} found this run, "
                       f"counted as failed above)" + (f", and {twins} {'copies for other towns' if one_per_requisition else 'French copies'}" if twins else "") + f". Shown: {len(keep)}.")
    if unread:
        result.message += (f" {len(unread)} could not be read and are not shown yet, such as {unread[0]['canonical_url']}: "
                           f"{unread[0].get('retrieval_error')}.")
    return result


def polite(get_fn, robots_fn, sleep, delay):
    """A GET that checks robots.txt and waits `delay` seconds between requests."""
    count = [0]

    def get(url, **kw):
        if not robots_fn(url):
            raise FetchError(f"{url}: blocked by robots.txt")
        if count[0]:
            sleep(delay)
        count[0] += 1
        return get_fn(url, **kw)
    get.count = count
    return get
