"""Bounded WD3 trial. All state lives outside the checkout. No publisher or credentials."""
import json
import os
import shutil
import time
from pathlib import Path
from datetime import datetime, timezone

HOUR = 3600
END = datetime(2026, 12, 17, 15, 45, tzinfo=timezone.utc).timestamp()


def interval(quiet, changed, incomplete):
    # Missing evidence cannot establish a quiet employer.
    if incomplete or changed:
        return 2, 0
    quiet += 1
    return (48 if quiet >= 7 else 24 if quiet >= 3 else 6), quiet


def read(path):
    return json.loads(path.read_bytes()) if path.is_file() else {}


def postings(path):
    return {p["canonical_url"]: p for p in read(path).get("postings", [])}


def run(root, wd, fetch, now=time.time, clock=time.monotonic):
    started = clock()
    state_file = root / "timing.json"
    state = read(state_file)
    state.setdefault("started", now())
    end = min(END, state["started"] + 24 * HOUR)
    stats = state.setdefault("employers", {})
    sources = [s for s in read(Path("sources.json"))["sources"]
               if s.get("enabled", True) and s.get("slow") and s["adapter"] == "workday"
               and s["host"].endswith(".wd3.myworkdayjobs.com")]
    sources.sort(key=lambda s: stats.get(s["id"], {}).get("next", 0))
    lines = ["|Source|Result|Requests|New to cache|Descriptions added|Next eligible UTC|",
             "|---|---|---:|---:|---:|---|"]
    for s in sources:
        sid = s["id"]
        info = stats.setdefault(sid, {})
        folder = root / "raw" / sid
        folder.mkdir(parents=True, exist_ok=True)
        for name in ("cooldown.json", "postings.json", "workday_cursor.json"):
            original = Path("data/raw") / sid / name
            if original.is_file() and not (folder / name).exists():
                shutil.copyfile(original, folder / name)
        path = folder / "postings.json"
        due = max(info.get("next", 0), wd._ts(read(folder / "cooldown.json").get("not_before")) or 0)
        reason = None
        if now() >= end:
            reason = "ended"
        elif now() < due:
            reason = "waiting"
        elif clock() - started >= 420:
            reason = "budget"
        if reason:
            lines.append(f"|{sid}|{reason}|0|0|0|{wd._iso(due) if due else '-'}|")
            continue
        before = postings(path)
        count = 0
        newest = set()
        total = None

        def measure(fn):
            def request(url, *args, **kwargs):
                nonlocal count, total
                if now() >= end or clock() - started >= 420:
                    raise wd.FetchError("trial budget reached")
                count += 1
                response = fn(url, *args, **kwargs)
                if args and args[0]["offset"] == 0:
                    listing = json.loads(response.body)
                    total = listing.get("total")
                    newest.update(p["externalPath"] for p in listing.get("jobPostings", []) if p.get("externalPath"))
                return response
            return request

        opts = dict(s, crawl_delay=max(5, s.get("crawl_delay", 0)), list_pages_per_run=1,
                    max_pages_per_run=2, time_budget_seconds=45)
        try:
            result = wd.fetch_source(opts, root, fetch_fn=measure(fetch), post_fn=measure(wd.post_json))
            outcome = result.status
        except (ValueError, KeyError, TypeError, OSError) as exc:
            outcome = type(exc).__name__
        after = postings(path)
        added = len(after.keys() - before.keys())
        descriptions = sum(bool(p.get("document_text")) and not before.get(k, {}).get("document_text")
                           for k, p in after.items())
        cooldown = read(folder / "cooldown.json")
        until = wd._ts(cooldown.get("not_before")) or 0
        limited = until > now()
        if limited:
            outcome += " (429)"
        if outcome == "ok":
            previous = info.get("first_page")
            changed = previous is None or set(previous) != newest
            info["first_page"] = sorted(newest)
            incomplete = (not total or total > 40 or
                          any(p.get("listed_now") and not p.get("document_text") for p in after.values()))
            hours, info["quiet"] = interval(info.get("quiet", 0), changed, incomplete)
        else:
            hours = 6 if limited or outcome == "blocked_by_robots" else 2
        due = max(until, now() + hours * HOUR)
        info["next"] = due
        for key, n in (("requests", count), ("new", added), ("descriptions", descriptions),
                       ("limited", int(limited)), ("attempts", 1)):
            info[key] = info.get(key, 0) + n
        lines.append(f"|{sid}|{outcome}|{count}|{added}|{descriptions}|{wd._iso(due)}|")
        wd.write_json_atomic(state_file, state)
    totals = {key: sum(v.get(key, 0) for v in stats.values())
              for key in ("attempts", "requests", "new", "descriptions", "limited")}
    lines += ["", f"Trial totals since {wd._iso(state['started'])} UTC. " + json.dumps(totals),
              f"Collector seconds this run {clock() - started:.1f}. Trial cutoff {wd._iso(end)} UTC."]
    report = "\n".join(lines) + "\n"
    print(report)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
            out.write(report)


if __name__ == "__main__":
    from pipeline.fetch import fetch
    from pipeline.sources import workday
    run(Path(os.environ["RUNNER_TEMP"]) / "wd3-trial", workday, fetch)
