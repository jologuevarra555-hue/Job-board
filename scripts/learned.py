"""What the Improvement Manager has learned, in plain English, and the way back (pipeline/learned.py).

    python3 scripts/learned.py                 what was learned
    python3 scripts/learned.py versions        every version, and which one is in force
    python3 scripts/learned.py undo            back to the version before
    python3 scripts/learned.py undo 3          back (or forward) to version 3; 0: forget everything and do it the usual way
    --folder FOLDER                            where it is kept, when that is not /work/learned

On the owner's computer:  scraper learned  and  scraper undo"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import learned  # noqa: E402


def _ways(methods) -> str:
    return ", then ".join(learned.plain(m) for m in methods)


def show(where) -> int:
    now, said = learned.load(where), learned.summary(where)
    remembered = sum(said["attempts"].values())
    if not now["version"]:
        print(f"Nothing learned is in use: everything goes the usual way. {remembered:,} attempts are remembered.")
    else:
        print(f"Version {now['version']}, learned on {now['day']}. {remembered:,} attempts are remembered.")
        if now["why"]:
            print(f"  {now['why']}")
        if said["good"] and said["good"] != now["version"]:
            print(f"  The last version marked as good is {said['good']}.")
    shared = {k: v for k, v in sorted(now["methods"].items()) if not k.startswith("site:")}
    for title, rows in (("What works best for each hiring system", {k: v for k, v in shared.items() if not k.startswith("cause:")}),
                        ("What works best after a failure", {k[6:]: v for k, v in shared.items() if k.startswith("cause:")})):
        if rows:
            print(f"\n{title}:")
            for name, methods in rows.items():
                print(f"  {name:<32} {_ways(methods)}")
    if sites := len(now["methods"]) - len(shared):
        print(f"\n{sites:,} {'websites have an order of their own' if sites > 1 else 'website has an order of its own'}.")
    if now["kept"]:
        print("\nWon by an experiment:")
        for k in now["kept"]:
            print(f"  {learned.plain(k['method'])}" + (f" for {k['system']}" if k.get("system") else "") + (f" after \"{k['cause']}\"" if k.get("cause") else ""))
    if now["rhythm"]:
        busy = sorted(now["rhythm"].items(), key=lambda row: (-row[1], row[0]))[:8]
        print(f"\n{len(now['rhythm']):,} employers posted jobs lately. New jobs a week: " + ", ".join(f"{name} {n:g}" for name, n in busy) + ".")
    for part, title in (("systems", "What you decided, by hiring system"), ("flags", "What you decided, by warning")):
        if rows := now["choices"][part]:
            print(f"\n{title}:")
            for name, (yes, no) in sorted(rows.items(), key=lambda row: (-sum(row[1]), row[0]))[:12]:
                print(f"  {learned.KINDS.get(name, name) if part == 'flags' else name:<60} approved {yes}, rejected {no}")
    if said["last"]:
        print("\nLast changes:")
        for m in said["last"][:5]:
            print(f"  {m['day']}  " + (f"version {m['version']}" if m["version"] else "the usual way") + f": {m['why']}")
        print("\nTo go back one version:  scraper undo     To version 3, for example:  scraper undo 3     All versions:  scraper learned versions")
    return 0


def versions(where) -> int:
    now, good, found = learned.load(where)["version"], learned.last_good(where), learned.versions(where)
    if not found:
        print("There is no version yet.")
    for v in found:
        marks = [*(["IN USE"] if v["version"] == now else []), *(["marked as good"] if v["version"] == good else [])]
        print(f"{v['version']:>5}  {v['day']}  made from {v['from']}  {v['why']}" + (f"  ({', '.join(marks)})" if marks else ""))
    return 0


def undo(where, to) -> int:
    before = learned.load(where)["version"]
    if to is not None and to and to not in [v["version"] for v in learned.versions(where)]:
        print(f"There is no version {to} that can be read. Nothing was changed.")
        return 1
    now = learned.undo(where, to)
    called = lambda n: f"version {n}" if n else "the usual way (nothing learned)"  # noqa: E731
    if now == before:
        failed = bool(before) if to is None else to != before
        print(f"Nothing was changed: in use is {called(now)}." + (" It could not be written down. Is the disk full?" if failed else ""))
        return int(failed)
    print(f"Done: from {called(before)} to {called(now)}." + (f" Version {before} is kept:  scraper undo {before}  brings it back." if before else ""))
    print(("What was undone is only learned again from new attempts. " if now < before else "") + "The programs use this from their next turn.")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="What was learned, and the way back.")
    parser.add_argument("--folder", type=Path)
    parser.add_argument("what", nargs="?", choices=("show", "versions", "undo"), default="show")
    parser.add_argument("number", nargs="?", type=int)
    args = parser.parse_args(argv)
    where = args.folder or learned.folder()
    if where is None:
        print("This only works on the computer that collects the jobs. There, type:  scraper learned")
        return 1
    return undo(where, args.number) if args.what == "undo" else {"show": show, "versions": versions}[args.what](where)


if __name__ == "__main__":
    sys.exit(main())
