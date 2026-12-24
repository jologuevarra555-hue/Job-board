"""Commands for the filtering stage. A separate file, so your existing cli.py is untouched.

  python -m pipeline.filter_cli run                 apply filters.toml, save data/matches.json
  python -m pipeline.filter_cli run --today 2026-10-20   pretend today is that date (to test expiry)
  python -m pipeline.filter_cli why "clerk"         explain why jobs with that title text were kept or dropped
  python -m pipeline.filter_cli compare [--source alberta]   show which jobs change if keywords read only the
                                                    job-specific parts of a posting instead of all of its text
                                                    (changes nothing; saves nothing)
"""
import argparse
import sys
from datetime import date
from pathlib import Path

from .filtering import FilterError, load_filters, run_filters, today_in
from .storage import read_jobs, read_list

ROOT = Path(__file__).resolve().parent.parent
DATA, FILTERS = ROOT / "data", ROOT / "filters.toml"

FLAG_TEXT = {
    "closing_date_unknown": "closing date UNKNOWN (not confirmed open)",
    "closing_date_passed": "closing date has passed",
    "location_unknown": "location not stated",
    "employment_type_unknown": "employment type not stated",
    "no_longer_listed": "no longer on the website",
    "no_document_text": "no posting text was read",
    "keywords_matched_in_unfocused_text": "keywords found, but this posting's sections could not be told apart, "
                                          "so the whole text was read: check by hand",
    "keywords_unchecked_no_text": "keywords NOT checked (no posting text), only kept because they could not be tested",
    "exclusions_unchecked_no_text": "excluded words NOT checked (no posting text)",
}


def closing_line(m, today: date) -> str:
    cd, status = m["closing_date"], m["closing_status"]
    if status == "unknown":
        return "closing date UNKNOWN" + (f" ({m['closing_note']})" if m.get("closing_note") else "")
    n = (date.fromisoformat(cd) - today).days
    if status == "expired":
        return f"closed {cd}"
    return f"closes {cd} (" + ("today" if n == 0 else f"{n} day{'s' if n != 1 else ''} left") + ")"


def describe(m, today: date) -> str:
    bits = [closing_line(m, today)] + [x for x in (m.get("employment_status"), m.get("location")) if x]
    return "   " + " | ".join(bits)


def cmd_run(args):
    try:
        res = run_filters(DATA, FILTERS, today=args.today)
    except FilterError as e:
        print("Could not run the filters. Nothing was changed.")
        for msg in e.messages:
            print(" -", msg)
        return 1
    today = date.fromisoformat(res.evaluated_on)
    total = len(res.matches) + len(res.excluded)
    print(f"{total} jobs checked on {res.evaluated_on}: {len(res.matches)} match, {len(res.excluded)} excluded.\n")
    print("MATCHES")
    for i, m in enumerate(res.matches, 1):
        print(f"{i}. {m['title']}\n{describe(m, today)}")
        notes = [FLAG_TEXT.get(f, f) for f in m["flags"]]
        if notes:
            print("   note: " + "; ".join(notes))
    if not res.matches:
        print("   (none)")
    print("\nEXCLUDED")
    for e in res.excluded:
        print(f"- {e['title']}: " + "; ".join(e["reasons"]))
    if not res.excluded:
        print("   (none)")
    print(f"\nSaved: data/matches.json ({'updated' if res.wrote else 'unchanged'})")
    return 0


def cmd_why(args):
    doc = read_list(DATA / "matches.json", "matches", "excluded")
    if not doc:
        print("No matches file yet. Run:  python -m pipeline.filter_cli run")
        return 1
    today = date.fromisoformat(doc["evaluated_on"])
    want, found = args.text.lower(), False
    for m in doc["matches"]:
        if want in m["title"].lower():
            found = True
            print(f"KEPT: {m['title']}\n{describe(m, today)}")
            print("   matched words: " + (", ".join(m["matched_terms"]) or "(no keyword rule set)"))
            for f in m["flags"]:
                print("   note: " + FLAG_TEXT.get(f, f))
    for e in doc["excluded"]:
        if want in e["title"].lower():
            found = True
            print(f"DROPPED: {e['title']}")
            for r in e["reasons"]:
                print("   - " + r)
    if not found:
        print("No job title contains that text.")
        return 1
    return 0


def cmd_compare(args):
    """Before = keywords read ALL of the posting text. After = only the title and job-specific parts."""
    import copy
    from .filtering import evaluate
    try:
        cfg = load_filters(FILTERS)
        norm = read_jobs(DATA / "normalized" / "jobs.json")
    except FilterError as e:
        print("Could not read the filters:", "; ".join(e.messages))
        return 1
    if not norm:
        print("No normalized jobs yet. Run:  python -m pipeline.cli normalize")
        return 1
    today = date.fromisoformat(args.today) if args.today else today_in(cfg["closing"]["timezone"])
    before_cfg, after_cfg = copy.deepcopy(cfg), copy.deepcopy(cfg)
    before_cfg["keywords"]["scope"], after_cfg["keywords"]["scope"] = "full", "focused"
    if not (cfg["keywords"]["include"] or cfg["keywords"]["exclude_anywhere"]):
        print("filters.toml has no keywords in [keywords] include or exclude_anywhere, so there is nothing to compare.")
        return 0
    jobs = [j for j in norm["jobs"] if not args.source or j["source_id"] == args.source]
    changed = same = 0
    for j in jobs:
        b, a = evaluate(j, before_cfg, today), evaluate(j, after_cfg, today)
        kw = lambda d: [r for r in d["reasons"] if r.startswith("keywords")]
        if b["match"] == a["match"] and b["matched_terms"] == a["matched_terms"] and kw(b) == kw(a):
            same += 1
            continue
        changed += 1
        print(f"{j['title']}  [{j['source_id']}]")
        print(f"   before: {'MATCH' if b['match'] else 'DROPPED'}  words found: {', '.join(b['matched_terms']) or '-'}")
        print(f"   after:  {'MATCH' if a['match'] else 'DROPPED'}  words found: {', '.join(a['matched_terms']) or '-'}"
              f"   (read: {a['match_scope']})")
        for r in kw(a):
            print("           " + r)
    print(f"\n{len(jobs)} jobs compared: {changed} change, {same} unchanged. Nothing was saved or changed.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pipeline.filter_cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--today", default=None, help="pretend today is this date, e.g. 2026-10-20")
    w = sub.add_parser("why")
    w.add_argument("text", help="part of a job title")
    c = sub.add_parser("compare")
    c.add_argument("--source", default=None, help="only this source id, e.g. alberta")
    c.add_argument("--today", default=None, help="pretend today is this date")
    args = ap.parse_args(argv)
    return {"run": cmd_run, "why": cmd_why, "compare": cmd_compare}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
