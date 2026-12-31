"""Places in Canada and what tells two of them apart. pipeline/locations.py reads postings with it.

canada.tsv, postal.tsv and abroad.tsv are written by scripts/build_places.py from GeoNames, together with the map's coordinates
(ui/towns.gz), so a town the board names is always a town the map can show."""
import math
import re
import unicodedata
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

PROVINCES = dict(AB="Alberta", BC="British Columbia", MB="Manitoba", NB="New Brunswick",
                 NL="Newfoundland and Labrador", NS="Nova Scotia", NT="Northwest Territories",
                 NU="Nunavut", ON="Ontario", PE="Prince Edward Island", QC="Québec",
                 SK="Saskatchewan", YT="Yukon")


def plain(s):
    """Without accents."""
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


@lru_cache(100_000)
def key(s):
    return re.sub("[^a-z0-9]", "", plain(s.casefold()))


class Spot(NamedTuple):
    """A place. kind: "town"; "district", a part of a city that addresses use as a town (Scarborough); "part", a neighbourhood or
    mall, which counts as its city (`of`); "place", a hamlet. `weight` grows with its people and its postal codes."""
    code: str
    name: str                                                  # as the board shows it: "Maple", "Maple (near Burlington)" for a lesser namesake
    at: tuple
    kind: str
    weight: int
    of: str


def _rows(name):
    for row in Path(__file__).with_name(name).read_text(encoding="utf-8").splitlines():
        if not row.startswith("#"):
            yield row.split("\t")


SPOTS = defaultdict(dict)                                      # {key: {province: [the likeliest place first]}}
for _code, _name, _lat, _lon, _kind, _weight, _of, _near in _rows("canada.tsv"):
    SPOTS[key(_name)].setdefault(_code, []).append(
        Spot(_code, f"{_name} (near {_near})" if _near else _name, (float(_lat), float(_lon)), _kind, int(_weight), _of))
CITIES = {k: {code: spots[0].name for code, spots in found.items() if spots[0].kind != "part"} for k, found in SPOTS.items()}
CITIES = defaultdict(dict, {k: v for k, v in CITIES.items() if v})
CITY_OF = {f"{s.code}|{s.name}": f"{s.code}|{s.of}" for found in SPOTS.values() for spots in found.values() for s in spots
           if s.kind == "district"}                            # {"ON|Scarborough": "ON|Toronto"}: a search for the city finds it too
POSTAL = {area: ((float(lat), float(lon)), code, town) for area, lat, lon, code, town in _rows("postal.tsv")}
ABROAD = {k: int(people) for k, people in _rows("abroad.tsv")}      # {city in another country: its people}

ALIASES = {"grandprairie": "grandeprairie", "fortmackay": "fortmckay", "quebeccity": "quebec", "villedequebec": "quebec", "kitchenerwaterloo": "kitchener", "montrealisland": "montreal",
           "rockyview": "rockyviewcounty", "vaudreuil": "vaudreuildorion", "valleyfield": "salaberrydevalleyfield"}
# how employers shorten a town's name; only tried when the province is known and the name as written is unknown there
SHORT = {"st": "Saint", "ste": "Sainte", "n": "North", "s": "South", "e": "East", "w": "West", "ft": "Fort", "mt": "Mount"}
FORMER = {("QC", key(old)): new for old, new in (             # towns that joined a larger one or changed name, still used in addresses
    ("Chicoutimi-Nord", "Saguenay"), ("Giffard", "Québec"), ("Cap-de-la-Madeleine", "Trois-Rivières"), ("Saint-Jean-Richelieu", "Saint-Jean-sur-Richelieu"),
    ("Asbestos", "Val-des-Sources"), ("Saint-Bruno", "Saint-Bruno-de-Montarville"), ("Ancienne-Lorette", "L'Ancienne-Lorette"), ("Sainte-Sauveur", "Saint-Sauveur"),
    ("Mount Royal", "Mont-Royal"), ("Ville Mont-Royal", "Mont-Royal"), ("Saint-Augustin", ""))}       # "St-Augustin" can be two towns
FORMER.update({("ON", "greatersudbury"): "Sudbury", ("ON", "vaughn"): "Vaughan", ("BC", "hudsonhope"): "Hudson's Hope", ("NB", "grandmananisland"): "Grand Manan", ("SK", "pinehouselake"): "Pinehouse", ("NL", "goosebay"): "Happy Valley-Goose Bay", ("YT", "dawsoncity"): "Dawson",
               ("ON", "notl"): "Niagara-on-the-Lake", ("AB", "vermillion"): "Vermilion", ("BC", "qualicum"): "Qualicum Beach"})
# spellings and parts of towns seen in private employers' lists (Walmart "VILLE SAINT LAURENT", Uhaul "Campbell Riber"; 2026-12-29)
FORMER.update({(code, key(old)): new for code, towns in {
    "QC": {"Québec": ("Lebourgneuf", "Neufchatel"), "Saint-Laurent": ("Ville Saint-Laurent", "Ville St-Laurent"), "LaSalle": ("Ville LaSalle",),
           "L'Île-Perrot": ("Île Perrot", "Lle Perrot"), "Saint-Georges": ("Saint-Georges-de-Beauce",), "Rouyn-Noranda": ("Rouyn",), "La Baie": ("Bagotville",)},
    "ON": {"St. Thomas": ("Saint Thomas",), "London": ("East London",), "Mississauga": ("Missisauga",)},
    "BC": {"Fort St. John": ("Fort Saint John",), "Tsawwassen": ("Tsawwassen First Nation",), "Campbell River": ("Campbell Riber",)},
    "AB": {"Calgary": ("North Calgary",)}, "NB": {"Tracadie-Sheila": ("Tracadie",)}}.items() for new, olds in towns.items() for old in olds})
# Names that are also ordinary words ("on Fridays", "Mental Health & Hope", "a retail trail"). They count as a town only when a
# province stands right beside them, or when they are the whole place an employer gives.
ORDINARY = set("""abercrombie academy advance alert alliance alpine amazon archive assumption attention banks banner bath bend billings blanche booth
boundary branch bright brilliant brownfield canal carbon cargill carpenter cascades casino centre cereal champion chartwell chase clair colliers
como concession conservation constance cornerstone crystal dance deadwood diamond divide domain dot downtown economy elder electric elm endeavour
enterprise entrance environ est evergreen exhibition expanse extension fairmont farewell fertile field fleet floods foreman foremost forest forget
forward foster freshwater fridays frontier fuller garnish gateway gem golden graphite greenfield halfway hall hamlet harmony hart heritage highway
hills hood hope horizon hub imperial intercity judge justice king kiosk lake lakeshore lakeside lancer landing landmark lanes lang laura lawn leader legacy
legal liberty likely lively lourdes love low loyal mainstream major manuels maple marriott mercy metropolitan mermaid milestone mineral mission mobile
monitor mountain northland northwest nursery oasis olds ops orchard orient outlet outlook paradise parent parkland peers plateau plenty pratt press price
prime progress prospect prosperity quick ranger read reading reliance reserve resource revenue reward richer ripple rivers rose royal sable salvage
shields shirley silver slope snowflake sovereign spruce standard staples star strong success sunshine superb trail tranquility tranquille turbine union
unity university upper valley veteran victory walkers walls ware warehouse wartime waterfall welcome wells winter young
ajax success rocky mining stirling summit crossing ridge river creek bay beach island islands lakes harbour point falls park village town city
central eastern western northern southern north south east west office station airport hospital clinic school college""".split()) - {"ajax"}
LETTER = dict(zip("ABCEGHJKLMNPRSTVY", "NL NS PE NB QC QC QC ON ON ON ON ON MB SK AB BC YT".split()))      # X is NT or NU


def province(s):
    return s if s in PROVINCES else CODES.get(key(s))


CODES = {key(v): c for c, v in PROVINCES.items()}
CODES.update(nouveaubrunswick="NB", terreneuve="NL", newfoundland="NL", labrador="NL", colombiebritannique="BC", nouvelleecosse="NS",
             ileduprinceedouard="PE", terreneuveetlabrador="NL", terreneuvelabrador="NL", territoiresdunordouest="NT", princeedwardisl="PE",
             pei="PE", yukonterritory="YT", provinceduquebec="QC", provincedequebec="QC", bccanada="BC", newfoundlandlabrador="NL", yk="YT", nwt="NT")


def km(a, b):
    """The distance between two (latitude, longitude) points."""
    la, lb = math.radians(a[0]), math.radians(b[0])
    h = math.sin((lb - la) / 2) ** 2 + math.cos(la) * math.cos(lb) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def named(words, code):
    """Every place of a province with this name, likeliest first, also when it is shortened ("St-Georges", "N Vancouver") or old."""
    if exact := re.fullmatch(r"(.+) \(near (.+?)\)?", words):       # a lesser namesake, as the board writes it
        return [s for s in SPOTS.get(key(exact[1]), {}).get(code, []) if key(s.name) == key(words)]
    k = key(words)
    k = ALIASES.get(k, k)
    if spots := SPOTS.get(k, {}).get(code):
        return spots
    m = re.match(r"(Ft|Mt|Ste?|[NSEW])\b[-. ]*(?=\w)", words, re.I)
    full = SHORT[m[1].lower()] + words[m.end():] if m else words
    full = key(re.sub(r"\b(Ste?)\b[-. ]*(?=\w)", lambda s: SHORT[s[1].lower()], full, flags=re.I))       # "Baie St-Paul"
    if (code, full) in FORMER:
        full = key(FORMER[code, full])
    return SPOTS.get(full, {}).get(code, [])


def city_of(spot):
    """The city a neighbourhood or district lies in."""
    return next(iter(SPOTS.get(key(spot.of), {}).get(spot.code, [])), None) if spot.of else None


def likeliest(spots, near=(), beside=()):
    """The place meant among namesakes of one province, or None when it is not clear. `near`: where the posting's postal code lies;
    `beside`: the other towns it names. A real town comes before a hamlet or a neighbourhood; two real towns, or a hamlet and a
    neighbourhood, can be told apart only by what stands beside them."""
    if not spots:
        return None
    first = spots[0]
    others = [s for s in spots[1:] if km(s.at, first.at) > 25]
    if not others:
        return first
    for s in spots:
        # "Bellevue, Edmonton, AB", but "Montreal or St. Georges" is not a corner of Montréal
        if s.of and first.weight < 20 * max(s.weight, 200) and any(t.code == s.code and s.of in (t.name, t.of) for t in beside):
            return s
    if near or beside and first.weight < 3000:
        close = sorted((min(km(s.at, at) for at in near or [t.at for t in beside]), n) for n, s in enumerate([first, *others]))
        if close[0][0] <= 40 and close[1][0] > 2 * close[0][0] + 20:
            return [first, *others][close[0][1]]
    if first.kind == "part" and any(s.kind != "part" or s.weight > first.weight / 5 for s in others) or not first.weight:
        return None
    return None if any(s.kind != "part" and s.weight >= first.weight / 3 for s in others) else first


def among(spots):
    """The places of one list, each beside the others: in "Kingston, Sharbot Lake, Sydenham, Amherstview" Sydenham is the village north of
    Kingston, not the larger one near Owen Sound. Only a namesake that is a town itself, and of a like size, can take the place."""
    def gap(spot, chosen):
        return min(km(spot.at, other.at) for other in spots if other is not chosen)

    for n, s in enumerate(spots) if 1 < len(spots) < 30 else ():             # a list of every town in a province tells nothing
        if s.weight < 5000 and s.kind == "town":
            same = [t for t in SPOTS.get(key(re.sub(r" \(near .+", "", s.name)), {}).get(s.code, ()) if t.kind == "town" and t is not s and (not t.weight or t.weight >= s.weight / 5)]
            nearest = min(same, key=lambda t: gap(t, s), default=None)
            if nearest and nearest not in spots and gap(nearest, s) < 60 and gap(s, s) > 3 * gap(nearest, s) + 30:
                spots = [*spots[:n], nearest, *spots[n + 1:]]
    return spots


def only_one(words):
    """Whether Canada has a single place with this name."""
    spots = sorted((s for some in SPOTS.get(key(words), {}).values() for s in some), key=lambda s: -s.weight)
    return bool(spots) and all(km(s.at, spots[0].at) <= 25 or not s.weight and spots[0].weight >= 400 for s in spots)


def a_name(words):
    """Whether some place in Canada has this name: Fort Saskatchewan is one, "Burlington Ontario" is not."""
    return key(words) in SPOTS or key(words) in ALIASES


def well_known(words):
    """The one town in Canada that a name without its province means: far larger than its namesakes."""
    full = key(re.sub(r"^(Ste?)\b[-. ]+(?=\w)", lambda m: SHORT[m[1].lower()] + "-", words, flags=re.I))
    # "St-Georges" is French: Saint-Georges; "St Laurent" can be Saint-Laurent, QC as well as St. Laurent, MB
    names = {full} if re.match(r"Ste?-", words, re.I) else {key(words)}
    if all(s[0].weight < 5000 for s in SPOTS.get(ALIASES.get(key(words), key(words)), {}).values()):
        names.add(full)
    spots = sorted((s[0] for k in names for s in SPOTS.get(ALIASES.get(k, k), {}).values() if s[0].kind in ("town", "district")), key=lambda s: -s.weight)
    return spots[0] if spots and (len(spots) == 1 or spots[1].weight * 4 <= spots[0].weight) else None


def abroad(words, weight, alone=False, among=False):
    """Whether a name without a province is rather the city in another country: Atlanta, Paris, or London `among` cities abroad.
    `alone`: it is all that an employer in Canada says ("Huntsville")."""
    k, limit = key(words), 100000
    people = ABROAD.get(ALIASES.get(k, k), 0)
    if among:
        return people > weight
    return people > 10 * weight and weight < limit and not (alone and (weight >= limit / 10 or people < limit))
