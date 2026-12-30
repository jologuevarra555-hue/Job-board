"""Makes the board's list of Canadian places, and the map's coordinates for them, from GeoNames.

    python3 scripts/build_places.py                    downloads the files (download.geonames.org) and writes the two lists
    python3 scripts/build_places.py --from FOLDER      uses files that are already there (their names: FILES below)
    python3 scripts/build_places.py --check            says what would change, writes nothing

It writes pipeline/canada.tsv (read by pipeline/locations.py) and ui/towns.gz (read by the map and the distance search) from the same
places, so the names on the board, in the place filter and on the map always agree. Run it again when GeoNames has newer places.
It also writes pipeline/postal.tsv (where the first half of each postal code lies) and pipeline/abroad.tsv (cities in other countries,
with their people), which help to choose between places with the same name.

Many names stand for several places in one province: Fairview is a town in northern Alberta and a part of Calgary. All of them are
kept, the likeliest first, chosen by evidence and not by the order of the file:
 * a real town comes before a neighbourhood;
 * then the one that Canada Post's addresses mean (how many postal codes carry the name, and where they are);
 * then the one with the most people. GeoNames sometimes gives a namesake the wrong number of people (a village in Abitibi has
   those of Saint-Lambert near Montréal), which is why the addresses come first.

Kinds: "town"      a municipality or a place with postal codes or people of its own
       "place"     a hamlet or locality that only its name is known of
       "district"  a part of a city that addresses use as the town (North York, Kanata): it keeps its own pin
       "part"      any other neighbourhood or shopping area: the job is shown at its city (the `of` column)
Columns: province, name, latitude, longitude, kind, weight (people, or postal codes x 45), of (the city it is part of),
near (only for a namesake: the larger town close to it, which tells it apart: "Maple (near Burlington)")."""
import argparse
import gzip
import io
import json
import math
import re
import statistics
import sys
import unicodedata
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLACES, TOWNS = ROOT / "pipeline" / "canada.tsv", ROOT / "ui" / "towns.gz"
POSTAL, ABROAD = ROOT / "pipeline" / "postal.tsv", ROOT / "pipeline" / "abroad.tsv"
CREDIT = "https://download.geonames.org/export/ | CC BY 4.0 https://creativecommons.org/licenses/by/4.0/"
HOST = "https://download.geonames.org/export/"
FILES = {"CA.zip": "dump/CA.zip", "CA_full.csv.zip": "zip/CA_full.csv.zip", "cities15000.zip": "dump/cities15000.zip"}
PROVINCES = {"01": "AB", "02": "BC", "03": "MB", "04": "NB", "05": "NL", "07": "NS", "08": "ON", "09": "PE", "10": "QC", "11": "SK",
             "12": "YT", "13": "NT", "14": "NU"}
MUNICIPAL = {"ADM3", "ADM4"}
SEATS = {"PPLC", "PPLA", "PPLA2", "PPLA3", "PPLA4"}
GONE = {"PPLQ", "PPLW", "PPLH"}                 # abandoned, destroyed or former places
PEOPLE, RURAL = 45, 400                         # about how many people share a postal code: in a city, and in the country ("T0K 2S0")
# Cities that joined a larger one but still have a municipal record of their own in GeoNames.
FORMER_CITIES = {**{f"ON|{name}": "Toronto" for name in ("North York", "Scarborough", "Etobicoke", "York", "East York")},
                 **{f"ON|{name}": "Cambridge" for name in ("Preston", "Hespeler")},
                 **{f"QC|{name}": "Saguenay" for name in ("Chicoutimi", "Jonquière", "La Baie")},
                 **{f"QC|{name}": "Québec" for name in ("La Haute-Saint-Charles", "Val-Bélair", "Loretteville")}}
# Parts of a city that job postings use as the town itself ("Barrhaven, ON"), the way they do Scarborough or Dartmouth.
USED_AS_TOWNS = {f"{code}|{name}" for code, names in {
    "BC": "Cloverdale|Ladner|North Delta|South Surrey",
    "NS": "Beechville|Sydney River",
    "ON": "Barrhaven|Beeton|Bells Corners|Bolton|Brooklin|Don Mills|Downsview|Mimico|Orono|Port Credit|Streetsville|Weston|Willowdale",
    "QC": "Cap-Rouge|Iberville|Lachenaie|Le Gardeur|Lennoxville|Loretteville|Pintendre|Sainte-Dorothée|Sainte-Foy|Sillery|Val-Bélair|Vimont",
}.items() for name in names.split("|")}
# Names that no place has any more, or that mean a whole region: pipeline/locations.py knows them.
RENAMED = {"AB|fortmackay": "Fort McKay"}                         # GeoNames has another spelling than the place itself
SAME_PLACE = {("ON", "Armstrong Station"): "Armstrong"}            # the post office's name for a village that everybody calls otherwise
LEFT_OUT = {"QC|asbestos", "QC|saintbruno", "ON|greatersudbury", "ON|niagara", "ON|muskoka", "YT|dawsoncity"}
# Places that are missing from GeoNames' towns, or stand there under another kind.
ADDED = {"AB|Tsuut'ina": (50.97789, -114.33811), "BC|Salt Spring Island": (48.81852, -123.49061), "NL|Hermitage": (47.53325, -55.93164),
         "ON|Darlington": (43.98342, -78.76626), "PE|New Annan": (46.42, -63.709), "PE|Slemon Park": (46.43483, -63.82092),
         "SK|Lloydminster": (53.28, -109.99), "QC|Deschambault": (46.64802, -71.9268), "AB|Rocky View County": (51.23269, -114.25232),
         "AB|Sturgeon County": (53.81824, -113.52202), "ON|Little Britain": (44.28, -78.86), "MB|Lundar": (50.692, -98.034)}


def key(s):
    s = unicodedata.normalize("NFKD", s.casefold()).encode("ascii", "ignore").decode()
    return re.sub("[^a-z0-9]", "", s)


def km(a, b):
    lat, lon, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat) / 2) ** 2 + math.cos(lat) * math.cos(lat2) * math.sin((lon2 - lon) / 2) ** 2
    return 12742 * math.asin(math.sqrt(min(1, h)))


def reach(people):
    """How far a city's own neighbourhoods lie from its centre, in km."""
    return 1.6 * math.sqrt(people / 2500 / math.pi)


def read(folder):
    """{name: bytes} of these files, from a folder or from GeoNames."""
    if folder:
        return {name: (Path(folder) / name).read_bytes() for name in FILES}
    got = {}
    for name, path in FILES.items():
        with urllib.request.urlopen(HOST + path, timeout=120) as answer:
            got[name] = answer.read()
    return got


def table(packed, name):
    with zipfile.ZipFile(io.BytesIO(packed)) as z:
        return [line.split("\t") for line in z.read(name).decode("utf-8").splitlines()]


def people_served(points):
    """About how many people get mail at these postal codes."""
    return sum(RURAL if rural else PEOPLE for *_, rural in points)


def postal(rows):
    """{province|key: (the name, [(latitude, longitude, whether it is in the country) for each of its postal codes])}"""
    found = defaultdict(lambda: ["", []])
    for r in rows:
        if r[4] in PROVINCES.values() and r[2] and not re.search(r" Co$| C$|^Dsl |^Rr ", r[2]):
            name = SAME_PLACE.get((r[4], r[2]), r[2])
            entry = found[f"{r[4]}|{key(name)}"]
            entry[0] = entry[0] or name
            entry[1].append((float(r[9]), float(r[10]), r[1][1] == "0"))
    return found


def spelling(name):
    """The better of two spellings: with its accents, and without the capitals of "Burk'S Falls" and "Niagara-On-The-Lake"."""
    return sum(ord(c) > 127 for c in name), not re.search(r"['’]S\b|-(?:On|The|Sur|De|Du|Des|La|Le|Aux)-", name), name


def tidy(name):
    """Canada Post's capitals, as people write them: "Saint-Simon-De-Bagot" -> "Saint-Simon-de-Bagot"."""
    name = re.sub(r"(?<=-)(?:On|The|Sur|De|Du|Des|La|Le|Les|Aux|Et|En)(?=-)", lambda m: m[0].lower(), name)
    return re.sub(r"\bMc([a-z])", lambda m: "Mc" + m[1].upper(), re.sub(r"(?<=['’])S\b", "s", name))


def names_in_use():
    """How the board writes each place now: {province|key: name}. A name stays as it is, because people's saved filters hold it."""
    if not PLACES.exists():
        return {}
    rows = [row.split("\t") for row in PLACES.read_text(encoding="utf-8").splitlines() if not row.startswith("#")]
    return {f"{r[0]}|{key(r[1])}": r[1] for r in rows}


def clusters(records):
    """The records of one name that lie together (a town and its municipality) as one place."""
    groups = []
    for r in sorted(records, key=lambda r: (r["code"] in MUNICIPAL, -r["people"])):
        near = next((g for g in groups if km(g[0]["at"], r["at"]) <= 15), None)
        if near:
            near.append(r)
        else:
            groups.append([r])
    return groups


LONG = {"st": "Saint", "ste": "Sainte"}


def one_spelling(found):
    """'St-Jean-Port-Joli' and 'Saint-Jean-Port-Joli', each half of one village, as one place under the full name."""
    full = {}
    for p in found:
        full.setdefault((p["province"], key(re.sub(r"\b(St|Ste)\b[-. ]*(?=\w)", lambda m: LONG[m[1].lower()], p["name"], flags=re.I))), []).append(p)
    for (_, name), same in full.items():
        for p in same:
            if p["key"] != name and (whole := next((q for q in same if q["key"] == name and km(p["at"], q["at"]) < 6), None)):
                if p["served"] > whole["served"]:
                    whole["at"], whole["area"] = p["at"], p["area"] or whole["area"]
                whole.update(people=max(p["people"], whole["people"]), served=p["served"] + whole["served"], mail=p["mail"] + whole["mail"],
                             codes=p["codes"] | whole["codes"], areas=p["areas"] | whole["areas"])
                found.remove(p)
    return found


def places(geo, codes, used):
    mail = postal(codes)
    by_name = defaultdict(list)
    for r in geo:
        cls, code, province = r[6], r[7], PROVINCES.get(r[10])
        name = SAME_PLACE.get((province, r[1].strip()), r[1].strip())
        # GeoNames has a few villages as an "area" (Starbuck, MB); their mail shows that people live there
        village = cls == "L" and code == "AREA" and any(km(at[:2], (float(r[4]), float(r[5]))) <= 40 for at in mail.get(f"{province}|{key(name)}", (0, ()))[1])
        if not province or not (cls == "P" and code not in GONE or code in MUNICIPAL and not re.fullmatch(r"Ward \d+", name) or village):
            continue
        if f"{province}|{key(name)}" in LEFT_OUT:
            continue
        # a locality is only a name on a map, unless people live there or get mail there
        if code == "PPLL" and not int(r[14] or 0) and f"{province}|{key(name)}" not in mail:
            continue
        by_name[f"{province}|{key(name)}"].append(
            {"name": name, "code": code, "at": (float(r[4]), float(r[5])), "people": int(r[14] or 0), "area": (r[10], r[11], r[12])})
    out = []
    for name, records in by_name.items():
        found = mail.get(name)
        for group in clusters(records):
            towns = [r for r in group if r["code"] not in MUNICIPAL] or group
            main = max(towns, key=lambda r: (r["code"] in SEATS, r["people"], r["code"] != "PPLX"))
            written = max((r["name"] for r in group), key=spelling)
            out.append({"province": name[:2], "key": name[3:], "name": written, "at": main["at"], "area": main["area"],
                        "areas": {r["area"] for r in group}, "codes": {r["code"] for r in group},
                        "people": max(r["people"] for r in group),
                        "mail": [at for at in found[1] if km(at[:2], main["at"]) <= 40] if found else []})
    # a name can have its postal codes within 40 km of two namesakes: they belong to the nearer one
    by_name = defaultdict(list)
    for p in out:
        by_name[p["province"], p["key"]].append(p)
    for (province, k), same in by_name.items():
        if len(same) > 1 and sum(bool(p["mail"]) for p in same) > 1:
            for p in same:
                p["mail"] = []
            for at in mail[f"{province}|{k}"][1]:
                nearest = min(same, key=lambda p: km(at[:2], p["at"]))
                if km(at[:2], nearest["at"]) <= 40:
                    nearest["mail"].append(at)
    # towns that only Canada Post names, or that lie far from every place GeoNames has under that name (Glencairn is not only in Ottawa)
    for name, (written, at) in mail.items():
        if not any(p["mail"] for p in by_name.get((name[:2], name[3:]), ())) and name not in LEFT_OUT:
            middle = (round(statistics.median(a[0] for a in at), 5), round(statistics.median(a[1] for a in at), 5))
            if sum(km(a[:2], middle) <= 25 for a in at) > len(at) / 2:          # else its codes lie apart, and nobody knows where it is
                out.append({"province": name[:2], "key": name[3:], "name": written, "at": middle, "area": None, "areas": set(),
                            "codes": {"MAIL"}, "people": 0, "mail": at})
    for name, at in ADDED.items():
        if not any(p["province"] == name[:2] and p["key"] == key(name[3:]) and p["codes"] != {"MAIL"} and km(p["at"], at) < 15 for p in out):
            out = [p for p in out if not (p["province"] == name[:2] and p["key"] == key(name[3:]) and p["codes"] == {"MAIL"})]
            out.append({"province": name[:2], "key": key(name[3:]), "name": name[3:], "at": at, "area": None, "areas": set(), "codes": {"ADDED"},
                        "people": 1000, "mail": []})
    for p in out:
        p["served"], p["mail"] = people_served(p["mail"]), len(p["mail"])
        p["name"] = RENAMED.get(f'{p["province"]}|{p["key"]}') or used.get(f'{p["province"]}|{p["key"]}') or tidy(p["name"])
    return one_spelling(out)


def sort_out(found):
    """Which city each neighbourhood belongs to, the kind of every place, and the likeliest of its namesakes first."""
    cities = [p for p in found if p["people"] >= 20000 and p["codes"] - {"PPLX", "PPLL"}]
    for p in found:
        p["weight"] = max(p["served"], p["people"])
        city = None
        for c in cities:
            if c is not p and c["province"] == p["province"] and c["people"] > 1.5 * p["weight"] and abs(c["at"][0] - p["at"][0]) < .4:
                gap, together = km(c["at"], p["at"]), p["areas"] & c["areas"]
                if not together and p["area"] and p["area"][2] and c["area"][2]:
                    continue                                          # across a municipal border: Thornhill is not in Toronto
                # a place that gets its own mail counts as part of the city a little further out (Kanata, 18 km from Ottawa's centre)
                if gap <= reach(c["people"]) * ((1.4 if p["mail"] >= 40 else 1) if together else .55) and (not city or (bool(together), c["people"] / (gap + 2)) > city[1]):
                    city = c, (bool(together), c["people"] / (gap + 2))
        p["of"] = city[0]["name"] if city else ""
        own = p["codes"] & (SEATS | {"ADM3"})                     # a municipality of its own, however close to a larger one (Longueuil)
        if f'{p["province"]}|{p["name"]}' in FORMER_CITIES and (p["mail"] or p["people"]):
            p["of"], own = FORMER_CITIES[f'{p["province"]}|{p["name"]}'], False
        if p["of"] and not own or p["codes"] <= {"PPLX", "ADM4"}:
            used = p["mail"] >= 30 or f'{p["province"]}|{p["name"]}' in USED_AS_TOWNS
            p["kind"] = ("district" if p["of"] else "town") if used else "part" if p["of"] else "place"
        else:
            p["kind"] = "town" if p["mail"] or p["people"] >= 300 or p["codes"] & (MUNICIPAL | SEATS) else "place"
        if p["kind"] in ("town", "place"):
            p["of"] = ""
    at_home = {(p["province"], p["name"]): p for p in found if p["kind"] in ("town", "district", "part")}
    for p in found:                                               # a neighbourhood of a neighbourhood counts as the city around both
        while p["of"] and (around := at_home.get((p["province"], p["of"]))) and around["kind"] == "part" and around["of"] != p["of"]:
            p["of"] = around["of"]
    rank = {"town": 0, "district": 0, "place": 1, "part": 2}
    names = defaultdict(list)
    for p in found:
        names[p["province"], p["key"]].append(p)
    larger = [p for p in found if p["kind"] == "town" and p["weight"] >= 3000]
    for same in names.values():
        # people counted at the wrong namesake: the addresses say which place that number belongs to
        for p in same:
            if not p["mail"] and any(q["served"] >= p["weight"] / 2 for q in same if q["mail"]) and p["kind"] != "part":
                p["weight"] = 0
        same.sort(key=lambda p: (rank[p["kind"]], -p["weight"], -len(p["codes"]), p["at"]))
        for p in same:
            p["near"] = ""
        for p in same[1:]:
            taken = {q["near"] for q in same}                     # each label stands for one place
            near = [q for q in larger if q["key"] != p["key"] and q["name"] not in taken and abs(q["at"][0] - p["at"][0]) < 1.5]
            p["near"] = p["of"] if p["of"] and p["of"] not in taken else \
                min(near, key=lambda q: km(q["at"], p["at"]))["name"] if near else "%.1f, %.1f" % p["at"]
    return [p for _, same in sorted(names.items()) for p in same]


def lines(found):
    yield "# Canadian places from GeoNames (CA.zip, CA_full.csv.zip), written by scripts/build_places.py: change that, not this file"
    yield "# " + CREDIT
    yield "# province, name, latitude, longitude, kind, weight, of, near"
    for p in found:
        yield "\t".join((p["province"], p["name"], f'{p["at"][0]:.5g}'.rstrip(), f'{p["at"][1]:.7g}', p["kind"], str(p["weight"]), p["of"], p["near"]))


def label(name, near):
    return f"{name} (near {near})" if near else name


def coordinates(found):
    """{"AB|Fairview": [latitude, longitude]} of every place that can have a pin."""
    return {f'{p["province"]}|{label(p["name"], p["near"])}': [round(p["at"][0], 5), round(p["at"][1], 5)] for p in found if p["kind"] != "part"}


def postal_areas(codes):
    """The first three characters of the postal codes: where they lie, and the town most of their addresses name."""
    areas = defaultdict(list)
    for r in codes:
        areas[r[1][:3]].append(r)
    yield "# The first half of each postal code, from GeoNames (CA_full.csv.zip), written by scripts/build_places.py: area, latitude, longitude, province, town"
    yield "# " + CREDIT
    for area, rows in sorted(areas.items()):
        towns = defaultdict(int)
        for r in rows:
            towns[r[4], r[2]] += 1
        (province, town), _ = max(towns.items(), key=lambda t: t[1])
        yield "\t".join((area, "%.3f" % statistics.median(float(r[9]) for r in rows), "%.3f" % statistics.median(float(r[10]) for r in rows), province, town))


def abroad(cities, found):
    """Cities in other countries: the large ones, and any that shares its name with a place in Canada."""
    here, people = {p["key"] for p in found}, defaultdict(int)
    for r in cities:
        if r[8] != "CA":
            for k in {key(r[1]), key(r[2])} - {""}:
                people[k] = max(people[k], int(r[14] or 0))
    yield "# Cities outside Canada from GeoNames (cities15000.zip), written by scripts/build_places.py: name as locations.key() writes it, people"
    yield "# " + CREDIT
    for k, n in sorted(people.items()):
        if n >= 100000 or k in here:
            yield f"{k}\t{n}"


def main():
    args = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    args.add_argument("--from", dest="folder")
    args.add_argument("--check", action="store_true")
    args = args.parse_args()
    files = read(args.folder)
    codes = table(files["CA_full.csv.zip"], "CA_full.txt")
    found = sort_out(places(table(files["CA.zip"], "CA.txt"), codes, names_in_use()))
    text, at = "\n".join(lines(found)) + "\n", coordinates(found)
    before = json.loads(gzip.decompress(TOWNS.read_bytes())) if TOWNS.exists() else {}
    moved = [n for n in at if n in before and km(at[n], before[n]) > 15]
    kinds = defaultdict(int)
    for p in found:
        kinds[p["kind"]] += 1
    print(f"{len(found):,} places ({', '.join(f'{n:,} {k}' for k, n in sorted(kinds.items()))}); {len(at):,} with a pin; "
          f"{len(moved):,} moved more than 15 km from the last list")
    if args.check:
        print("\n".join(sorted(moved)))
        return
    PLACES.write_text(text, encoding="utf-8")
    POSTAL.write_text("\n".join(postal_areas(codes)) + "\n", encoding="utf-8")
    ABROAD.write_text("\n".join(abroad(table(files["cities15000.zip"], "cities15000.txt"), found)) + "\n", encoding="utf-8")
    TOWNS.write_bytes(gzip.compress(json.dumps(at, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9, mtime=0))


if __name__ == "__main__":
    sys.exit(main())
