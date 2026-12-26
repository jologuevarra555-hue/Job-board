"""Is a job clearly outside Canada? This board is for jobs in Canada, and employers that hire in many countries are read
through their own site's "Canada" filter. When such a filter fails (Nike's did on 2026-12-22: 120 jobs in Shanghai, Oregon,
Rottendorf...), the jobs must not reach the board, so normalize.py asks this module about every job.

Only a place that says so itself counts as abroad: it ends with another country or a US state, and nothing in it is Canadian.
"London", "2 Locations", "Remote", "Hoboken, NJ +20 more" or an address without a country stay: they cannot be judged."""
import re

from .locations import CITIES, PROVINCES, key, province

US_STATES = """Alabama Alaska Arizona Arkansas California Colorado Connecticut Delaware Florida Georgia Hawaii Idaho Illinois
Indiana Iowa Kansas Kentucky Louisiana Maine Maryland Massachusetts Michigan Minnesota Mississippi Missouri Montana Nebraska
Nevada New_Hampshire New_Jersey New_Mexico New_York North_Carolina North_Dakota Ohio Oklahoma Oregon Pennsylvania Rhode_Island
South_Carolina South_Dakota Tennessee Texas Utah Vermont Virginia Washington West_Virginia Wisconsin Wyoming""".split()
COUNTRIES = """United_States United_States_of_America USA U.S.A. US U.S. Puerto_Rico Mexico United_Kingdom UK Great_Britain England
Scotland Wales Northern_Ireland Ireland France Germany Deutschland Spain Portugal Italy Netherlands The_Netherlands Belgium
Luxembourg Switzerland Austria Poland Czech_Republic Czechia Slovakia Hungary Romania Bulgaria Greece Turkey Türkiye Denmark
Sweden Norway Finland Iceland Estonia Latvia Lithuania Ukraine Serbia Croatia Slovenia Malta Cyprus Russia Israel Egypt Morocco
Tunisia Algeria Nigeria Ghana Kenya South_Africa Saudi_Arabia United_Arab_Emirates UAE Qatar Kuwait Bahrain Oman Jordan Lebanon
South_Sudan Sudan Uganda Tanzania Rwanda Burundi Ethiopia Somalia Malawi Zambia Zimbabwe Mozambique Senegal Mali Niger
Burkina_Faso Benin Cameroon Haiti Iraq Afghanistan Myanmar Cambodia Laos Mongolia Fiji India Pakistan Bangladesh Sri_Lanka Nepal China China_Mainland Mainland_China Hong_Kong Hong_Kong_SAR Taiwan Japan South_Korea
Korea Republic_of_Korea Singapore Malaysia Thailand Vietnam Viet_Nam Indonesia Philippines Australia New_Zealand Brazil Argentina
Chile Colombia Peru Ecuador Uruguay Paraguay Bolivia Venezuela Costa_Rica Panama Guatemala Honduras El_Salvador Nicaragua
Dominican_Republic Jamaica Bahamas Barbados Trinidad_and_Tobago Bermuda Cayman_Islands Kazakhstan Uzbekistan""".split()
# regions abroad that an employer writes without the country: "Cheadle, Greater Manchester", "Omdurman, Khartoum" (Human Appeal)
REGIONS = """Greater_Manchester Greater_London West_Midlands West_Yorkshire South_Yorkshire Merseyside Khartoum Khartoum_State Aden_Governorate Johor""".split()
FOREIGN = {key(n) for n in (*US_STATES, *COUNTRIES, *REGIONS)}
# the country first: "USA - New Jersey - Rahway", "IND - Maharashtra - Mumbai" (Merck), "US-WI-Superior" (Cenovus)
FIRST = {key(n) for n in COUNTRIES} - {key("US")}
CODES3 = set("USA GBR DEU FRA ESP ITA PRT IRL NLD BEL LUX CHE AUT POL CZE SVK HUN ROU BGR GRC TUR DNK SWE NOR FIN EST LVA LTU UKR SRB HRV "
             "SVN RUS ISR EGY MAR TUN DZA NGA KEN ZAF SAU ARE QAT KWT JOR LBN IND PAK BGD LKA CHN HKG TWN JPN KOR SGP MYS THA VNM IDN PHL AUS "
             "NZL BRA ARG CHL COL PER ECU URY VEN CRI PAN GTM DOM MEX PRI".split())
US_FIRST = re.compile(r"US-[A-Z]{2}-\S")
# the state first: "Massachusetts - Boston", "Texas - Austin" (Veeva); Canada has a Boston and an Austin too
STATE_FIRST = re.compile(r"(?:%s)\s[-–—]\s+[A-Z]" % "|".join(s.replace("_", " ") for s in US_STATES))
# well-known cities abroad that share their name with no town in Canada, for a place that says only the city ("Las Vegas", "Dahisar, Mumbai")
CITIES_ABROAD = {key(c) for c in """New_York New_York_City Los_Angeles Las_Vegas Santa_Monica San_Francisco San_Diego San_Jose Palo_Alto Mountain_View Chicago
Philadelphia Pittsburgh Seattle Minneapolis Detroit Salt_Lake_City Kansas_City Charlotte Mexico_City Guadalajara Monterrey São_Paulo Rio_de_Janeiro Buenos_Aires Bogotá
Mumbai Bangalore Bengaluru Pune Hyderabad Chennai Gurgaon Gurugram Noida Tokyo Osaka Seoul Shanghai Beijing Shenzhen Guangzhou Taipei Bangkok Jakarta
Manila Kuala_Lumpur Hanoi Ho_Chi_Minh_City Munich München Hamburg Frankfurt Düsseldorf Stuttgart Amsterdam Rotterdam Vienna Madrid Barcelona Prague
Budapest Krakow Bucharest Istanbul Dubai Abu_Dhabi Riyadh Doha Tel_Aviv Johannesburg Cape_Town Nairobi Auckland""".split()} - {key(c) for c in CITIES}
# two-letter US states, only in capitals and after a comma ("VAUGHAN DC" is a distribution centre); "CA" is left out (sites write it for Canada too)
STATE_CODES = set("AL AK AZ AR CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA "
                  "RI SC SD TN TX UT VT VA WA WV WI WY DC".split())
COUNTRY_CODES = set("US USA GB UK FR DE ES IT CH AT PL CZ HU RO SE NO FI DK IE PT GR TR IN CN HK TW JP KR SG MY TH VN PH AU NZ BR "
                    "AR CL CO MX ZA AE SA IL BE LU EG HR RS UA KE NG QA KW".split())
# ", CA" is Canada for some employers ("Montreal, CA") and California for others: these towns are only in California
CALIFORNIA = {key(c) for c in """San_Diego San_Francisco South_San_Francisco San_Jose Los_Angeles Fremont Cypress Irvine Palo_Alto Mountain_View Sunnyvale Santa_Clara
Santa_Monica Santa_Barbara Santa_Ana Sacramento Oakland Berkeley Long_Beach Anaheim Fresno Bakersfield Riverside Carlsbad Pleasanton Redwood_City San_Mateo
Menlo_Park Cupertino Burbank Glendale Pasadena Torrance El_Segundo Culver_City Costa_Mesa Newport_Beach Huntington_Beach Hayward Milpitas Livermore Temecula
Stockton Modesto Folsom Roseville Rancho_Cordova Thousand_Oaks Oxnard Camarillo Brea Fullerton Tustin Chula_Vista Emeryville Walnut_Creek San_Ramon
Foster_City Petaluma Napa""".split()} - {key(c) for c in CITIES}
REMOTE = re.compile(r"Remote[\s:-]+(.+)|(.+?)[\s-]+Remote", re.I)
ISO_REGION = re.compile(r"([A-Z]{2})-[A-Z0-9]{1,3}")          # "BENGALURU, IN-KA", "Cologne, DE-NW" (Dayforce)
BIG = {key(c) for c in ("Toronto", "Montréal", "Ottawa", "Calgary", "Edmonton", "Winnipeg", "Mississauga", "Québec")}
OPEN_ENDED = re.compile(r"\+\s*\d+\s*more|\b(?:\d+|multiple|various|several)\s+(?:possible\s+)?(?:locations?|lieux|sites?)\b", re.I)
POSTAL = re.compile(r"\b[ABCEGHJ-NPRSTVXY]\d[A-Z] ?\d[A-Z]\d\b")


def _one(place: str) -> "bool | None":
    """True: abroad. False: Canadian. None: the words do not say."""
    if POSTAL.search(place) or re.search(r"\bCanad(?:a|ian)\b|\bCAN\b", place, re.I):
        return False
    parts = [p.strip(" .") for p in re.split(r"[,()/|]|\s[-–—·]\s", place) if p.strip(" .")]
    # what comes last names the region; a ZIP code after it does not ("Mercedes, TX, US, 78570")
    while len(parts) > 1 and re.fullmatch(r"[\d -]+", parts[-1]):
        parts.pop()
    if not parts:
        return None
    if any(province(p) or key(p) in BIG or re.search(r"\s(?:%s)$" % "|".join(PROVINCES), p) for p in parts):
        return False
    last = parts[-1]
    if len(parts) == 1 and last in (STATE_CODES | COUNTRY_CODES):                     # the whole place is "DE" (Mitsubishi Heavy Industries)
        return True
    if (m := REMOTE.fullmatch(last)) and (m[1] or m[2]).strip(" -–") in {*COUNTRIES, "United States"}:       # "Remote US", "US Remote"
        return True
    if key(last) in FOREIGN or key(last) in CITIES_ABROAD or US_FIRST.match(place.strip()) or STATE_FIRST.match(place.strip()):
        return True
    if len(parts) > 1 and (key(parts[0]) in FIRST or parts[0] in CODES3 or last in CODES3):
        return True
    if len(parts) > 1 and (last in STATE_CODES or last in COUNTRY_CODES or last == "CA" and key(parts[-2]) in CALIFORNIA):
        return True
    if len(parts) > 1 and (region := ISO_REGION.fullmatch(last)) and region[1] in COUNTRY_CODES:
        return True
    return False if key(last) in CITIES else None


def abroad(location) -> bool:
    """Whether every place this job names is outside Canada, by its own words."""
    if not isinstance(location, str) or not location.strip() or OPEN_ENDED.search(location):
        return False
    verdicts = [_one(p) for p in re.split(r"[;\n]|\s\|\s|\bor\b", location) if p.strip()]
    return bool(verdicts) and all(v is True for v in verdicts)


# also towns in Canada, but alone on a worldwide employer's list they are the cities abroad (Asana: "Paris", "Warsaw", "Sydney")
SHARED = {key(c) for c in """London Paris Warsaw Sydney Cambridge Manchester Birmingham Melbourne Perth Brisbane Adelaide Wellington Brussels
Zurich Milan Lisbon Athens Cairo Delhi Moscow Stockholm Copenhagen Glasgow Belfast Cardiff Bristol Leeds Liverpool Oxford Reading Newcastle
Cork Limerick Leipzig Dresden Bordeaux Nantes Strasbourg Boston Dallas Houston Austin Denver Atlanta Miami Nashville Cleveland Raleigh Durham
Washington Baltimore Lexington Louisville Lincoln Albany Hartford Odessa Florence Verona Turin Palermo Uxbridge""".split()}


def names_canada(location) -> bool:
    """Whether at least one place is Canadian by its own words: "Toronto", "Remote or Mississauga", "Canada; United States",
    "London, Ontario"; not "London" alone."""
    places = [p.strip() for p in re.split(r"[;\n•]|\s\|\s|\bor\b", location or "") if p.strip()]
    return any(_one(p) is False and key(p) not in SHARED for p in places)


def places_here(location):
    """The place without its towns abroad, for a job open here and abroad: "Bellevue, WA, United States; Toronto, ON, Canada" ->
    "Toronto, ON, Canada" (Okta, Manulife, Enbridge). Only when one place is Canadian and another clearly is not. A place
    with brackets stays as written: "Remote (United States | Canada)", "Sudbury (MT)" (Desjardins; not Montana)."""
    if not isinstance(location, str) or "(" in location or OPEN_ENDED.search(location):
        return location
    places = [p.strip() for p in re.split(r"[;\n]|\s\|\s|\bor\b", location) if p.strip()]
    verdicts = [_one(p) for p in places]
    if True not in verdicts or False not in verdicts:
        return location
    return "; ".join(p for p, v in zip(places, verdicts) if v is not True)
