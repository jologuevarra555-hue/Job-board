"""Canadian work sites for the board. Never treat arbitrary address fragments as towns."""
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote

PROVINCES = dict(AB="Alberta", BC="British Columbia", MB="Manitoba", NB="New Brunswick",
                 NL="Newfoundland and Labrador", NS="Nova Scotia", NT="Northwest Territories",
                 NU="Nunavut", ON="Ontario", PE="Prince Edward Island", QC="Québec",
                 SK="Saskatchewan", YT="Yukon")

# A municipal employer is useful when a page gives only a building or street address.
LOCAL = {
    "edmonton": "Edmonton AB", "bissell": "Edmonton AB", "assembly": "Edmonton AB",
    "calgary": "Calgary AB", "grandeprairie": "Grande Prairie AB", "strathcona": "Sherwood Park AB",
    "beaumont": "Beaumont AB", "fortsask": "Fort Saskatchewan AB", "airdrie": "Airdrie AB",
    "sturgeoncounty": "Sturgeon County AB", "bowvalleycollege": "Calgary AB",
    "vpd-civilian": "Vancouver BC", "cfseu": "Surrey BC", "abbotsford": "Abbotsford BC",
    "portcoquitlam": "Port Coquitlam BC", "vernon": "Vernon BC", "citypa": "Prince Albert SK",
    "camh": "Toronto ON", "carleton": "Ottawa ON", "queensu": "Kingston ON",
    "ottawa": "Ottawa ON", "toronto": "Toronto ON", "oshawa": "Oshawa ON", "london": "London ON",
    "richmondhill": "Richmond Hill ON", "milton": "Milton ON", "ajax": "Ajax ON", "whitby": "Whitby ON",
    "vaughan": "Vaughan ON", "niagarafalls": "Niagara Falls ON", "mississauga": "Mississauga ON",
    "saintjohn": "Saint John NB", "stjohns": "St. John's NL",
    "winnipeg": "Winnipeg MB", "surrey": "Surrey BC", "cbe": "Calgary AB", "epsb": "Edmonton AB",
    "western": "London ON", "mcmaster": "Hamilton ON", "mcmasterfaculty": "Hamilton ON",
    "regina": "Regina SK", "laurier": "Waterloo ON", "cambridge": "Cambridge ON", "peterborough": "Peterborough ON",
    "hamilton": "Hamilton ON", "markham": "Markham ON", "moncton": "Moncton NB",
    "usask": "Saskatoon SK", "saskatoon": "Saskatoon SK",
    "halifax": "Halifax NS",
    "vancouver": "Vancouver BC", "burnaby": "Burnaby BC", "delta": "Delta BC", "newwestminster": "New Westminster BC",
    "sfu": "Burnaby BC", "oakville": "Oakville ON", "stcatharines": "St. Catharines ON", "burlington": "Burlington ON",
    "leduc": "Leduc AB", "ecsd": "Edmonton AB", "sait": "Calgary AB", "richmond": "Richmond BC",
    "lethbridge": "Lethbridge AB", "aeso": "Calgary AB", "torontomu": "Toronto ON", "rdpolytech": "Red Deer AB",
    "nanaimo": "Nanaimo BC", "northbay": "North Bay ON", "saanich": "Saanich BC", "brantford": "Brantford ON", "barrie": "Barrie ON",
    "okotoks": "Okotoks AB", "stalbert": "St. Albert AB",
    "nwpolytech": "Grande Prairie AB", "langara": "Vancouver BC", "oldscollege": "Olds AB", "algonquin": "Ottawa ON",
    "georgebrown": "Toronto ON", "apsc": "Edmonton AB",
    "cochrane": "Cochrane AB", "canmore": "Canmore AB", "morinville": "Morinville AB", "brandon": "Brandon MB",
}
# school boards and cities whose job location is a school, building or community centre in their own city
BUILDINGS_ONLY = {"epsb", "cbe", "ecsd", "burnaby", "oakville", "delta", "newwestminster", "stcatharines",
                  "richmond", "lethbridge"}
REGIONAL = {**dict.fromkeys(("alberta", "ahs", "wcb", "nait", "rmwb", "norquest"), "AB"),
            **dict.fromkeys(("halton", "hydroone", "utoronto", "uoguelph"), "ON"),
            "mcgill": "QC", "ubc": "BC", "metrovancouver": "BC",
            **dict.fromkeys(("keyera", "aer", "afsc", "albertainnovates", "altalink", "lakeland"), "AB"),
            **dict.fromkeys(("bcferries", "bclc", "bctransit", "translink"), "BC"),
            **dict.fromkeys(("lcbo", "olg", "wsib", "metrolinx", "seneca", "sheridan", "thp"), "ON"),
            "sasktel": "SK", "interiorhealth": "BC", "icbc": "BC", "nshealth": "NS", "novascotia": "NS"}
# chat 3's non-profits: those that work in one city, and those that work in one province
LOCAL.update({
    **dict.fromkeys(("boylestreet", "edmontonhumane", "bgcbigs", "homewardtrust", "cmhaedmonton", "twose", "yess",
                     "winnifredstewart", "abcheadstart", "bentarrow", "e4c"), "Edmonton AB"),
    **dict.fromkeys(("calgarydropin", "calgaryhomeless", "carya", "thealex", "calgaryzoo", "scopesociety", "heritagepark",
                     "innfromthecold", "telusspark", "unisonalberta", "glenbow"), "Calgary AB"),
    **dict.fromkeys(("torontohumane", "stridestoronto", "woodgreen", "ysm", "jvstoronto", "surreyplace", "thestop",
                     "operacanada", "circleofcare", "lumenus", "cltoronto", "familyservicetoronto",
                     "nativechild", "cifar", "the519", "harbourfront", "canadianwomen"), "Toronto ON"),
    "robinhood": "Sherwood Park AB", "banffcentre": "Banff AB", "covenanthousebc": "Vancouver BC",
    "oldbrewery": "Montréal QC", "ottawahumane": "Ottawa ON", "ysbottawa": "Ottawa ON",
    "manitobapossible": "Winnipeg MB", "assiniboinepark": "Winnipeg MB", "unitedwaywinnipeg": "Winnipeg MB",
    "mainstreetproject": "Winnipeg MB", "missionhamilton": "Hamilton ON", "wesleyurban": "Hamilton ON", "ywcahamilton": "Hamilton ON",
    "ywcasaskatoon": "Saskatoon SK", "creativeoptions": "Regina SK", "magma": "Moncton NB", "stellascircle": "St. John's NL",
    "feednovascotia": "Dartmouth NS", "phoenixyouth": "Halifax NS", "ymcaswnb": "Saint John NB", "winnipeghumane": "Winnipeg MB",
    "stamant": "Winnipeg MB", "beaconcs": "Victoria BC", "askwellness": "Kamloops BC", "archway": "Abbotsford BC",
    "ottawamission": "Ottawa ON", "reena": "Thornhill ON", "perimeter": "Waterloo ON",
    "guelphchc": "Guelph ON", "foodbankwaterloo": "Kitchener ON", "receptionhouse": "Kitchener ON", "mila": "Montréal QC",
    "mbam": "Montréal QC", "cmhawindsor": "Windsor ON", "foodbanksmississauga": "Mississauga ON", "ymcaoakville": "Oakville ON",
    "swchc": "Ottawa ON", "pqchc": "Ottawa ON", "seochc": "Ottawa ON", "wabano": "Ottawa ON", "islamicfamily": "Edmonton AB",
    "kidscancercare": "Calgary AB", "calgaryhealthfoundation": "Calgary AB", "baci": "Burnaby BC", "inclusionlangley": "Langley BC",
    "westnh": "Toronto ON", "hotdocs": "Toronto ON", "nbs": "Toronto ON", "tvcc": "London ON",
    "jmccentre": "Windsor ON", "cmhaottawa": "Ottawa ON", "nameres": "Toronto ON", "workingwomen": "Toronto ON",
    "northyorkharvest": "Toronto ON", "evas": "Toronto ON", "discoveryhouse": "Calgary AB", "klinic": "Winnipeg MB",
    "habitatedmonton": "Edmonton AB",
    "niginan": "Edmonton AB", "civida": "Edmonton AB", "royalalexfoundation": "Edmonton AB", "hospicecalgary": "Calgary AB",
    "providencechildren": "Calgary AB", "miskanawah": "Calgary AB", "childrenscottage": "Calgary AB",
    "calgarydreamcentre": "Calgary AB", "drpeter": "Vancouver BC", "vghfoundation": "Vancouver BC",
    "artsclub": "Vancouver BC", "collingwoodnh": "Vancouver BC", "froghollow": "Vancouver BC", "lnhs": "Vancouver BC",
    "nanaimoacl": "Nanaimo BC", "burnabynh": "Burnaby BC", "rayinc": "Winnipeg MB", "ircom": "Winnipeg MB",
    "winnipegsymphony": "Winnipeg MB", "jcfswinnipeg": "Winnipeg MB", "kanikanichihk": "Winnipeg MB",
    "protectchildren": "Winnipeg MB", "ndinawe": "Winnipeg MB", "pqwchc": "Toronto ON", "taibu": "Toronto ON",
    "srchc": "Toronto ON", "skillsforchange": "Toronto ON", "mnjcc": "Toronto ON", "cota": "Toronto ON",
    "wecas": "Windsor ON", "hamiltoncfs": "Hamilton ON", "centretownchc": "Ottawa ON", "saskopendoor": "Saskatoon SK",
    "reginaopendoor": "Regina SK",
})
REGIONAL.update({
    **dict.fromkeys(("casamentalhealth", "cssalberta", "woodshomes", "bethany", "parklandclass", "hopemission",
                     "shepherdscare"), "AB"),
    **dict.fromkeys(("raincity", "optionsbc", "ymcabc", "bcspca", "successbc", "cmhabc", "issbc", "vancouverfoodbank",
                     "connective", "baptisthousing", "phoenixsociety", "phs", "ywcabc"), "BC"),
    **dict.fromkeys(("costi", "cmhaontario", "ymcathreerivers", "ymcaswo", "ontariospca", "rbg", "peelcas",
                     "indwell", "cmhayork"), "ON"),
    "ymcaquebec": "QC", "renaissance": "QC", "ancnl": "NL", "novascotiaspca": "NS",
    **dict.fromkeys(("chats", "nucleus", "cmhahalton", "cmhapeel", "cmhahkpr", "soahac", "360kids", "acces", "ncpeel",
                     "erinoakkids", "langs", "uja", "vha", "yeehong", "ymcahbb", "jfcs", "yorkcas", "familyconnexions", "dilico",
                     "caminowellbeing", "ymcaneo", "durhamcas", "rock", "woodview", "habitatgta", "lansdowne", "pathstone"), "ON"),
    **dict.fromkeys(("bccfa", "pacificahousing", "bgcokanagan", "canucksautism", "efrybc"), "BC"), "veloquebec": "QC", "tableedeschefs": "QC",
    **dict.fromkeys(("grandview", "acsa", "autismontario"), "ON"), **dict.fromkeys(("ncsa", "upcs"), "AB"), "ywcaregina": "SK",
    "isans": "NS", "mcaf": "NB",
    **dict.fromkeys(("anhbc", "uniti", "bwss", "eastersealsbc", "hollyburn", "mpasociety", "icavictoria"), "BC"),
    **dict.fromkeys(("workingcentre", "bgcdurham", "huronperthcas", "brucegreycfs", "algomacas", "johnhowardon", "highlandshores",
                     "carefirst", "bluedoor", "everymind", "goodshepherdhamilton"), "ON"),
    **dict.fromkeys(("lfsfamily", "abconservation", "gef"), "AB"),
    **dict.fromkeys(("dogguides", "shawfestival", "lynwoodcharlton"), "ON"), "danslarue": "QC", "lechainon": "QC",
})
# chat 4's private employers that work in one province and write a branch's name ("Burquitlam Branch")
REGIONAL["coastcapital"] = "BC"
# chat 5's governments, agencies, police and towns: those that work in one town, and those that work in one province
LOCAL.update({
    "haltonhills": "Halton Hills ON", "stthomas": "St. Thomas ON", "tecumseh": "Tecumseh ON", "lakeshore": "Lakeshore ON",
    "orangeville": "Orangeville ON", "bluemountains": "Thornbury ON", "eastgwillimbury": "East Gwillimbury ON",
    "clarington": "Bowmanville ON", "aurora": "Aurora ON", "midland": "Midland ON", "sarnia": "Sarnia ON",
    "leamington": "Leamington ON", "woodstock": "Woodstock ON", "tillsonburg": "Tillsonburg ON", "kingsville": "Kingsville ON",
    "belleville": "Belleville ON", "dryden": "Dryden ON", "newtecumseth": "Alliston ON", "bradfordwg": "Bradford ON",
    "kenora": "Kenora ON", "portcolborne": "Port Colborne ON", "orillia": "Orillia ON", "stratford": "Stratford ON",
    "saugeenshores": "Port Elgin ON", "clarencerockland": "Rockland ON", "ingersoll": "Ingersoll ON",
    "kawarthalakes": "Lindsay ON", "mirabel": "Mirabel QC", "pointeclaire": "Pointe-Claire QC", "vaudreuildorion": "Vaudreuil-Dorion QC",
    "sechelt": "Sechelt BC", "whistler": "Whistler BC", "dawsoncreek": "Dawson Creek BC", "banff": "Banff AB",
    "wetaskiwin": "Wetaskiwin AB", "highriver": "High River AB", "brooks": "Brooks AB", "thompson": "Thompson MB",
    "dieppe": "Dieppe NB", "mountpearl": "Mount Pearl NL", "colchester": "Truro NS", "pier21": "Halifax NS",
    **dict.fromkeys(("torontozoo", "tch", "tpl", "pho", "infrastructureontario", "fsra", "osc"), "Toronto ON"),
    "niagaraparks": "Niagara Falls ON", "kingstonpolice": "Kingston ON", "sudburypolice": "Sudbury ON", "deltapolice": "Delta BC",
    "vicpd": "Victoria BC", "legbc": "Victoria BC", "bcpension": "Victoria BC", "reginapolice": "Regina SK", "wcbsask": "Regina SK",
    "lethbridgepolice": "Lethbridge AB", "carewest": "Calgary AB", "wcbmb": "Winnipeg MB", "cmhr": "Winnipeg MB",
    "historymuseum": "Gatineau QC", "nationalgallery": "Ottawa ON", "hydroottawa": "Ottawa ON",
    "stl": "Laval QC", "rtc": "Québec QC", "rtl": "Longueuil QC", "workplacenl": "St. John's NL",
    "huntsville": "Huntsville ON", "rimouski": "Rimouski QC", "conceptionbaysouth": "Conception Bay South NL",
    "swiftcurrent": "Swift Current SK", "collingwood": "Collingwood ON", "notl": "Niagara-on-the-Lake ON",
    "trail": "Trail BC", "terrace": "Terrace BC", "oakbay": "Oak Bay BC", "soreltracy": "Sorel-Tracy QC",
    "fernie": "Fernie BC", "barrhead": "Barrhead AB", "ddo": "Dollard-des-Ormeaux QC", "westmount": "Westmount QC",
    "alma": "Alma QC", "strathmore": "Strathmore AB", "estevan": "Estevan SK",
    "portagelaprairie": "Portage la Prairie MB", "grandfallswindsor": "Grand Falls-Windsor NL",
    "hayriver": "Hay River NT", "weyburn": "Weyburn SK", "pembroke": "Pembroke ON",
    "carletonplace": "Carleton Place ON", "pelham": "Pelham ON", "cobourg": "Cobourg ON", "sidney": "Sidney BC",
    "stratfordpe": "Stratford PE", "vermilion": "Vermilion AB", "gander": "Gander NL", "redcliff": "Redcliff AB",
    "rouynnoranda": "Rouyn-Noranda QC", "wainwright": "Wainwright AB", "elliotlake": "Elliot Lake ON",
    "meadowlake": "Meadow Lake SK", "vegreville": "Vegreville AB", "inuvik": "Inuvik NT", "ladysmith": "Ladysmith BC",
    "kentville": "Kentville NS", "oromocto": "Oromocto NB", "torbay": "Torbay NL", "baiecomeau": "Baie-Comeau QC",
    "saintejulie": "Sainte-Julie QC", "flinflon": "Flin Flon MB", "salmonarm": "Salmon Arm BC",
    "revelstoke": "Revelstoke BC", "nelson": "Nelson BC", "hinton": "Hinton AB", "slavelake": "Slave Lake AB",
    "highlevel": "High Level AB", "warman": "Warman SK", "whiterock": "White Rock BC",
    "williamslake": "Williams Lake BC", "dawsoncity": "Dawson YT", "blackfalds": "Blackfalds AB",
    "grimsby": "Grimsby ON", "squamish": "Squamish BC", "westlock": "Westlock AB", "northbattleford": "North Battleford SK",
    "saintgeorges": "Saint-Georges QC", "kincardine": "Kincardine ON", "merritt": "Merritt BC",
})
REGIONAL.update({
    **dict.fromkeys(("agco", "trca", "mpac", "legalaidon", "ontariohealth", "ontarionorthland", "countyofbrant", "perthcounty",
                     "peterboroughcounty", "greycounty", "elgincounty", "norfolkcounty", "peelpolice", "niagarapolice", "yrp", "esa"), "ON"),
    **dict.fromkeys(("legalaidbc", "bcer", "bcassessment", "bcsc", "bcfsa"), "BC"),
    **dict.fromkeys(("sha", "saskgov", "saskenergy", "slga", "ehealthsask"), "SK"),
    "legalaidab": "AB", "wrha": "MB", "exo": "QC", "investquebec": "QC", "countyofkings": "NS", "wcbns": "NS",
    "nlgov": "NL",
    **dict.fromkeys(("huroncounty", "northumberland", "oxfordcounty", "princeedwardcounty", "temiskamingshores", "centrewellington",
                     "lanarkcounty", "scugog", "haldimand", "essatownship", "wilmot", "frontenaccounty", "muskoka"), "ON"),
    **dict.fromkeys(("easthants", "regionofqueens"), "NS"),
    **dict.fromkeys(("foothills", "reddeercounty", "wetaskiwincounty", "mdbonnyville", "kneehill", "mdbighorn",
                     "camrosecounty", "grandeprairiecounty"), "AB"),
    **dict.fromkeys(("rdck", "prrd", "rdek", "fvrd", "cariboord", "comoxvalleyrd"), "BC"),
})
# employers that write the town and then the building: "Calgary Suncor Building", "Edmonton Regional Office"
TOWN_FIRST = {"keyera", "aer"}
CAMPUS = {("seneca", "Newnham Campus"): "Toronto, ON", ("seneca", "Seneca@York Campus"): "Toronto, ON",
          ("seneca", "Downsview Campus"): "Toronto, ON", ("seneca", "King Campus"): "King City, ON",
          ("seneca", "Markham Campus"): "Markham, ON", ("seneca", "Peterborough Campus"): "Peterborough, ON",
          ("greenpeace", "Anywhere in Canada, hybrid – remote. We have offices in Toronto, Montreal and Vancouver."):
          "Toronto, ON; Montréal, QC; Vancouver, BC",
          ("yeehong", "Scarborough Finch"): "Scarborough, ON", ("yeehong", "Scarborough McNicoll"): "Scarborough, ON"}
MORE = re.compile(r"\s*\+\s*(\d+) more\b\W*$", re.I)       # "Ottawa +5 more…": SuccessFactors shows only the first town


def key(s):
    s = unicodedata.normalize("NFKD", s.casefold()).encode("ascii", "ignore").decode()
    return re.sub("[^a-z0-9]", "", s)


CITIES = defaultdict(dict)
for row in Path(__file__).with_name("canada.tsv").read_text(encoding="utf-8").splitlines():
    if not row.startswith("#"):
        code, name = row.split("\t")
        CITIES[key(name)][code] = name
for value in [*LOCAL.values(), "Lac La Biche AB", "Sherwood Park AB", "Fort McMurray AB",
              "La Crête AB", "Québec QC", "Lloydminster SK", "Lloydminster AB", "Val-d'Or QC",
              "Wabasca AB", "Evansburg AB", "Red Earth Creek AB", "Worsley AB", "Fort Vermilion AB",
              "Tsuut'ina AB", "Acheson AB", "Spruce View AB", "100 Mile House BC", "Skookumchuck BC", "Lundar MB",
              "Starbuck MB", "Rankin Inlet NU", "Sauble Beach ON", "Longlac ON", "Northbrook ON",
              "McLeese Lake BC", "Tsawwassen BC", "Salt Spring Island BC", "Balzac AB", "Rocky View County AB", "Fort McKay AB",
              "Blue Ridge AB", "Grovedale AB", "Balmertown ON", "Darlington ON", "Hermitage NL", "New Annan PE", "Slemon Park PE",
              "Deschambault QC"]:
    name, code = value.rsplit(" ", 1)
    CITIES[key(name)][code] = name

PREFERRED = {key(n): c for c, names in {
    "AB": ["Edmonton", "Calgary", "Sherwood Park", "Red Deer", "Leduc", "Grande Prairie"],
    "BC": ["Vancouver", "Victoria", "Surrey"], "QC": ["Montréal", "Québec", "Laval"],
    "ON": ["Toronto", "Ottawa", "London", "Kingston", "Hamilton", "Waterloo", "Brampton"],
    "MB": ["Winnipeg"], "NS": ["Halifax"], "NB": ["Saint John"],
}.items() for n in names}
# large towns that share their name with a hamlet elsewhere: "Burnaby (North Road)" at White Spot, "Sherbrooke" at Linen Chest
PREFERRED.update({key(n): c for c, names in {
    "BC": ["Burnaby", "Richmond", "Abbotsford", "Delta"], "AB": ["Lethbridge"], "MB": ["Brandon"], "PE": ["Charlottetown"],
    "ON": ["Kitchener", "Vaughan", "Thornhill", "Newmarket", "Burlington", "Milton", "Scarborough", "Oakville", "Cambridge", "Windsor"],
    "QC": ["Sherbrooke", "Kirkland"],
}.items() for n in names})
ALIASES = {"grandprairie": "grandeprairie", "quebeccity": "quebec", "montrealisland": "montreal", "rockyview": "rockyviewcounty",
           "vaudreuil": "vaudreuildorion", "valleyfield": "salaberrydevalleyfield"}
# how employers shorten a town's name; only tried when the province is given and the name as written is unknown there
SHORT = {"st": "Saint", "ste": "Sainte", "n": "North", "s": "South", "e": "East", "w": "West"}
FORMER = {("QC", key(old)): new for old, new in (             # towns that joined a larger one or changed name, still used in addresses
    ("Chicoutimi", "Saguenay"), ("Chicoutimi-Nord", "Saguenay"), ("Jonquière", "Saguenay"), ("Giffard", "Québec"),
    ("Sainte-Foy", "Québec"), ("Cap-de-la-Madeleine", "Trois-Rivières"), ("Saint-Jean-Richelieu", "Saint-Jean-sur-Richelieu"),
    ("Asbestos", "Val-des-Sources"), ("Ancienne-Lorette", "L'Ancienne-Lorette"), ("Sainte-Sauveur", "Saint-Sauveur"),
    ("Saint-Augustin", ""))}                                  # "St-Augustin" can be two towns: only the province is shown
FORMER.update({("NB", "grandmananisland"): "Grand Manan", ("SK", "pinehouselake"): "Pinehouse",
               ("QC", "mountroyal"): "Mont-Royal", ("QC", "villemontroyal"): "Mont-Royal", ("NL", "goosebay"): "Happy Valley-Goose Bay"})
CODES = {key(v): c for c, v in PROVINCES.items()}
CODES.update(nouveaubrunswick="NB", terreneuve="NL", newfoundland="NL", colombiebritannique="BC", nouvelleecosse="NS", ileduprinceedouard="PE",
             terreneuveetlabrador="NL", territoiresdunordouest="NT")          # UniFirst: "Duncan, Colombie-Britannique"
# regions that lie wholly in one province: the province is known, the town is not. They say nothing about the places next to
# them ("Edmonton; Greater Toronto Area"), except for a town whose province is not known otherwise.
AREAS = {key(n): c for n, c in (("Greater Toronto Area", "ON"), ("GTA", "ON"), ("Metro Vancouver", "BC"),
                                ("Greater Vancouver", "BC"), ("Lower Mainland", "BC"), ("Okanagan", "BC"))}
MULTI = re.compile(r"\b(?:(\d+)\s*\+?|multiple|various|several|different|divers|plusieurs)\s+(?:(?:possible|work) )?(?:locations?|sites?|lieux|endroits?)\b", re.I)
LABEL = re.compile(r"^(?:(?:primary|other|job|work|office|additional|possible|alternate|available|eligible|preferred) )?"
                   r"(?:locations?(?:\(s\))?|city|cities|town|municipality|work ?sites?|workplaces?|place of work|lieux? de travail|ville|province|work address)\s*[:\-–]?\s*$", re.I)
OPEN_AREA = re.compile(r"(?:^|[;,/|]\s*|\b(?:and|or)\s+)(?:(?:other|additional) (?:work )?(?:locations?|sites?|cities|towns)"
                       r"(?: (?:across|throughout|within|in)\b|\s*$)|surrounding (?:areas?|communities)|"
                       r"(?:various|multiple) (?:locations|sites) (?:across|throughout|within|in)|"
                       r"(?:remote )?(?:anywhere in|throughout|across|province[- ]?wide|nationwide)|"
                       r"(?:northern|southern|central|eastern|western|rural) (?:" + "|".join(PROVINCES.values()) + r")|"
                       r"autres (?:lieux|villes|régions))\b", re.I)
LIST_ITEM = re.compile(r"^(?:[-•*–▪]\s*|\d{1,3}[.)]\s+)")
NON_SITE = re.compile(r"\b(?:headquarters|head office|mailing address|contact|travel|clients?|customers?|offices are)\b", re.I)
SITE_LIST = re.compile(r"\b(?:work |station |job )?(?:locations|work sites) (?:may |can )?include\s*:?\s+(.+)", re.I)
SENTENCE_END = re.compile(r"(?<!\bSt)(?<!\bSte)\.\s+", re.I)
BASED = re.compile(r"\b(?:(?:(?:position|role|job|candidate|you) (?:is |will be |can be |may be )?|^)(?:based|located) in|work out of|work from|position (?:is|will be) in|can be based at|locations? include|lieu de travail à|role (?:is|will be) (?:on-?site|hybrid|in-office) in|poste travaillera à)\s+([^.!?\n]{2,250})", re.I)


# "60 Guildwood Parkway Scarborough", "514 Deline St. Peterborough": the town after the street
STREET_TOWN = re.compile(r"^.*\d.*\b(?:street|st|road|rd|avenue|ave|drive|dr|boulevard|blvd|parkway|pkwy|crescent|cres|lane|way|highway|hwy|line|trail)\b\.?"
                         r"(?:\s+(?:[NSEW]\b\.?|north\b|south\b|east\b|west\b))?\s+(?=[^\W\d])", re.I)


def location_lines(lines, start, inline):
    """Accept consecutive place rows, including 'Calgary - Alberta - Canada' and 'Burnaby, BC'."""
    for n in range(start, len(lines)):
        row = LIST_ITEM.sub("", lines[n]).strip()
        if not row or ":" in row or NON_SITE.search(row) or LABEL.fullmatch(row):
            break
        if inline or n != start:
            # A paragraph about nearby towns or benefits ends the list.
            if len(row) > 300 or SENTENCE_END.search(row) or len(row.split()) > 14:
                break
            if not OPEN_AREA.search(row) and key(row) not in AREAS and not any(t for _, t in sites(row, None)):
                break
        yield row


def evidence(text):
    """Only read location fields and work-site statements, not office contacts or employer history."""
    lines = [s.strip(" \t#*") for s in text.splitlines() if s.strip()]
    for i, line in enumerate(lines):
        label, sep, val = line.lstrip("•- ").partition(":")
        if LABEL.fullmatch(label) and (sep or len(line) < 35):
            if val.strip():
                if label.lower() == "province" and province(val.strip()):
                    yield province(val.strip())
                else:
                    place = SENTENCE_END.split(val.strip(), maxsplit=1)[0]
                    if not NON_SITE.search(place):
                        yield place
            if label.lower() != "province":
                yield from location_lines(lines, i + 1, bool(val.strip()))
        elif "include" in line.lower() and (listed := SITE_LIST.search(line)):
            place = SENTENCE_END.split(listed[1], maxsplit=1)[0]
            if not NON_SITE.search(line[:listed.start()] + place):
                yield place
        elif not NON_SITE.search(line):
            yield from BASED.findall(line)


def province(s):
    return s if s in PROVINCES else CODES.get(key(s))


def sites(text, hint):
    """Pair each city with its own province, including 'Ottawa (Ontario), Gatineau (Québec)'."""
    text = re.sub(r"^(?:\d+\+?|various|multiple|several)\s+(?:work )?(?:locations|sites)(?: available)?\s*[:–-]\s*", "", text, flags=re.I)
    text = re.sub(r"^(?:various|multiple|several|any|all)(?: locations?)? (?:in|across|throughout) ", "", text, flags=re.I)
    text = re.sub(r"\b[A-Z]\d[A-Z] *\d[A-Z]\d\b", "", text)
    text = re.sub(r"Newfoundland and Labrador", "NL", text, flags=re.I)
    text = re.sub(r"\bCA-(?=[A-Z])|\bCanada-(?=[A-Z])|(?<=[a-zé])\s+Canada\b", "", text)      # "Vaughan, CA-ON", "Canada-Toronto", "Toronto Canada"
    parts = [v.strip(" .:") for v in re.split(r"[,();/|&\n]| +[-–—] +|(?<!d['’])\b(?:or|and|ou|et|including)\b", text, flags=re.I) if v.strip(" .:")]
    codes = [province(p) for p in parts]
    common = set(filter(None, codes))
    default = next(iter(common)) if len(common) == 1 else hint
    area = next((AREAS[key(p)] for p in parts if key(p) in AREAS), None)
    for i, part in enumerate(parts):
        if key(part) in AREAS:
            yield AREAS[key(part)], ""
            continue
        following = codes[i+1] if i+1 < len(parts) else None
        if codes[i] and not (key(part) == "quebec" and (following or i == 0)):
            yield codes[i], ""
            continue
        # "ON" must stand alone, not be the preposition in a sentence.
        suffix = re.search(r" (AB|BC|MB|NB|NL|NS|NT|NU|ON|PE|QC|SK|YT)$", part)
        if suffix:
            part, following = part[:suffix.start()], suffix[1]
        # "Ottawa area" (Muscular Dystrophy Canada): the town, when nothing but a province stands beside it
        if all(codes[:i] + codes[i+1:]) and (near := re.fullmatch(r"(?:the )?(\S.*?) area", part, re.I)) and key(part) not in CITIES and key(near[1]) in CITIES:
            part = near[1]
        if following and key(town := STREET_TOWN.sub("", part)) in CITIES and following in CITIES[key(town)]:
            part = town
        # "Calgary Office", "Montreal HQ", "Langley Township": the town, not "Field Office", "Quebec Office" or Nike's "LONDON OFFICE"
        if (near := re.fullmatch(r"(\S.*?) (?:office|HQ|headquarters|hub|township)", part, re.I)) and key(part) not in CITIES \
                and key(near[1]) in CITIES and key(near[1]) not in {"field", "home", "head", "main", "central", "business", "front", "corporate", "quebec", "london", "paris"}:
            part = near[1]
        if re.search(r"\b(?:street|avenue|road|drive|boulevard|floor|tower|building|campus|centre|center|highway|rue|office)\b", part, re.I):
            if not re.search(r"\d", part):
                continue
            # Some Québec street addresses end with the city without a comma.
            part = re.sub(r"^.*\b(?:rue|chemin|avenue|boulevard)\s+\S+\s+", "", part, flags=re.I)
        part = re.sub(r"^(?:city of|town of|municipality of|various locations in|locations? in|other locations? - |a vacancy in)\s*", "", part, flags=re.I)
        part = re.split(r"\s+(?:may|will|depending|with|downtown|or other|on a)\b", part, flags=re.I)[0]
        k = key(part)
        if k in {"", "ca", "canada", "remote", "hybrid", "various", "multiple", "main", "central", "downtown", "north", "south", "east", "west", "ontario", "unknown", "hall", "fairmont", "station", "office", "conservation", "science"}:
            continue
        k = ALIASES.get(k, k)
        options = CITIES.get(k, {})
        if following and following not in options:
            m = re.match(r"(St|Ste|[NSEW])\b[-. ]*(?=\w)", part, re.I)
            full = SHORT[m[1].lower()] + part[m.end():] if m else part
            full = key(re.sub(r"\b(Ste?)\b[-. ]*(?=\w)", lambda s: SHORT[s[1].lower()], full, flags=re.I))    # "Baie St-Paul"
            known = FORMER.get((following, full), CITIES.get(full, {}).get(following))
            options = {following: known} if known else options
        code = following or default
        if code not in options and not following and not common:
            code = PREFERRED.get(k) or (next(iter(options)) if len(options) == 1 else area)
        if code in options:
            yield code, options[code]
        elif following:
            yield following, ""


def town_first(location, code):
    """'Edmonton Regional Office; Calgary' -> 'Edmonton, AB; Calgary, AB': the town each part starts with."""
    towns = []
    for words in (part.split() for part in location.split(";")):
        for n in range(min(5, len(words)), 0, -1):
            if town := CITIES.get(key(" ".join(words[:n])), {}).get(code):
                towns.append(f"{town}, {code}")
                break
    return "; ".join(towns)


PROVINCE_FIRST = re.compile(r"(?:[A-Z]{3} )?(%s)[ -](?=[A-Z])([^,()]+)" % "|".join(PROVINCES))


def province_first(location):
    """'NS Truro; NS Telehealth Dartmouth' (Medavie) -> 'Truro, NS; Dartmouth, NS': the town each part ends with.
    'ON-Markham' (Bayshore) -> 'Markham, ON'."""
    location = re.sub(r"\bCAN - (\D+?) (%s)\b[^;]*" % "|".join(PROVINCES), r"\1, \2", location)       # "CAN - Winnipeg MB Gamble Pl" (Ryder)
    location = re.sub(r"\bCAN-([A-Z][A-Za-z ]+)-(?!Virtual)([^;-]+)(?:-[^;]*)?", lambda m: f"{m[2].strip()}, {c}" if (c := province(m[1])) else m[0],
                      location)                                               # "CAN-ON-Oakville-Upper Middle Rd" (Onterris)
    parts = [p.strip() for p in location.split(";")]
    for i, part in enumerate(parts):
        if m := PROVINCE_FIRST.fullmatch(part):
            words = m[2].split()
            town = next((t for n in range(len(words)) if (t := CITIES.get(key(" ".join(words[n:])), {}).get(m[1]))), None)
            parts[i] = f"{town}, {m[1]}" if town else part
    return "; ".join(parts)


PLACES = {}         # {employer: {its own words for a place (a pattern): the town they mean}}
WORDING = {}        # {employer: [(a pattern in its places, what to put there)]}


def add_homes(employers):
    """An employer that works in one town or one province says so in its own sources.json entry: "home": "Windsor ON" or
    "home": "ON". New employers go there, not in LOCAL and REGIONAL above: chats can add those at the same time.
    "places" says what an employer's own words mean, when they are the job's whole place or, for a job without one, stand in
    its title: {"Peel/Dufferin": "Brampton, ON; Orangeville, ON"}, {"Stratford Centre": "Stratford, ON"}. pdf_list.py also looks
    for them at the top of a document.
    "place_wording" says how it writes every place, as a pattern and what to put there: {"^(.+?) STORE - \\\\d+$": "\\\\1"} for Home
    Depot's "TROIS RIVIERES STORE - 7169". It comes before "places"."""
    for s in employers:
        if s.get("place_wording"):
            WORDING[s["id"]] = [(re.compile(k), v) for k, v in s["place_wording"].items()]
        if s.get("places"):
            PLACES[s["id"]] = s["places"]
        home = s.get("home")
        if home in PROVINCES:
            REGIONAL[s["id"]] = home
        elif home:
            if home[-3:-2] != " " or home[-2:] not in PROVINCES:
                raise ValueError(f'{s["id"]}: "home" must be a town and its province ("Windsor ON") or a province ("ON")')
            LOCAL[s["id"]] = home


_EMPLOYERS = Path(__file__).resolve().parent.parent / "sources.json"
if _EMPLOYERS.exists():
    add_homes(json.loads(_EMPLOYERS.read_text(encoding="utf-8"))["sources"])


WORK_FIELD = re.compile(r"(?im)^\s*(?:[-•*]\s*)?(?:(?:primary|other|additional|alternate|possible) )?(?:work locations?|work sites?|work address|place of work|lieux? de travail)\s*:[ \t]*(.*)$")


def work_fields(description):
    """Preserve explicit work addresses and any consecutive rows in their location list."""
    rows = []
    matches = list(WORK_FIELD.finditer(description))
    if matches:
        matches.extend(re.finditer(r"(?im)^\s*(?:additional|alternate|other|eligible) locations?\s*:[ \t]*(.*)$", description))
    for match in sorted(matches, key=lambda item: item.start()):
        field = match[1].strip()
        if field and not NON_SITE.search(field):
            rows.append(SENTENCE_END.split(field, maxsplit=1)[0])
        following = description[match.end():].lstrip("\r\n").splitlines()
        rows.extend(location_lines(following, 0, True))
    return list(dict.fromkeys(rows))


def resolve(source, location, description, url="", title="", *, fields=None):
    local = LOCAL.get(source)
    hint = local[-2:] if local else REGIONAL.get(source)
    fields = work_fields(description) if fields is None else fields
    advertised = location
    if fields:
        # The employer can distinguish the actual worksite from the advertised recruiting cities.
        explicit = "; ".join(fields)
        if not any(town for _, town in sites(explicit, hint)):
            if local and source in BUILDINGS_ONLY and not re.search(r"remote|virtual|télétravail", explicit, re.I):
                return {hint: [local[:-3]]}, False
            return {code: [] for code, _ in sites(explicit, hint)}, True
        location, description, url, title = explicit, "", "", ""
    regions = {}

    def add(text):
        context = next(iter(regions)) if len(regions) == 1 else hint
        for code, town in sites(text, context):
            towns = regions.setdefault(code, [])
            if town and town not in towns:
                towns.append(town)

    if source == "mcgill" and location:
        if location in {"LODS Research Centre", "MacdonaldStewart Bld"}:
            return {"QC": ["Sainte-Anne-de-Bellevue"]}, False
        if location in {"Burnside Hall", "Bishop Mountain Hall", "Davis House", "McIntyre Medical",
                        "Bronfman Building", "Sherbrooke 1010", "McConnell Eng. Bldg.", "Sherbrooke 680",
                        "Penfield 740", "Stewart Biology Bldg", "McLennan Library", "Brown Student Serv.",
                        "McGill College 2001", "Day, Chancellor,Hall", "Macdonald Eng. Bldg.", "JGH - Jewish General Hosp."}:
            return {"QC": ["Montréal"]}, False
    location = re.sub(r"^Locations?\s*:?\s+(?=[A-Z])", "", location)         # the label was read too: "Location Newmarket, Ontario" (Zanchin)
    if source in WORDING:
        parts = [p.strip() for p in location.split(";")]
        for pattern, said in WORDING[source]:
            parts = [pattern.sub(said, p).strip() for p in parts]
        location = "; ".join(parts)
    for words, meant in PLACES.get(source, {}).items():
        if re.fullmatch(words, location, re.I) or not location and re.search(words, title, re.I):
            location, description = meant, description.replace(location, meant) if location else description     # its text says "Location: Peel/Dufferin" too
            break
    else:
        if PLACES.get(source) and ";" in location:                     # several places: "MRL L; YQB NE; YYC M" (Siemens Healthineers)
            location = "; ".join(next((meant for words, meant in PLACES[source].items() if re.fullmatch(words, part, re.I)), part)
                                 for part in map(str.strip, location.split(";")))
    location = province_first(location)
    if source in BUILDINGS_ONLY and not fields:
        # the location is a school or building name ("Bannerman", "Highfield Building"), and some school names are
        # also neighbourhoods or hamlets elsewhere: these employers work in one city only
        return {hint: [local[:-3]]}, False
    if source == "nait" and re.search(r"\b(?:Main|Patricia|Souch) Campus\b", location):
        add("Edmonton, AB")
    if source in TOWN_FIRST:
        add(town_first(location, hint))
    more = MORE.search(location)
    location = CAMPUS.get((source, location)) or MORE.sub("", location)
    add(location)
    multi = False
    expected = sum(map(len, regions.values())) + int(more[1]) if more else 0
    open_area = False

    def coverage(line):
        nonlocal expected, multi, open_area
        for match in MULTI.finditer(line):
            multi = True
            if match[1]:
                expected = max(expected, int(match[1]) + int("+" in match[0]))
        # A province after a comma qualifies the town. A separate region in
        # "Wetaskiwin, AB; Calgary, AB; Alberta" leaves additional towns open.
        sections = [part.strip() for part in re.split(r"[;|\n]", line) if part.strip()]
        if OPEN_AREA.search(line) or any(key(x) in AREAS for x in re.split(r"[;,|\n]", line)):
            open_area = True
        if len(sections) > 1 and any(province(x) or re.fullmatch(r"(?:various|multiple)(?: locations)?", x, re.I)
                                     for x in sections):
            open_area = True

    coverage(location)
    if fields:
        coverage(advertised)
        if advertised_more := MORE.search(advertised):
            expected = max(expected, 1 + int(advertised_more[1]))
    if (not any(regions.values()) or multi or more or not local or len(regions) > 1
            or re.search(r"(?im)^\s*(?:(?:work|job|additional|other) )?(?:locations(?:\(s\))?|location\(s\)|work sites|lieux de travail)\s*[:\n]", description)):
        for line in evidence(description):
            coverage(line)
            add(line)
    if not any(regions.values()) and "/job/" in url:
        slug = unquote(url.split("/job/", 1)[1].split("/")[0])
        if source == "canadapost" and slug[-2:] in PROVINCES:
            # Canada Post job URLs start with the city and end with the province.
            code = slug[-2:]
            regions.setdefault(code, [])
            for n in range(min(8, len(slug.split("-")) - 2), 0, -1):
                town = CITIES.get(key("-".join(slug.split("-")[:n])), {}).get(code)
                if town:
                    regions[code].append(town)
                    break
        elif ".myworkday" in url:
            from .workday_place import place
            add(place(url) or "")
    if local and not fields and not any(regions.values()) and not re.search(r"\b(?:remote|virtual|anywhere|télétravail)\b", location, re.I):
        if local[:-3] not in regions.setdefault(hint, []):
            regions[hint].append(local[:-3])
    broad = re.search(r"\b(?:across|within|throughout|anywhere in|remote in) (.+)$", location, re.I)
    if broad and province(broad[1]):
        regions.setdefault(province(broad[1]), [])
    if hint and not regions:
        regions[hint] = []
    count = sum(map(len, regions.values()))
    # Explicit towns remain searchable even when another part of the posting has no precise site.
    unresolved = open_area or count < expected or bool(multi and not expected and count < 2 and not local)
    return regions, unresolved
