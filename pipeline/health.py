"""Collection health for the owner's private dashboard: how each employer's collection is doing, how complete the
board is, and what to check next.

The same checks as the "Collection health" page that runs only on the owner's PC (admin_dashboard, made with Codex),
moved here so the private dashboard can show them from anywhere. scripts/build_site.py writes the result as
health.json next to board.json; the private dashboard reads it from there.

Reads only files already in this repository (sources.json, data/raw, data/normalized/jobs.json, the browser feed),
which are public anyway. No network, no job text, no personal details. Times are ISO strings in UTC; the dashboard
shows them in Edmonton time. Nothing in the output is the build time, so an unchanged collection gives an unchanged
file (scripts/site_changed.py then skips the upload).
"""
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import board
from .storage import read_list

STATES = ("Failed", "Rate-limited", "Partial", "Stale", "Unknown", "Waiting", "Healthy", "Paused")
CALM = ("Healthy", "Paused", "Waiting")
ACTIONS = {
    "Unknown": "Check the last Collect jobs summary for this source.",
    "Rate-limited": "Let the cooldown pass before asking for more pages.",
    "Waiting": "Nothing to do; it is read again after the wait.",
    "Partial": "Compare with the last Collect jobs summary.",
    "Stale": "Check whether the daily collection reached this source.",
    "Paused": "Confirm it should stay off.",
    "Healthy": "No action needed.",
    "Failed": "Read this source in the Collect jobs summary.",
}
STALE = timedelta(hours=48)
LIMITED = re.compile(r"\b429\b|asked to slow down", re.I)
SOURCE_ID = re.compile(r"[a-z0-9-]+")


def instant(value):
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError, OverflowError, TypeError):
        return None
    return t.astimezone(timezone.utc) if t.tzinfo else None


def stamp(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def read(path):
    try:
        obj = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return None
    return obj if isinstance(obj, dict) else None


def number(v):
    return v if type(v) is int and v >= 0 else None


def records(obj, field, key):
    """The list obj[field] when every item is an object with a non-empty string key, else None (unknown)."""
    items = obj.get(field) if obj else None
    if isinstance(items, list) and all(isinstance(p, dict) and isinstance(p.get(key), str) and p[key] for p in items):
        return items
    return None


def feed(root, s, now):
    """One source's health from its saved files."""
    sid = s["id"]
    folder = Path(root) / "data" / "raw" / sid
    raw = read(folder / "postings.json") or {}
    posts = records(raw, "postings", "canonical_url")
    if raw.get("source_id", sid) != sid:
        posts = None
    saved = instant(raw.get("retrieved_at")) if posts is not None else None
    cooldown = instant((read(folder / "cooldown.json") or {}).get("not_before"))
    errors = [str(p["retrieval_error"]) for p in posts or [] if p.get("retrieval_error")]
    missing = sum(not str(p.get("document_text") or "").strip() for p in posts or [])
    limited = any(LIMITED.search(e) for e in errors)
    incomplete = raw.get("listing_complete") is False or raw.get("listing_count") == 0
    if not s.get("enabled", True):
        state, issue = "Paused", "Turned off in source settings"
    elif cooldown and cooldown > now:
        state, issue = "Waiting", "Cooling down after a rate limit"
    elif posts is None or not saved or saved > now:
        state, issue = "Unknown", "No readable saved file"
    elif now - saved > STALE:
        state, issue = "Stale", "Last saved over 48 hours ago"
    elif limited:
        state, issue = "Rate-limited", "The site asked us to slow down"
    elif not posts or incomplete or missing or errors:
        state = "Partial"
        issue = ("Empty job list" if not posts or raw.get("listing_count") == 0 else
                 "Job list not fully read" if incomplete else
                 f"{missing} job{'s' if missing != 1 else ''} without a description" if missing else
                 f"{len(errors)} page{'s' if len(errors) != 1 else ''} could not be read")
    else:
        state, issue = "Healthy", "No problems in the saved file"
    known = posts is not None
    row = dict(id=sid, name=(s.get("company") or sid).strip(), adapter=s.get("adapter"), slow=bool(s.get("slow")),
               status=state, issue=issue, action=ACTIONS[state], saved_at=stamp(saved),
               next=stamp(cooldown) if cooldown and cooldown > now else None,
               saved=len(posts) if known else None, missing=missing if known else None,
               errors=len(errors) if known else None,
               listed=sum(bool(p.get("listed_now", True)) for p in posts) if known else None,
               limited=limited, incomplete=incomplete,
               refresh=number(s.get("refresh_hours")), pages=number(s.get("max_pages_per_run")))
    return row, posts, saved


def priority(r):
    return STATES.index(r["status"]), -(r["missing"] or 0), r["name"].casefold()


def overview(root, now, data, raw_keys, unavailable, rows):
    """Board-level numbers: what is open, what lacks text, what the raw and normalized files disagree on."""
    try:
        norm = read_list(Path(root) / "data" / "normalized" / "jobs.json", "jobs")
    except (OSError, ValueError, RecursionError):
        norm = None
    jobs = records(norm if isinstance(norm, dict) else None, "jobs", "job_key")
    if jobs is None or data is None:
        return {}
    try:
        today = date.fromisoformat(data["today"])
        eligible = {(j["source"], j["key"]) for j in data["jobs"]}
        past = sum(1 for j in jobs if j.get("listed_now", True) and j.get("closing_date")
                   and date.fromisoformat(j["closing_date"]) < today)
    except (ValueError, KeyError, TypeError):
        return {}
    seen = {(j.get("source_id"), j["job_key"]): instant(j.get("first_seen")) for j in jobs}
    times = [seen.get(key) for key in eligible if key in seen]
    valid = [t for t in times if t and t <= now]

    def recent(hours):
        if len(times) == len(valid):
            return sum(t > now - timedelta(hours=hours) for t in valid)
        return None

    batches = Counter((sid, t) for (sid, key), t in seen.items() if t and (sid, key) in eligible)
    gaps = Counter(sid for sid, _ in raw_keys - set(seen))
    for row in rows:
        if row["saved"] is not None:
            row["gap"] = gaps[row["id"]]
            if row["gap"] and row["status"] == "Healthy":
                row.update(status="Partial", issue=f'{row["gap"]} saved job{"s" if row["gap"] != 1 else ""} '
                           "not on the board yet", action="Usually fixed by the next collection. If it stays, "
                           "compare the save time with the last normalize step.")
    readable = len(rows) > len(unavailable)
    return dict(generated=stamp(instant(norm.get("generated_at"))), today=data["today"],
                open=data["count"], missing=data["count"] - data["with_text"], hidden=len(data.get("hidden", [])),
                day=recent(24), week=recent(168), unknownDates=len(eligible) - len(valid),
                batches=sum(n for n in batches.values() if n >= 50), past=past, normalized=len(jobs),
                rawOnly=len(raw_keys - set(seen)) if readable else None,
                normOnly=sum(1 for sid, _ in set(seen) - raw_keys if sid not in unavailable) if readable else None)


def recommendations(employers, metrics):
    """What to check first: blocked requests, then the feeds with the most affected jobs. Advice only."""
    feeds = [f for e in employers for f in e["feeds"] if f["status"] != "Paused"]
    todo = []
    limited = [f for f in feeds if f["status"] in ("Rate-limited", "Waiting")]
    if limited:
        todo.append((None, "Let the rate limits cool down",
                     f"{len(limited)} feed{'s are' if len(limited) != 1 else ' is'} being rate-limited, including "
                     f"{limited[0]['name']}. Wait for the cooldown before asking for more pages."))
    stale = [f for f in feeds if f["status"] in ("Stale", "Unknown", "Failed")]
    if stale:
        todo.append((None, "Check feeds that were not saved recently",
                     f"{len(stale)} feed{'s have' if len(stale) != 1 else ' has'} no recent or readable save, "
                     f"including {stale[0]['name']}. Open the latest Collect jobs run and look for that employer."))
    for field, title, advice in (
            ("gap", "Check normalization", "saved jobs are not on the board yet. If the next collection does not "
                                           "fix it, compare the save times."),
            ("missing", "Review missing descriptions", "saved jobs have no description. Check the page errors "
                                                       "before asking for the pages again."),
            ("duplicates", "Review possible duplicates", "saved jobs share a link or job number. Check them before "
                                                         "counting them as separate openings.")):
        worst = sorted((f for f in feeds if (f.get(field) or 0) > 0), key=lambda f: -f[field])
        if worst:
            todo.append((worst[0][field], f"{title} · {worst[0]['name']}", f"{worst[0][field]} {advice}"))
    todo.sort(key=lambda t: -(t[0] if t[0] is not None else float("inf")))
    return [dict(title=t, why=w) for _, t, w in todo]


def browser(root, now):
    """The Chrome extension's daily sync (pipeline/browser_jobs.json): how many checked jobs it sent and how fresh."""
    feed_file = read(Path(root) / "pipeline" / "browser_jobs.json")
    items = feed_file.get("records") if feed_file else None
    if not isinstance(items, list):
        return None
    times = [t for r in items if isinstance(r, dict) for t in [instant(r.get("observed"))] if t]
    return dict(records=len(items), latest=stamp(max(times)) if times else None,
                fresh=sum(1 for t in times if timedelta(0) <= now - t < timedelta(days=1)))


def report(root=board.ROOT, now=None, data=None):
    """Everything the Collection health tab shows. data is the board (board.build_board) when the caller has it."""
    root = Path(root)
    now = now or datetime.now(timezone.utc)
    if data is None:
        try:
            data = board.build_board(root)
        except (board.Refusal, ValueError, OSError, KeyError, TypeError):
            data = None
    sources = records(read(root / "sources.json"), "sources", "id")
    if sources and (len({s["id"] for s in sources}) != len(sources) or any(
            not SOURCE_ID.fullmatch(s["id"]) or not isinstance(s.get("enabled", True), bool)
            or not isinstance(s.get("company", ""), str) for s in sources)):
        sources = None
    groups, urls, reqs = defaultdict(list), defaultdict(set), defaultdict(set)
    keys, unavailable, rows, newest = set(), set(), [], None
    for s in sources or []:
        row, posts, saved = feed(root, s, now)
        if saved:
            newest = max(newest or saved, saved)
        if posts is None:
            unavailable.add(s["id"])
        groups[row["name"].casefold()].append(row)
        rows.append(row)
        for i, p in enumerate(posts or []):
            ref = (s["id"], i)
            keys.add((s["id"], p["canonical_url"]))
            urls[p["canonical_url"]].add(ref)
            rid = str(p.get("source_job_id") or "").strip().casefold()
            if rid:
                reqs[row["name"].casefold(), rid].add(ref)
    duplicates = {ref for group in (urls, reqs) for refs in group.values() if len(refs) > 1 for ref in refs}
    counts = Counter(sid for sid, _ in duplicates)
    for row in rows:
        row["duplicates"] = counts[row["id"]] if row["saved"] is not None else None
    metrics = overview(root, now, data, keys, unavailable, rows)
    employers = []
    for feeds in groups.values():
        feeds.sort(key=priority)
        worst = feeds[0]
        totals = {k: sum(f[k] for f in feeds) if all(f[k] is not None for f in feeds) else None
                  for k in ("missing", "saved")}
        employers.append(dict(**totals, feeds=feeds, **{k: worst[k] for k in
                                                       ("name", "status", "issue", "action", "saved_at", "next")}))
    employers.sort(key=priority)
    known = [r for r in rows if r["saved"] is not None]
    if sources is not None:
        metrics.update(enabled=sum(s.get("enabled", True) for s in sources), employers=len(groups),
                       attention=sum(e["status"] not in CALM for e in employers),
                       unavailable=len(unavailable), snapshots=len(known), newest=stamp(newest))
    if known:
        metrics.update(duplicates=len(duplicates), errors=sum(r["errors"] for r in known),
                       raw=sum(r["saved"] for r in known), rawMissing=sum(r["missing"] for r in known))
    month = now.strftime("%Y-%m")
    usage = read(root / "data" / "firecrawl_usage.json") or {}
    return dict(kind="health", version=1, metrics=metrics, employers=employers,
                recommendations=recommendations(employers, metrics), browser=browser(root, now),
                firecrawl=dict(month=month, pages=number(usage.get(month))))
