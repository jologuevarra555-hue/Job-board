#!/usr/bin/env python3
"""Look for jobs that the hiring map may show in the wrong place. Reads the saved jobs, changes nothing, takes under a minute.

    python3 scripts/audit_locations.py                       # the six lists below, the largest groups first
    python3 scripts/audit_locations.py --all                 # every line of them
    python3 scripts/audit_locations.py --save before.json    # also write each job's towns and coordinates to a file
    python3 scripts/audit_locations.py --compare before.json # what changed since: totals, towns that moved, jobs that lost every pin

1. Names that several places in one province share, and which of them the jobs went to.
2. Pins inside a big city that carry another town's name.
3. Jobs pinned outside the province in their location, in a town the location does not name.
4. Towns found only in the description.
5. Foreign cities: jobs with a foreign place in their location, pinned at a Canadian namesake of a larger city abroad.
6. Employers pinned where they may have no job: the Employers view uses the towns of the jobs, so this can only come from jobs that
   say nothing and went to the employer's one town ("home" in sources.json, LOCAL in pipeline/locations.py) while it has jobs elsewhere.

A line here is something to look at, not always a mistake. Fix the reader (pipeline/locations.py), the list of places
(scripts/build_places.py) or an employer's "places" and "home" in sources.json; never data/."""
import argparse
import gzip
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import abroad  # noqa: E402
from pipeline.board import get_today, load_jobs  # noqa: E402
from pipeline.gazetteer import ABROAD, PROVINCES, SPOTS, key, km  # noqa: E402
from pipeline.locations import LOCAL, resolve, work_fields  # noqa: E402
from pipeline.workers import spread  # noqa: E402

FAR = 15                                                       # km: a town that moved less stayed where it was
PROVINCE = re.compile(rf"\b({'|'.join(PROVINCES)})\b|(?<!Fort )(?<!Ft )(?<!Ft\. )\b({'|'.join(PROVINCES.values())}|Québec|Quebec)\b")
CENTRES = json.loads(gzip.decompress((ROOT / "ui" / "towns.gz").read_bytes()))
PLACES = {f"{s.code}|{s.name}": s for found in SPOTS.values() for spots in found.values() for s in spots}


def spelled(words):
    """The letters of some words, with one spelling for Saint and St."""
    return key(re.sub(r"\bsaint(e?)\b", r"st\1", words, flags=re.I))


def look(j, _):
    """One job and where it goes: its towns, why a part is not confirmed, and the towns only its description names."""
    text, location, title = j.get("description") or "", j.get("location") or "", j.get("title") or ""
    fields = work_fields(text)
    regions, unsure = resolve(j["source_id"], location, text, j.get("posting_url") or "", title, fields=fields)
    towns = [f"{code}|{town}" for code, names in regions.items() for town in names]
    given = spelled(" ".join([location, title, j.get("posting_url") or "", *fields]))
    told = [t for t in towns if t in PLACES and spelled(PLACES[t].name.split(" (")[0]) not in given]
    return {"key": j["job_key"], "source": j["source_id"], "company": j.get("company") or "", "title": title,
            "location": "; ".join(fields) or location, "towns": towns, "unsure": unsure, "told": told}


def provinces_in(words):
    """The provinces an address names."""
    names = {name: code for code, name in PROVINCES.items()} | {"Québec": "QC", "Quebec": "QC"}
    return {m[1] or names[m[2]] for m in PROVINCE.finditer(words)}


def shared_names(jobs, used):
    for town, n in used.most_common():
        spot = PLACES[town]
        others = [s for s in SPOTS[key(spot.name.split(" (")[0])][spot.code] if s is not spot and km(s.at, spot.at) > FAR and s.kind != "place"]
        if others:
            yield n, f"{town} ({spot.kind}): also " + ", ".join(f"{s.name} [{s.kind}{' of ' + s.of if s.of else ''}, {km(s.at, spot.at):.0f} km]" for s in others)


def inside_a_city(jobs, used):
    cities = [s for s in PLACES.values() if s.kind == "town" and s.weight >= 200000]
    for town, n in used.most_common():
        spot = PLACES[town]
        near = min((c for c in cities if c.code == spot.code and c is not spot), key=lambda c: km(c.at, spot.at), default=None)
        if near and spot.kind != "district" and spot.weight < near.weight / 20 and km(near.at, spot.at) < 12:
            yield n, f"{town} ({spot.kind}) is {km(near.at, spot.at):.0f} km from the centre of {near.name}"


def other_province(jobs, used):
    groups = defaultdict(list)
    for j in jobs:
        said = provinces_in(j["location"])
        out = [t for t in j["towns"] if t[:2] not in said and spelled(PLACES[t].name) not in spelled(j["location"])]
        if len(said) == 1 and out:
            groups[j["source"], j["location"][:70], ", ".join(out)].append(j["title"])
    for (source, location, out), titles in groups.items():
        yield len(titles), f"{source}: \"{location}\" also in {out} ({titles[0][:50]})"


def only_told(jobs, used):
    groups = defaultdict(list)
    for j in jobs:
        for town in j["told"]:
            groups[j["source"], town, j["location"][:50]].append(j["title"])
    for (source, town, location), titles in groups.items():
        yield len(titles), f"{source}: {town} for \"{location}\" ({titles[0][:50]})"


def foreign(jobs, used):
    groups = defaultdict(list)
    for j in jobs:
        words = [w.strip() for w in re.split(r"[;,()/|]", j["location"]) if w.strip()]
        away = [w for w in words if key(w) in abroad.FOREIGN or key(w) in abroad.CITIES_ABROAD or w in abroad.STATE_CODES - set(PROVINCES)]
        for town in j["towns"] if away else ():
            if ABROAD.get(key(town[3:]), 0) > PLACES[town].weight:
                groups[j["source"], town, j["location"][:70]].append(j["title"])
    for (source, town, location), titles in groups.items():
        yield len(titles), f"{source}: {town} for \"{location}\" ({titles[0][:50]})"


def by_default(jobs, used):
    groups = defaultdict(lambda: ([], []))
    for j in jobs:
        if home := LOCAL.get(j["source"]):
            town, name = f"{home[-2:]}|{home[:-3]}", key(home[:-3])
            if j["towns"] == [town] and name not in key(j["location"] + j["title"]):
                groups[j["source"], town][0].append(j["location"])
            elif j["towns"] and town not in j["towns"]:
                groups[j["source"], town][1].append(j["towns"][0])
    for (source, town), (default, elsewhere) in groups.items():
        if default and elsewhere:
            yield len(default), f"{source}: {len(default)} pinned in {town} by default, {len(elsewhere)} elsewhere ({', '.join(t for t, _ in Counter(elsewhere).most_common(4))}); default for \"{default[0][:50]}\""


LISTS = [("Names shared by several places", shared_names), ("Pins inside a big city with another town's name", inside_a_city),
         ("Jobs pinned outside the province in their location", other_province), ("Towns found only in the description", only_told),
         ("Foreign cities", foreign), ("Employers pinned where they may have no job", by_default)]


def totals(jobs):
    why = Counter(j["unsure"].split(":")[0] for j in jobs if j["unsure"])
    print(f"{len(jobs):,} jobs; {sum(bool(j['towns']) for j in jobs):,} on the map, {sum(not j['towns'] for j in jobs):,} without a town; "
          f"{sum(len(j['towns']) for j in jobs):,} pins in {len({t for j in jobs for t in j['towns']}):,} towns")
    print("Not (fully) confirmed: " + ", ".join(f"{n:,} {w}" for w, n in why.most_common()))


def compare(jobs, before, limit):
    old = {j["key"]: j for j in before["jobs"]}
    same = [j for j in jobs if j["key"] in old]
    print(f"\n== Compared with the saved file ({len(same):,} jobs in both)")
    moved, lost, gained, changed = defaultdict(int), defaultdict(int), 0, 0
    for j in same:
        was = old[j["key"]]["pins"]
        for town in j["towns"]:
            if was.get(town) and km(was[town], CENTRES[town]) > FAR:
                moved[f"{town}: {km(was[town], CENTRES[town]):.0f} km, from {was[town]} to {CENTRES[town]}"] += 1
        gained += bool(j["towns"]) and not was
        changed += bool(j["towns"]) and bool(was) and set(j["towns"]) != set(was)
        if was and not j["towns"]:
            lost[f"{j['source']}: \"{j['location'][:60]}\" {', '.join(was)[:80]} -> {j['unsure']}"] += 1
    print(f"{gained:,} jobs came onto the map, {sum(lost.values()):,} left it, {changed:,} changed towns")
    show("Towns that moved more than 15 km", [(n, t) for t, n in moved.items()], limit)
    show("Jobs that lost every pin", [(n, t) for t, n in lost.items()], limit)


def show(name, lines, limit):
    lines = sorted(lines, key=lambda x: (-x[0], x[1]))
    print(f"\n== {name}: {sum(n for n, _ in lines):,} jobs, {len(lines):,} lines")
    for n, line in lines[:limit]:
        print(f"{n:5}  {line}")
    if len(lines) > limit:
        print(f"       ... and {len(lines) - limit:,} more (--all)")


def main():
    args = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    args.add_argument("--all", action="store_true", help="show every line, not only the first 25 of each list")
    args.add_argument("--save", help="write each job's towns and coordinates to this file")
    args.add_argument("--compare", help="a file from --save: show what changed since")
    args = args.parse_args()
    jobs = spread(look, load_jobs(ROOT, get_today(None, ROOT)))
    unknown = {t for j in jobs for t in j["towns"] if t not in CENTRES}
    if unknown:
        raise SystemExit(f"No coordinates for {sorted(unknown)}: run scripts/build_places.py")
    totals(jobs)
    limit = 10**9 if args.all else 25
    used = Counter(t for j in jobs for t in j["towns"])
    for name, find in LISTS:
        show(name, list(find(jobs, used)), limit)
    if args.compare:
        compare(jobs, json.loads(Path(args.compare).read_text(encoding="utf-8")), limit)
    if args.save:
        rows = [{"key": j["key"], "source": j["source"], "unsure": j["unsure"], "pins": {t: CENTRES[t] for t in j["towns"]}} for j in jobs]
        Path(args.save).write_text(json.dumps({"jobs": rows}, ensure_ascii=False), encoding="utf-8")
        print(f"\nSaved to {args.save}")


if __name__ == "__main__":
    main()
