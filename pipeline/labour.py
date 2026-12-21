"""Canada's labour market, by province, from Statistics Canada's Web Data Service (official, free, no key).

    python -m pipeline.labour            fetch now and write data/labour.json
    python -m pipeline.labour --if-due   only when the saved copy is older than REFRESH_HOURS (what Collect jobs runs)

Two tables, read the same way: the table's metadata names every dimension and member, the members are picked by name
(so a renumbered member cannot silently swap one figure for another), then one request asks for the latest months of
every series at once.

    14-10-0287-01  Labour Force Survey, monthly, seasonally adjusted: unemployment, employment and participation rates
    14-10-0432-01  Job Vacancy and Wage Survey, monthly: job vacancies, vacancy rate, average offered hourly wage

The board shows these figures beside the jobs (ui/labour.js). A failure never touches the saved copy."""
import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .fetch import UA, robots_allows
from .storage import read_json, write_json_atomic

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "labour.json"
WDS = "https://www150.statcan.gc.ca/t1/wds/rest/"
REFRESH_HOURS = 12           # Collect jobs runs every 3 hours; the figures change once a month
MONTHS = 121                 # ten years and the month before, for the history chart and the change
MAX_BYTES = 8_000_000

AREAS = {"Canada": "CA", "Newfoundland and Labrador": "NL", "Prince Edward Island": "PE", "Nova Scotia": "NS",
         "New Brunswick": "NB", "Quebec": "QC", "Ontario": "ON", "Manitoba": "MB", "Saskatchewan": "SK",
         "Alberta": "AB", "British Columbia": "BC", "Yukon": "YT", "Northwest Territories": "NT", "Nunavut": "NU"}

# key: (measure dimension's member name, unit, decimals). Every other dimension takes the first name in PREFER it has,
# else its first member (Statistics Canada lists the total first).
TABLES = [
    {"pid": 14100287, "id": "14-10-0287-01", "title": "Labour force characteristics, monthly, seasonally adjusted",
     "measure": "Labour force characteristics",
     "measures": {"unemployment_rate": "Unemployment rate", "employment_rate": "Employment rate"}},
    # The monthly survey leaves out the territories; Statistics Canada publishes them as three-month averages
    {"pid": 14100292, "id": "14-10-0292-01", "average": "3-month average",
     "title": "Labour force characteristics by territory, three-month moving average, seasonally adjusted",
     "measure": "Labour force characteristics",
     "measures": {"unemployment_rate": "Unemployment rate", "employment_rate": "Employment rate"}},
    # Pay: the Survey of Employment, Payrolls and Hours, all industries
    {"pid": 14100223, "id": "14-10-0223-01",
     "title": "Employment and average weekly earnings (including overtime) for all employees by province and "
              "territory, monthly, seasonally adjusted",
     "measure": "Estimate",
     "measures": {"weekly_earnings": "Average weekly earnings including overtime for all employees"}},
]
PREFER = ["Total - Gender", "Both sexes", "15 years and over", "Estimate", "Seasonally adjusted",
          "Unadjusted", "Total, all occupations", "Total, all industries",
          "Industrial aggregate excluding unclassified businesses"]   # the total Statistics Canada headlines for pay
UNITS = {"unemployment_rate": "%", "employment_rate": "%", "weekly_earnings": "$/wk"}


class LabourError(Exception):
    pass


def post(method, payload, *, timeout=30, retries=2, opener=urlopen):
    url = WDS + method
    body = json.dumps(payload).encode()
    for attempt in range(retries + 1):
        try:
            req = Request(url, data=body, headers={"User-Agent": UA, "Content-Type": "application/json",
                                                   "Accept": "application/json"})
            with opener(req, timeout=timeout) as r:
                raw = r.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise LabourError(f"{method}: answer larger than {MAX_BYTES} bytes")
            return json.loads(raw)
        except (HTTPError, URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise LabourError(f"{method}: {e}") from e


def norm(s) -> str:
    return " ".join(str(s or "").replace("\u00e9", "e").split()).casefold()


def pick(members, names):
    by = {norm(m.get("memberNameEn")): m for m in members}
    for n in names:
        if norm(n) in by:
            return by[norm(n)]
    return min(members, key=lambda m: m.get("memberId", 0)) if members else None


def coordinates(meta: dict, table: dict) -> list:
    """[(area code, measure key, coordinate)] for every area and measure the table has."""
    dims = sorted(meta.get("dimension") or [], key=lambda d: d.get("dimensionPositionId", 0))
    if not dims:
        raise LabourError(f"{table['id']}: metadata has no dimensions")
    geo = next((d for d in dims if norm(d.get("dimensionNameEn")).startswith("geography")), None)
    measure = next((d for d in dims if norm(d.get("dimensionNameEn")) == norm(table["measure"])), None)
    if not geo or not measure:
        raise LabourError(f"{table['id']}: geography or {table['measure']!r} dimension missing")
    fixed = {}
    for d in dims:
        if d is not geo and d is not measure:
            m = pick(d.get("member") or [], PREFER)
            if not m:
                raise LabourError(f"{table['id']}: dimension {d.get('dimensionNameEn')!r} has no members")
            fixed[d["dimensionPositionId"]] = m["memberId"]
    areas = [(AREAS[n], m["memberId"]) for m in geo.get("member") or [] if (n := m.get("memberNameEn")) in AREAS]
    meas = {norm(m.get("memberNameEn")): m["memberId"] for m in measure.get("member") or []}
    out = []
    for key, name in table["measures"].items():
        if norm(name) not in meas:
            raise LabourError(f"{table['id']}: no {name!r} in {table['measure']!r}")
        for code, gid in areas:
            ids = []
            for pos in range(1, 11):
                if pos == geo["dimensionPositionId"]:
                    ids.append(gid)
                elif pos == measure["dimensionPositionId"]:
                    ids.append(meas[norm(name)])
                else:
                    ids.append(fixed.get(pos, 0))
            out.append((code, key, ".".join(map(str, ids))))
    return out


def month(ref: str) -> str:
    return str(ref)[:7]


def same_coordinate(c: str) -> str:
    """'1.2.0.0' and '1.2' name the same series: trailing zeros are dropped before comparing."""
    parts = str(c).split(".")
    while parts and parts[-1] in ("0", ""):
        parts.pop()
    return ".".join(parts)


def read_table(table: dict, call=post) -> tuple:
    got = call("getCubeMetadata", [{"productId": table["pid"]}])
    if not got or got[0].get("status") != "SUCCESS":
        raise LabourError(f"{table['id']}: metadata refused")
    meta = got[0]["object"]
    coords = coordinates(meta, table)
    data = call("getDataFromCubePidCoordAndLatestNPeriods",
                [{"productId": table["pid"], "coordinate": c, "latestN": table.get("periods", MONTHS)} for _, _, c in coords])
    # The answers do not come back in the order asked, so each one is matched by the coordinate it names
    answers = {}
    for item in data or []:
        obj = item.get("object") if isinstance(item, dict) else None
        if item.get("status") == "SUCCESS" and isinstance(obj, dict) and obj.get("coordinate"):
            answers[same_coordinate(obj["coordinate"])] = item
    series = {}
    for code, key, c in coords:
        item = answers.get(same_coordinate(c))
        if not item:
            continue
        pts = [(month(p["refPer"]), p["value"]) for p in item["object"].get("vectorDataPoint") or []
               if p.get("value") is not None]
        if pts:
            pts.sort()
            series.setdefault(code, {})[key] = {"unit": UNITS[key], "history": [[r, v] for r, v in pts]}
            for extra in ("every", "average"):
                if table.get(extra):
                    series[code][key][extra] = table[extra]
    if not series:
        raise LabourError(f"{table['id']}: no figures came back")
    info = {"id": table["id"], "title": meta.get("cubeTitleEn") or table["title"],
            "released": str(meta.get("releaseTime") or "")[:10],
            "url": f"https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid={table['pid']}01"}
    return series, info


def collect(call=post, robots=robots_allows, now=None) -> dict:
    if not robots(WDS + "getCubeMetadata"):
        raise LabourError("Statistics Canada's robots.txt does not allow the Web Data Service")
    areas, tables = {}, []
    for t in TABLES:
        series, info = read_table(t, call)
        for code, figures in series.items():
            areas.setdefault(code, {}).update(figures)
        tables.append(info)
    if "CA" not in areas:
        raise LabourError("no national figures came back")
    names = {v: k for k, v in AREAS.items()}
    names["QC"] = "Québec"
    now = now or datetime.now(timezone.utc)
    return {"kind": "labour", "retrieved_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": "Statistics Canada", "licence": "Statistics Canada Open Licence",
            "licence_url": "https://www.statcan.gc.ca/en/terms-conditions/open-licence",
            "tables": tables,
            "areas": [{"code": c, "name": names[c]} for c in AREAS.values() if c in areas],
            "figures": areas}


def due(path=OUT, now=None) -> bool:
    old = read_json(path, default=None) or {}
    try:
        then = datetime.strptime(old["retrieved_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (KeyError, TypeError, ValueError):
        return True
    return (now or datetime.now(timezone.utc)) - then >= timedelta(hours=REFRESH_HOURS)


def update(path=OUT, *, if_due=False, call=post, robots=robots_allows) -> str:
    """'skipped', 'updated' or 'failed: why'. Never raises and never damages the saved copy."""
    if if_due and not due(path):
        return "skipped"
    try:
        write_json_atomic(path, collect(call, robots))
        return "updated"
    except Exception as e:  # noqa: BLE001 - a statistics outage must never stop job collection
        return f"failed: {e}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--if-due", action="store_true")
    r = update(if_due=ap.parse_args(argv).if_due)
    print(f"Labour market figures: {r}")
    return 1 if r.startswith("failed") else 0


if __name__ == "__main__":
    sys.exit(main())
