"""Command line.
  python -m pipeline.cli sources
  python -m pipeline.cli fetch vpd-civilian [--limit 3] [--delay 1]
  python -m pipeline.cli fetch-enabled [--summary FILE]     (what Collect jobs runs: every enabled source)
  python -m pipeline.cli fixture vpd-civilian
  python -m pipeline.cli normalize
  python -m pipeline.cli report
  python -m pipeline.cli show vpd-civilian "forensic"
  python -m pipeline.cli labels vpd-civilian [part of a title]
  python -m pipeline.cli approve vpd-civilian https://...   (a page withheld by mistake, after the owner looked at it)
"""
import argparse
import json
import os
import re
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup

from . import emptied, injection, own_scraper, scrapling_fetch, site_check
from .budget import deadline
from .fetch import utcnow
from .run import run_source
from .sources import ADAPTERS
from .storage import read_jobs, read_json, write_bytes_atomic, write_json_atomic

ROOT = Path(__file__).resolve().parent.parent


SOURCE_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")


def load_sources(root=None):
    """sources.json, checked: every id is a short lowercase name (it ends up in file paths and in the workflow's
    outputs) and "enabled", when present, is true or false. Anything else stops with a clear message."""
    out = {}
    for s in json.loads(((root or ROOT) / "sources.json").read_text())["sources"]:
        sid = s.get("id") if isinstance(s, dict) else None
        if not isinstance(sid, str) or not SOURCE_ID.fullmatch(sid):
            raise ValueError(f"sources.json: {sid!r} is not a valid source id (lowercase letters, digits and dashes)")
        if not isinstance(s.get("enabled", True), bool):
            raise ValueError(f'sources.json: "enabled" for {sid} must be true or false, not {s["enabled"]!r}')
        if s.get("read_with", "browser") != "browser":
            raise ValueError(f'sources.json: "read_with" for {sid} can only be "browser", not {s["read_with"]!r}')
        if sid in out:
            raise ValueError(f"sources.json: the id {sid} is listed twice")
        out[sid] = s
    return out


def collection_sources(root=None):
    """Apply the owner's holds only to fetches. Never drop a saved posting on pause."""
    sources = load_sources(root)
    holds = json.loads(os.environ.get("JF_SOURCE_HOLDS") or "[]")
    if not isinstance(holds, list) or not all(isinstance(x, str) and
            (SOURCE_ID.fullmatch(x) or re.fullmatch(r"@[a-z0-9.-]+", x)) for x in holds):
        raise ValueError("Invalid source holds. Collection stopped.")
    blocked = set(holds)
    for sid, source in sources.items():
        host = source.get("official_domain", "").lower().removeprefix("www.")
        if sid in blocked or "@" + host in blocked:
            sources[sid] = dict(source, enabled=False, owner_hold=True)
    return sources


def _one_line(text, limit=300) -> str:
    """A message for the run summary (Markdown): one line, link and heading characters made harmless."""
    t = " ".join(str(text).split())
    t = re.sub(r"([\\`*_\[\]()#<>|!])", r"\\\1", t)
    return t if len(t) <= limit else t[:limit - 1] + "…"


def lane(source) -> str:
    """Which sources share a server: "lane" in sources.json, Workday's cluster (wd3, wd10, ...), else the source alone. In the owner's scraper also those
    that share its one browser."""
    if source.get("lane"):
        return source["lane"]
    m = re.search(r"\.(wd\d+)\.myworkday", source.get("host") or source.get("url") or "")
    if m:
        return f"workday-{m.group(1)}"
    return own_scraper.BROWSER_LANE if own_scraper.on() and source.get("read_with") == "browser" else source["id"]


def never_read(root, source) -> bool:
    """No saved jobs file yet, or an empty one: a run whose time ended before the first job page left such files until
    2026-12-22 (McDonald's, GreenShield). An unreadable file is not "never read"."""
    file = Path(root) / "data" / "raw" / source["id"] / "postings.json"
    try:
        saved = read_json(file, default=None)
    except (ValueError, OSError):
        return False
    return saved is None or isinstance(saved, dict) and saved.get("postings") == [] and saved.get("listing_sha256", "") is None


def new_sources(root, sources) -> list:
    """The employers that are switched on and have no saved jobs file yet."""
    return [s for s in sources if s.get("enabled", True) is not False
            and never_read(root, s)]


# When each employer that shares a server was last tried, whether that worked or not. A jobs file is only saved when its jobs changed
# (save_data.py), so its own date stood still for employers with no new jobs: until 2026-12-29 some 20 of them, and the ones that
# always fail, went first in every run, and 58 of Workday wd3's 120 employers were not tried once in ten runs.
TRIED = Path("data") / "last_tried.json"


def last_tried(root) -> dict:
    try:
        saved = read_json(Path(root) / TRIED, default=None)
    except (ValueError, OSError):
        return {}
    return {k: v for k, v in saved.items() if isinstance(v, str)} if isinstance(saved, dict) else {}


def last_read(root, source, tried=None) -> str:
    """When this employer was last read or tried ("" = never), to let the one that waited longest go first."""
    return max((tried or {}).get(source["id"], ""), _last_saved(root, source))


def _last_saved(root, source) -> str:
    if never_read(root, source):
        return ""
    try:
        return read_json(Path(root) / "data" / "raw" / source["id"] / "postings.json", default={}).get("retrieved_at") or ""
    except (ValueError, OSError, AttributeError):
        return ""


def has_listed_jobs(root, source) -> bool:
    """Whether the saved copy of this employer's list holds a job that should still be listed: it was at the last reading, and its
    closing date has not passed (Manitoba Liquor & Lotteries, 2026-12-25). An unreadable copy counts as yes."""
    today = date.today().isoformat()
    try:
        saved = read_json(Path(root) / "data" / "raw" / source["id"] / "postings.json", default=None) or {}
        return any(p.get("listed_now", True) and not ((p.get("structured") or {}).get("closing_date") or today) < today
                   for p in saved.get("postings", []))
    except (ValueError, OSError):
        return True


# When a shared server refused this many employers in a row (HTTP 429, "too many requests"), the rest of them wait for the next
# run. In the six runs of 2026-12-22 to 24, 2 of Workday wd3's employers were still read after that point, while the refusals
# (90 seconds each) held up publishing everyone else's new jobs by up to half an hour.
REFUSALS = 6
# Rests on a Workday server, which many employers share. A refused question goes to the Scrapling backup at once (sources/workday.py)
# instead of after 90 seconds, so the lane rests here: a little between employers, and longer when the backup was refused too.
LANE_REST = 5
BUSY_REST = 60


def fetch_enabled(root, *, run=None, delay=1.0, say=print, clock=time.monotonic, only_slow=False,
                  only_new=False, on_read=None, sleep=time.sleep):
    """Fetch every source in sources.json that is not marked "enabled": false, one after another. A failure, or even a
    crash, in one source never stops the others; each keeps its saved postings when its own fetch fails (run_source
    is built that way). Returns (rows, any_ok, any_failed), one row per source: (id, name, outcome, message), where
    outcome is success, failure, paused, or empty: the employer's list was read, shows no jobs, and never had any here. That is
    normal for a small organization, so it does not turn a run red. A list that had jobs and suddenly shows none is a failure.
    on_read(source id), if given, is called as soon as an employer was read (save_data.SaveAsYouGo)."""
    rows, any_ok, any_failed = [], False, False
    sources = list(collection_sources(root).values())
    if only_slow:                                 # the hourly Workday catch-up: just the employers marked "slow"
        sources = [s for s in sources if s.get("slow")]
    if only_new:                                  # right after a chat adds an employer: just the ones never read yet
        sources = new_sources(root, sources)

    def one(s):
        name = s.get("company") or s["id"]
        if s.get("owner_hold"):
            say(f"[paused] {s['id']}: paused by owner.", flush=True)
            return (s["id"], name, "paused", "Paused by owner. Saved jobs kept.")
        if s.get("enabled", True) is False:
            say(f"[paused] {s['id']}: not collected (\"enabled\": false). Its saved jobs are kept.", flush=True)
            return (s["id"], name, "paused", 'Paused ("enabled": false in sources.json): not collected. Its '
                                             "saved jobs are kept.")
        try:
            r = (run or run_source)(s, Path(root) / "data", delay=delay)
            status, msg = r.status, r.message
        except (Exception, SystemExit) as e:      # a broken collector must not stop the other sources
            traceback.print_exc()
            status, msg = "crashed", f"{e.__class__.__name__}: {e}. Kept its saved postings unchanged."
        closed = 0
        if not only_new:                          # that run can overlap another
            try:
                if closed := emptied.after_reading(root, s["id"], status, msg):
                    msg += f" The list has stayed empty: closed {closed} saved jobs."
            except Exception:                     # a problem here must not stop the other sources
                traceback.print_exc()
        say(f"[{status}] {s['id']}: {msg}", flush=True)
        outcome = "success" if status == "ok" else \
            "empty" if status == "no_postings_found" and not has_listed_jobs(root, s) else "failure"
        if on_read and (outcome == "success" or closed):
            on_read(s["id"])
        return (s["id"], name, outcome, f"[{status}] {msg}")

    # Several employers at a time (each still waits between its own requests, so no site is read faster than
    # before). Every source writes only its own data/raw/<id>/ folder. The summary keeps sources.json's order.
    # Sources on one shared server (several employers on Workday's wd3, for example) form one lane and are read one
    # after another, so that server is never asked for several employers at once (it answers HTTP 429 otherwise).
    lanes = {}
    for s in sources:
        lanes.setdefault(lane(s), []).append(s)
    # The time budget often ends before a long lane does (Workday's wd3, 2026-12-21: the last seven employers were skipped
    # run after run), so within a lane the employer that waited longest goes first.
    tried, tried_lock = last_tried(root), threading.Lock()
    shared = {s["id"] for members in lanes.values() if len(members) > 1 for s in members}
    for name, members in lanes.items():
        if len(members) > 1:
            lanes[name] = sorted(members, key=lambda s: last_read(root, s, tried))
    # The same between lanes: with more employers than one run can read (500 on 2026-12-22), the ones at the end of
    # sources.json would otherwise be left out of every run.
    waited = {name: min(last_read(root, s, tried) for s in members) for name, members in lanes.items()}
    turns = sorted(lanes, key=waited.get)
    # A time budget for the whole fetch, so Collect jobs always has time left to save what was read (a run cancelled by
    # its time limit saves nothing). A source not started in time keeps its saved jobs and is read on the next run.
    budget, started = float(os.environ.get("JF_FETCH_BUDGET", str(60 * 60))), clock()

    def one_in_time(s):
        if s.get("enabled", True) is not False and clock() - started > budget:
            say(f"[out_of_time] {s['id']}: not read this run (the collection's time budget was used). Its saved jobs "
                "are kept; it is read on the next run.", flush=True)
            return (s["id"], s.get("company") or s["id"], "failure",
                    "[out_of_time] not read this run (time budget used); saved jobs kept")
        token = deadline.set((clock, started + budget))
        try:
            if s["id"] in shared and s.get("enabled", True) is not False and not only_new:      # New employers can overlap another run
                with tried_lock:
                    tried[s["id"]] = utcnow()
                    write_json_atomic(Path(root) / TRIED, dict(sorted(tried.items())))
            row = one(s)
            # The same for employers whose site shows a robot check: the backup's time is not enough for all of them in one run
            if s["id"] in scrapling_fetch.behind_check and s["id"] not in shared and not only_new:
                with tried_lock:
                    tried[s["id"]] = utcnow()
                    write_json_atomic(Path(root) / TRIED, dict(sorted(tried.items())))
            return row
        finally:
            deadline.reset(token)

    def one_lane(members):
        read, refused, rest = {}, 0, 0
        for s in members:
            if refused >= REFUSALS and s.get("enabled", True) is not False:
                say(f"[server_busy] {s['id']}: not read this run (the server it shares refused {REFUSALS} employers in a row). "
                    "Its saved jobs are kept; it goes first on the next run.", flush=True)
                read[s["id"]] = (s["id"], s.get("company") or s["id"], "failure",
                                 "[server_busy] not read this run (its shared server refuses more requests); saved jobs kept")
                continue
            if s.get("read_with") and s.get("enabled", True) is not False and own_scraper.spent["browser"] >= own_scraper.BROWSER_BUDGET:
                say(f"[out_of_time] {s['id']}: not read this run (the browser's time was used). Its saved jobs are kept; it goes first on the next "
                    "run.", flush=True)
                read[s["id"]] = (s["id"], s.get("company") or s["id"], "failure",
                                 "[out_of_time] not read this run (the browser's time was used); saved jobs kept")
                continue
            if rest and s.get("enabled", True) is not False and clock() - started + rest < budget:
                sleep(rest)
            row = read[s["id"]] = one_in_time(s)
            if row[2] != "paused":
                busy = row[2] == "failure" and "HTTP 429" in row[3]
                refused = refused + 1 if busy else 0
                rest = (BUSY_REST if busy else LANE_REST) if lane(s).startswith("workday-") else 0
        return read

    with ThreadPoolExecutor(max(1, int(os.environ.get("JF_PARALLEL", "10")))) as pool:
        done = {}
        for part in pool.map(one_lane, [lanes[n] for n in turns]):
            done.update(part)
    rows = [done[s["id"]] for s in sources]
    for _, _, outcome, _ in rows:
        if outcome != "paused":
            any_ok, any_failed = any_ok or outcome == "success", any_failed or outcome == "failure"
    return rows, any_ok, any_failed


def cmd_fetch_enabled(args):
    from . import labour
    # On GitHub, what is read is saved every ten minutes while the rest is still being read (not a test's copy of the project)
    if os.environ.get("GITHUB_ACTIONS") == "true" and ROOT.resolve() == labour.ROOT:
        from scripts.save_data import SaveAsYouGo
        saving = SaveAsYouGo(ROOT)
    else:
        saving = nullcontext()
    with saving as on_read:
        rows, any_ok, any_failed = fetch_enabled(ROOT, delay=args.delay, only_slow=args.only_slow, only_new=args.only_new,
                                                 on_read=on_read)
        if not args.only_new:                     # that run can overlap a collection, which writes the same file
            site_check.note(ROOT, [(sid, outcome in ("success", "empty"), msg) for sid, _, outcome, msg in rows])
    # Statistics Canada's figures ride along with a real run (not a test's copy of the project); never fails the run
    if not (args.only_slow or args.only_new) and ROOT.resolve() == labour.ROOT:
        rows.append(("labour", "Statistics Canada labour market figures",
                     "success" if not (r := labour.update(if_due=True)).startswith("failed") else "skipped", r))
    if args.summary:                              # one line per source for the run's summary page
        lines = [f"- Fetch {_one_line(name, 80)}: {outcome}" + ("" if outcome == "success" else f" ({_one_line(msg)})")
                 for _, name, outcome, msg in rows]
        Path(args.summary).write_text("\n".join(lines or ["- Fetch: nothing to read"]) + "\n")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:                                       # lets Collect jobs run Normalize when at least one fetch worked
        with open(out, "a") as f:
            f.write(f"any_ok={'true' if any_ok else 'false'}\n")
            f.write("failed=" + ",".join(i for i, _, o, _ in rows if o == "failure") + "\n")
    return 1 if any_failed else 0


def cmd_fetch(args):
    source = collection_sources()[args.source]
    if source.get("owner_hold"):
        print("Paused by owner. No pages were read.")
        return 0
    result = run_source(source, ROOT / "data", limit=args.limit, delay=args.delay)
    print(f"[{result.status}] {result.message}")
    if not result.ok:
        return 1
    for p in result.postings:
        flag = "" if p["listed_now"] else "  (no longer listed)"
        text = p["document_text"]
        title = injection.WITHHELD if injection.signs(p["title"]) else p["title"]
        print(f"- {title}\n    section: {p['section']}\n    url:     {p['posting_url']}\n"
              f"    text:    {str(p['document_pages']) + ' page(s), ' if p['document_pages'] else ''}{len(text) if text else 0} characters"
              f"{'  PROBLEM: ' + p['retrieval_error'] if p['retrieval_error'] else ''}{flag}")
    print(f"\nSaved: data/raw/{args.source}/postings.json")
    return 0


def cmd_fixture(args):
    source = load_sources()[args.source]
    adapter = ADAPTERS[source["adapter"]]
    if not hasattr(adapter, "parse_listing"):
        print("This source has no listing page to save. Its test pages are already in tests/fixtures/.")
        return 1
    raw = ROOT / "data" / "raw" / args.source / "listing.latest.html"
    if not raw.exists():
        print("Run the fetch command first so there is a real page to save.")
        return 1
    soup = BeautifulSoup(raw.read_text(encoding="utf-8", errors="replace"), "html.parser")
    for tag in soup(["script", "style", "svg", "noscript", "link", "meta", "iframe"]):
        tag.decompose()
    html = str(soup)
    refs = adapter.parse_listing(html, source["url"])   # refuse to save a fixture that no longer parses
    out = ROOT / "tests" / "fixtures" / f"{args.source}_listing.html"
    write_bytes_atomic(out, html.encode("utf-8"))
    print(f"Saved {out.relative_to(ROOT)} ({len(html) // 1024} KB, {len(refs)} postings found in it).")
    return 0


def cmd_normalize(args):
    from .normalize import normalize_all
    res = normalize_all(ROOT / "data", list(load_sources().values()))
    print(f"{res.total} jobs in data/normalized/jobs.json ({'updated' if res.wrote else 'unchanged'}).")
    for p in res.problems:
        print("PROBLEM:", p)
    if res.rejected:
        print(f"{len(res.rejected)} records were rejected: see data/normalized/rejected.json")
    # an old copy of a closed job is not a failure, nor is a job that waits for its page to be readable
    open_ones = [r for r in res.rejected if r.get("listed_now", True) and not r.get("not_read")]
    for r in open_ones:
        print(f"REJECTED: {r['source_id']}: {'; '.join(r['errors'])}")
    return 1 if (res.problems or open_ones) and not args.allow_rejected else 0


def cmd_report(args):
    doc = read_jobs(ROOT / "data" / "normalized" / "jobs.json")
    if not doc:
        print("No normalized jobs yet. Run:  python -m pipeline.cli normalize")
        return 1
    jobs = doc["jobs"]
    print(f"{len(jobs)} jobs\n\nFilled in, out of {len(jobs)}:")
    for k in ("source_job_id", "employment_status", "location", "salary_text", "closing_date",
              "application_email", "description"):
        print(f"  {k:18} {sum(1 for j in jobs if j.get(k))}")
    print()
    for i, j in enumerate(jobs, 1):
        print(f"{i}. {j['title']}  [{j['listing_section'] or '-'}]")
        print(f"   id: {j['source_job_id'] or '-'}   status: {j['employment_status'] or '-'}")
        close = j['closing_date'] or (f"text only: {j['closing_date_text']}" if j['closing_date_text'] else '-')
        print(f"   closes: {close}")
        print(f"   pay: {j['salary_text'] or '-'}")
        print(f"   apply: {j['application_email'] or '-'}")
        if j["gaps"] or j["warnings"]:
            print(f"   missing: {', '.join(j['gaps']) or '-'}   notes: {', '.join(j['warnings']) or '-'}")
    return 0


def cmd_show(args):
    from .storage import read_json
    raw = read_json(ROOT / "data" / "raw" / args.source / "postings.json", default=None)
    if not raw:
        print("No raw data for that source yet.")
        return 1
    hits = [p for p in raw["postings"] if args.match.lower() in p["title"].lower()]
    if not hits:
        print("No posting title contains that text.")
        return 1
    p = hits[0]
    if not injection.signs(p["title"]):
        print(p["title"])
    print(f"{p['posting_url']}\n")
    if found := injection.signs(p["title"], p["document_text"]):
        print(f"(posting text not shown: it {'; '.join(found)}. Tell the owner.)")
    elif p["document_text"]:
        print(f"--- {injection.UNTRUSTED}\n{p['document_text'][: args.chars]}\n--- End of the text from the job page.")
    else:
        why = p.get("retrieval_error") or "the source gave no text for it"
        if p.get("removed_by_site"):
            why = "the site removed this posting (HTTP 410) after it was read"
        print(f"(no posting text saved: {why})")
    return 0


def cmd_labels(args):
    """Shows how each posting's header was split into LABEL: value pairs."""
    from .extract import scan_labels
    from .storage import read_json
    raw = read_json(ROOT / "data" / "raw" / args.source / "postings.json", default=None)
    if not raw:
        print("No raw data for that source yet.")
        return 1
    for p in raw["postings"]:
        if args.match and args.match.lower() not in p["title"].lower():
            continue
        if found := injection.signs(p["title"], p["document_text"]):
            print(f"{p['posting_url']}\n   (not shown: it {'; '.join(found)}. Tell the owner.)")
            continue
        print(p["title"])
        items = scan_labels(p["document_text"] or "")
        if not items:
            print("   (no labels found)")
        for it in items:
            note = "" if it["known"] else "   <- other label, used only as a boundary"
            print(f"   {it['key']}: {it['value'][:60]}{note}")
    return 0


def cmd_approve(args):
    """Adds the fingerprint of a withheld page to approved_pages.json. The change counts only once the owner accepts it in Code review."""
    raw = read_json(ROOT / "data" / "raw" / args.source / "postings.json", default=None) or {}
    page = next((p for p in raw.get("postings", []) if args.address in (p.get("canonical_url"), p.get("posting_url"))), None)
    if not (page and page.get("withheld")):
        print("No withheld page with that address.")
        return 1
    file = ROOT / "pipeline" / injection.APPROVED.name
    pages = (read_json(file, default=None) or {"pages": []})["pages"]
    known = {p["fingerprint"] for p in pages}
    pages += [{"fingerprint": f, "source": args.source, "address": args.address, "added": date.today().isoformat()}
              for f in page["withheld"]["fingerprints"] if f not in known]
    write_json_atomic(file, {"pages": pages})
    print("Added. Save it with scripts/safe-push.sh; it counts once the owner accepts it in Code review. The page is then read again.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sources")
    f = sub.add_parser("fetch")
    f.add_argument("source")
    f.add_argument("--limit", type=int, default=None, help="only read the first N postings (for testing)")
    f.add_argument("--delay", type=float, default=1.0, help="seconds between requests")
    fe = sub.add_parser("fetch-enabled")
    fe.add_argument("--delay", type=float, default=1.0, help="seconds between requests")
    fe.add_argument("--summary", help="also write one line per source to this file (Markdown)")
    fe.add_argument("--only-slow", action="store_true", help='only the sources marked "slow" (hourly catch-up)')
    fe.add_argument("--only-new", action="store_true", help="only employers with no saved jobs yet (just added)")
    x = sub.add_parser("fixture")
    x.add_argument("source")
    nz = sub.add_parser("normalize")
    nz.add_argument("--allow-rejected", action="store_true", help="rejected records are listed but are not a failure")
    sub.add_parser("report")
    lb = sub.add_parser("labels")
    lb.add_argument("source")
    lb.add_argument("match", nargs="?", default="")
    ok = sub.add_parser("approve")
    ok.add_argument("source")
    ok.add_argument("address", help="the withheld page's address, as the dashboard shows it")
    w = sub.add_parser("show")
    w.add_argument("source")
    w.add_argument("match", help="part of a posting title")
    w.add_argument("--chars", type=int, default=1500)
    args = ap.parse_args(argv)
    if args.cmd == "sources":
        for s in load_sources().values():
            print(f"{s['id']:16} {'on ' if s.get('enabled', True) else 'off'} {s['url']}")
        return 0
    return {"fetch": cmd_fetch, "fetch-enabled": cmd_fetch_enabled, "fixture": cmd_fixture, "normalize": cmd_normalize,
            "report": cmd_report, "show": cmd_show, "labels": cmd_labels, "approve": cmd_approve}[args.cmd](args)


if __name__ == "__main__":
    site_check.turn_on()
    scrapling_fetch.turn_on_backup()       # every site gets the free Scrapling backup (never in tests)
    sys.exit(main())
