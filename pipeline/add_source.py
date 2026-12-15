"""Add a careers site to sources.json after checking it, when the app already has a reader that works for it.

  python -m pipeline.add_source https://jobs.lever.co/acme --name "Acme" [--location "Calgary, AB"] [--summary FILE]

The site is checked first (pipeline.check_site: safe addresses only, robots.txt honoured, sample job pages actually
read). Only a "Full postings supported" result from a reader that needs no new code (Greenhouse, Lever, Ashby, or any
site with standard JobPosting data) is added. Anything else changes nothing and says why.

This only edits the local sources.json. Scheduled collection uses it once the change is merged through a pull request
(the "Add a job site" workflow opens that pull request). Exit code 0 = added, 2 = not added (reason printed)."""
import argparse
import json
import re
import sys
from pathlib import Path

from .check_site import READY, check_site, render
from .cli import SOURCE_ID, load_sources

ROOT = Path(__file__).resolve().parent.parent


def _same(a: dict, b: dict) -> bool:
    if a.get("adapter") == b.get("adapter") == "job_board_api":
        return a.get("platform") == b.get("platform") and str(a.get("board")).lower() == str(b.get("board")).lower()
    norm = lambda u: re.sub(r"^https?://(www\.)?", "", str(u or "")).rstrip("/").lower()
    return norm(a.get("url")) == norm(b.get("url"))


def add_entry(root: Path, entry: dict) -> dict:
    """Appends entry to root/sources.json (unique id, no repeat of a site already listed). Returns the entry as added.
    Raises ValueError with a plain message when it can't be added."""
    sources = load_sources(root)
    for s in sources.values():
        if _same(s, entry):
            raise ValueError(f"This site is already in sources.json as \"{s['id']}\".")
    base = re.sub(r"[^a-z0-9-]+", "-", entry["id"].lower()).strip("-")[:36] or "site"
    sid, n = base, 2
    while sid in sources:
        sid, n = f"{base}-{n}", n + 1
    entry = {**entry, "id": sid}
    if not SOURCE_ID.fullmatch(sid):
        raise ValueError(f"Could not make a valid id from {entry['id']!r}.")
    path = root / "sources.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["sources"].append(entry)
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    load_sources(root)                                 # the file must still pass the same checks Collect jobs uses
    return entry


def main(argv=None, *, root=ROOT, check=check_site, say=print):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("url")
    ap.add_argument("--name", default="")
    ap.add_argument("--location", default="", help='used when a posting names no place, e.g. "Calgary, AB"')
    ap.add_argument("--summary", help="also write a short Markdown summary to this file")
    ap.add_argument("--entry-out", help="write the added entry (JSON) to this file")
    args = ap.parse_args(argv)
    url, name = args.url.strip(), " ".join(args.name.split())[:80]
    report = check(url, name)
    say(render(report))
    entry, reason = report.get("source_entry"), None
    if report["result"] != "full" or not entry or report.get("platform") not in READY:
        reason = (f"Not added: {report['label']}. {report['message']}"
                  + ("" if report["result"] != "full" else " This site needs its own reader, built and tested by "
                                                            "Claude, before it can be collected."))
    else:
        if args.location.strip():
            entry["default_location"] = " ".join(args.location.split())[:80]
        try:
            entry = add_entry(Path(root), entry)
        except ValueError as e:
            reason = f"Not added: {e}"
    if args.summary:
        lines = ["### Add a job site", f"- Address: {report['url']}", f"- Check result: **{report['label']}**",
                 f"- Jobs listed: {report['jobs_listed']}"]
        for x in report["samples"]:
            lines.append(f"  - {x['title'] or x['url']}: " + ("read in full" if x["read"] else f"not read ({x['problem']})"))
        lines.append(f"- {reason}" if reason else f"- Added to sources.json as `{entry['id']}` "
                                                    f"({report['platform']} reader).")
        Path(args.summary).write_text("\n".join(lines) + "\n", encoding="utf-8")
    if reason:
        say("\n" + reason)
        return 2
    if args.entry_out:
        Path(args.entry_out).write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
    say(f"\nAdded to sources.json as \"{entry['id']}\".")
    return 0


if __name__ == "__main__":
    sys.exit(main())
