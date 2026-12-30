"""Canadian work sites for the board. Never treat arbitrary address fragments as towns. A place that cannot be told for certain
stays unconfirmed: a missing pin is better than a wrong one. The places themselves are in pipeline/gazetteer.py."""
import json
import re
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import unquote

from .gazetteer import CITIES, ORDINARY, POSTAL, PROVINCES, a_name, abroad, among, city_of, key, km, likeliest, named, only_one, plain, province, well_known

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
REGIONAL = {**dict.fromkeys(("alberta", "ahs", "wcb", "nait", "rmwb", "norquest"), "AB"), "nwtgov": "NT",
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
                     "operacanada", "lumenus", "cltoronto", "familyservicetoronto",
                     "cifar", "the519", "harbourfront", "canadianwomen"), "Toronto ON"),
    "robinhood": "Sherwood Park AB", "banffcentre": "Banff AB", "covenanthousebc": "Vancouver BC",
    "oldbrewery": "Montréal QC", "ottawahumane": "Ottawa ON", "ysbottawa": "Ottawa ON",
    "manitobapossible": "Winnipeg MB", "assiniboinepark": "Winnipeg MB", "unitedwaywinnipeg": "Winnipeg MB",
    "mainstreetproject": "Winnipeg MB", "missionhamilton": "Hamilton ON", "wesleyurban": "Hamilton ON", "ywcahamilton": "Hamilton ON",
    "ywcasaskatoon": "Saskatoon SK", "creativeoptions": "Regina SK", "magma": "Moncton NB", "stellascircle": "St. John's NL",
    "feednovascotia": "Dartmouth NS", "phoenixyouth": "Halifax NS", "ymcaswnb": "Saint John NB", "winnipeghumane": "Winnipeg MB",
    "beaconcs": "Victoria BC", "archway": "Abbotsford BC",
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
                     "connective", "baptisthousing", "phoenixsociety", "phs", "ywcabc", "askwellness"), "BC"),
    **dict.fromkeys(("costi", "cmhaontario", "ymcathreerivers", "ymcaswo", "ontariospca", "rbg", "peelcas",
                     "indwell", "cmhayork", "circleofcare", "nativechild"), "ON"), "stamant": "MB",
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

# regions that lie wholly in one province: the province is known, the town is not. They say nothing about the places next to
# them ("Edmonton; Greater Toronto Area"), except for a town whose province is not known otherwise.
AREAS = {key(n): c for c, names in {
    "ON": """Greater Toronto Area|GTA|GTHA|Greater Toronto|Greater Toronto and Hamilton Area|Golden Horseshoe|Durham Region|York Region|Peel Region|
Halton Region|Niagara Region|Waterloo Region|Region of Durham|Region of York|Region of Peel|Region of Halton|Region of Waterloo|Simcoe County|
Simcoe Muskoka|Grey Bruce|Kawarthas|Muskoka Region|National Capital Region|Ottawa Valley|Southwestern Ontario|Southern Ontario|Northern Ontario|
Eastern Ontario|Niagara|Greater Niagara Region|Muskoka|Nipissing|Northwestern Ontario|Northeastern Ontario|Central Ontario|Western Ontario|South Western Ontario|GTA West|GTA East|GTA North|GTA Central""",
    "BC": """Metro Vancouver|Greater Vancouver|Lower Mainland|Okanagan|Okanagan Valley|Fraser Valley|Vancouver Island|Kootenays|East Kootenay|West Kootenay|
Interior BC|Northern BC|Southern Interior|Cariboo|Sunshine Coast|Sea to Sky|Peace Region|Greater Victoria|North Shore|Thompson Okanagan""",
    "QC": """Montérégie|Estrie|Outaouais|Laurentides|Lanaudière|Gaspésie|Abitibi-Témiscamingue|Abitibi|Côte-Nord|Mauricie|Centre-du-Québec|
Chaudière-Appalaches|Bas-Saint-Laurent|Rive-Sud|Rive-Nord|South Shore|Grand Montréal|Greater Montreal|Greater Montreal Area|Beauce|Charlevoix|
Capitale-Nationale|Saguenay-Lac-Saint-Jean|Lac-Saint-Jean|Eastern Townships|Cantons-de-l'Est|Nord-du-Québec|West Island|Montérégie-Est|Nunavik""",
    "AB": "Northern Alberta|Southern Alberta|Central Alberta|Peace Country|Alberta Rockies", "NS": "Cape Breton|Annapolis Valley|South Shore Nova Scotia",
    "SK": "Northern Saskatchewan|Southern Saskatchewan", "MB": "Northern Manitoba|Southern Manitoba|Interlake|Westman|Eastman",
}.items() for n in names.replace("\n", "").split("|")}
# four Ontario regions that share their name with a town: together they are the regions ("Toronto, Durham, Peel, York")
REGIONS = {"durham", "peel", "york", "halton", "simcoe"}
MULTI = re.compile(r"\b(?:(\d+)\s*\+?|multiple|various|several|different|divers|diverses|plusieurs)\s+(?:(?:possible|work|canadian|available) )?"
                   r"(?:locations?|sites?|lieux|endroits?|emplacements?|villes|cities|succursales|établissements|installations)\b", re.I)
LABEL = re.compile(r"^(?:(?:primary|other|job|work|office|additional|possible|alternate|available|all available|eligible|preferred|position|hospital|base|working|"
                   r"designated work|role|intended|main|secondary|store|campus|posting|workplace|work site|program and site|predictable work|home) )?"
                   r"(?:locations?(?:\(s\))?(?: of work| name| address| \(start point\))?|city|cities|town|municipality|branch|work ?sites?|workplaces?|place of work|"
                   r"(?:autres )?(?:lieux?|emplacements?)(?: (?:principal|de travail|du travail|du poste|additionnels?|supplémentaires?)| d['’]emploi)?|ports? d['’]attaches?|ville|province|work address)"
                   r"\s*[:\-–]?\s*$", re.I)
PLURAL = re.compile(r"locations|location\(s\)|cities|work ?sites|workplaces|lieux|emplacements|secondary|ports|attaches", re.I)
OPEN_AREA = re.compile(r"(?:^|[;,/|]\s*|\b(?:and|or)\s+)(?:(?:other|additional) (?:work )?(?:locations?|sites?|cities|towns)"
                       r"(?: (?:across|throughout|within|in)\b|\s*$)|(?<!and )(?<!or )surrounding (?:areas?|communities)|"
                       r"(?:various|multiple) (?:locations|sites) (?:across|throughout|within|in)|"
                       r"(?:remote )?(?:anywhere in|throughout|across|province[- ]?wide|nationwide|partout (?:au|en|dans)|à travers)|"
                       r"(?:northern|southern|central|eastern|western|rural) (?:" + "|".join(PROVINCES.values()) + r")|"
                       r"autres (?:lieux|villes|régions))\b", re.I)
# what follows these words is where the work reaches, not where it is done
SERVED = re.compile(r"(?:^|\W)\(?(?:covering|serving|servicing|service area|areas? served|including,? but not limited|with (?:\w+ )?travel|within driving distance|close to|nestled)\b.*", re.I)
SENTENCE = re.compile(r"\b(?:is|are|has|have|will|drive from|minutes?|between|possibilit(?:y|é)|est|sont|situé)\b", re.I)
LIST_ITEM = re.compile(r"^(?:[-•*–▪]\s*|\d{1,3}[.)]\s+)")
NON_SITE = re.compile(r"\b(?:headquarter(?:s|ed)|head ?offices?|mailing address|contact|travel(?:l?ing)?|clients?|customers?|offices are|siège social|"
                      r"founded|fondée|benefits?|territor(?:y|ies)|we have (?:offices|locations)|our (?:other )?(?:offices|locations))\b", re.I)
SITE_LIST = re.compile(r"\b(?:work |station |job )?(?:locations|work sites) (?:may |can )?include\s*:?\s+(.+)", re.I)
# "jobs in the following locations and more:", with the towns on the lines below
HEADING = re.compile(r"\b(?:jobs?|positions?|roles?|openings?|hiring|available|shifts?|work(?:ing)?|based)\b[^:\n]*\bfollowing (?:locations|cities|communities|sites|offices)"
                     r"( and more)?\s*:$", re.I)
SENTENCE_END = re.compile(r"(?<!\bSt)(?<!\bSte)(?<!\bMt)(?<!\bFt)(?<!\bN\.B)\.\s+", re.I)
WHO = r"(?:position|role|job|opportunity|contract|internship|candidates?|incumbent|person|you|poste|emploi|rôle|personne|titulaire)"
BASED = re.compile(
    rf"\b(?:{WHO} (?:(?:is|will be|can be|may be|would be|must be|est|sera|are|to be) )?(?:primarily |physically |currently |principalement )?"
    r"(?:based|located|situated|basée?|située?)(?: out of| at| in| on| from| à| au| dans)|^(?:based|located|basée?|située?) (?:out of|in|at|à)|"
    rf"(?:{WHO} (?:will |would |may |can )?|^)work (?:out of|from|at|in)|{WHO} (?:is|will be) in|can be based (?:at|in)|locations? include|"
    r"lieu de travail à|(?:role|position|job) (?:is|will be) (?:on-?site|hybrid|in-office) (?:in|at)|(?:poste|titulaire|personne)[^.\n]{0,20} travaillera à|"
    r"(?:join|(?:role|position|job|based|work) (?:at|in|from|out of)) our|"
    # a choice of offices: "to work from the branch most convenient for you, with locations in London, Windsor and Sarnia"
    r"work (?:in|at|from|out of) (?:one of|any of|the) [^.\n]{0,45}\b(?:offices|locations|branch|branches|sites)\b[^.\n]{0,50}? in)"
    r"\s+([^!?\n]{2,250})", re.I)
# "This is a fully remote position", not "remote-friendly" and not "remote/field"
REMOTE_JOB = re.compile(r"(?:\bthis is|\b(?:position|role|job|opportunity|poste|emploi) (?:is|est)) (?:an? |un )?(?:fully |full-time |100 ?% |completely |entirely |permanently "
                        r"|entièrement |à 100 ?% )?(?:remote|virtual|work[- ]from[- ]home|en télétravail|à distance)\b(?![-/ ]*(?:friendly|first|eligible|field|or|and (?:hybrid|field|on|localized)|only|centric|"
                        r"(?:work )?(?:locations?|sites?|areas?|communit|camps?|lodges?)))[^.\n]*", re.I)
REMOTE = re.compile(r"\b(?:remote(?:ly)?|virtual(?:ly)?|t[ée]l[ée]travail|(?:work|working)[- ](?:from|at)[- ]home|wfh|home[- ]based|homebase|"
                    r"à distance|telecommut\w*|telework\w*|anywhere)\b|^\W*(?:canada )?home(?:[- ]?office)?\W*$", re.I)
NOT_REMOTE = re.compile(r"\(?(?:\b(?:this|the) (?:is|position|role|job)\b[^().;,\n]{0,20}\s)?\b(?:is )?not (?:an? |currently |eligible for |available for )*"
                        r"(?:remote|virtual|work[- ]from[- ]home)\b(?: (?:position|role|job|work|opportunity))?\)?|\b(?:pas|aucun) (?:de |en )?télétravail\b", re.I)
PRESENT = re.compile(r"\b(?:hybrid\w*|hybride|on-?site|in[- ]office|in[- ]person|présentiel|en personne|sur place|partially|partial|partly)\b|days?\b", re.I)
ALTERNATIVE = re.compile(r"\b(?:or|ou)\b|[/;|]", re.I)
STREET = r"(?:street|st|road|rd|avenue|ave|drive|dr|boulevard|blvd|parkway|pkwy|crescent|cres|lane|way|highway|hwy|line|trail|court|place|square|unit)"
# "60 Guildwood Parkway Scarborough", "514 Deline St. Peterborough": the town after the street
STREET_TOWN = re.compile(rf"^.*\d.*\b{STREET}\b\.?(?:\s+(?:[NSEW]\b\.?|north\b|south\b|east\b|west\b))?\s+(?=[^\W\d])", re.I)
BUILDING = re.compile(r"\b(?:street|avenue|road|drive|boulevard|floor|tower|building|campus|centre|center|highway|rue|office|chemin)\b", re.I)
NOT_A_TOWN = {"", "ca", "can", "canada", "remote", "hybrid", "various", "multiple", "main", "central", "downtown", "north", "south", "east", "west", "ontario",
              "unknown", "hall", "fairmont", "station", "office", "conservation", "science", "tobedetermined", "tbd", "onsite", "inperson"}
OFFICES = {"field", "home", "head", "main", "central", "business", "front", "corporate", "quebec", "london", "paris", "regional", "branch", "sales"}
SEPARATOR = re.compile(r"\s*([,)/&\[\]]|\((?!near )|\s[-–—]+\s|(?<![\w'’-])(?:and\s*/\s*or|or|and|ou|et|including)(?![\w'’-]))\s*", re.I)
POSTAL_CODE = re.compile(r"\b([ABCEGHJ-NPRSTVXY]\d[A-Z])[ -]?(?:\d[A-Z]\d\b)?")
CODE = "|".join(PROVINCES)
PATH = re.compile(rf"\b(?:Canada|CA) \| (?:{CODE})(?: \| [^|;\n]+)?")                                  # one place: "Canada | QC | Laval"
STARTS_WITH_PROVINCE = re.compile(rf"({'|'.join(PROVINCES.values())}|Quebec) (?:for|and|with|on|as|to|until|or|but|where|who) ")       # "Nova Scotia for 4 years"
WITH_PROVINCE = re.compile(rf"[,(] ?(?:{CODE}|{'|'.join(PROVINCES.values())}|Québec)\b")
ENDS_IN_PROVINCE = re.compile(rf"(\S.*?)[ ,-]+({CODE}|{'|'.join(PROVINCES.values())}|Quebec|Newfoundland)$")


class Reading:
    """What some words say about where the work is."""

    def __init__(self):
        self.spots, self.codes, self.unknown = [], [], False         # towns; provinces named without a town; words that name no known place
        self.canada = self.abroad = self.remote = False

    def add(self, spot):
        if spot not in self.spots:
            self.spots.append(spot)


def _foreign(part, before, previous):
    """Whether a part of an address is another country, one of its states or a city that is only abroad."""
    from .abroad import CALIFORNIA, CITIES_ABROAD, COUNTRY_CODES, FOREIGN, STATE_CODES
    k = key(part)
    if k in FOREIGN or k in CITIES_ABROAD:
        return True
    if part == "CA":
        return key(previous) in CALIFORNIA
    return bool(previous) and before in {",", "("} and part in (STATE_CODES | COUNTRY_CODES) - set(PROVINCES)


class _Part:
    """One piece of an address. kind: "town" (or any other name), "province", "bound" (a province that belongs to the town beside it),
    "area", "canada", "abroad", "manner" (remote, hybrid). direct: the province written beside a town."""
    __slots__ = ("words", "before", "bracket", "dash", "code", "direct", "kind", "spot")

    def __init__(self, words, before, bracket):
        self.words, self.before, self.bracket, self.dash = words, before, bracket, bool(re.fullmatch("[-–—]+", before))
        self.code = self.direct = self.spot = None
        self.kind = "town" if re.search(r"[^\W\d_]{2}", words) else "number"


def _parts(segment):
    """The pieces of one address or list, each with what stands before it and whether it is in brackets."""
    if re.search(r"\s[-–—]\s", segment) and not re.search("[,(]", segment) and a_name(segment):          # "Grand Falls - Windsor"
        return [_Part(segment.strip(" .:"), "", False)]
    pieces, out, depth = SEPARATOR.split(segment), [], 0
    for n in range(0, len(pieces), 2):
        before = pieces[n - 1].strip().lower() if n else ""
        depth = max(0, depth + (before in "([" if before else 0) - (before in ")]" if before else 0))
        words = pieces[n].strip(" .:*–—-")
        if words:
            out.append(_Part(words, before, depth > 0))
            if out[-1].dash and len(out) > 1:
                out[-2].dash = True
    return out


def _bind(parts):
    """Give each town the province written beside it: "Ottawa (Ontario), Gatineau (Québec)", "ON - Toronto", "Leduc, AB"."""
    for n, p in enumerate(parts):
        previous = parts[n - 1].words if n else ""
        if key(p.words) in {"ca", "can", "canada"} and not (p.words == "CA" and _foreign("CA", p.before, previous)):
            p.kind = "canada"
        elif code := province(re.sub("^(?:au|en) ", "", p.words)) or (m := STARTS_WITH_PROVINCE.match(p.words)) and province(m[1]):
            p.kind, p.code = "province", code
        elif key(p.words) in AREAS:
            p.kind, p.code = "area", AREAS[key(p.words)]
        elif REMOTE.fullmatch(p.words) or PRESENT.fullmatch(p.words) or re.fullmatch(r"(?:fully |100% ?)?(?:remote|hybrid|télétravail)(?: work)?(?: position)?", p.words, re.I):
            p.kind = "manner"
    said = [p for p in parts if p.kind != "canada"]
    # "Québec" is the city when a province or a list of other towns follows it, else the province ("Mirabel, Quebec", "CAN, Quebec, Montreal")
    for n, p in enumerate(said):
        if key(p.words) == "quebec" and p.kind == "province" and not (n and said[n - 1].kind == "town" and p.before != "-") and p is parts[n]:
            after = said[n + 1:]
            if after and (after[0].kind == "province" or after[0].kind == "town" and after[0].bracket) or n == 0 and len(after) > 1 and all(q.kind == "town" and q.before in {",", "and", "or", "et", "ou"} for q in after):
                p.kind, p.code = "town", None
    towns = [p for p in said if p.kind == "town"]
    if len({key(p.words) for p in towns} & REGIONS) > 1:
        for p in towns:
            if key(p.words) in REGIONS:
                p.kind, p.code = "area", "ON"
    def beside(near, p):
        """The nearest piece on one side, when it is a place that has no province yet. In "Ottawa (East End), ON" that is Ottawa."""
        q = next((q for q in near if q.kind not in ("manner", "number") and (p.bracket or not q.bracket)), None)
        return q if q and q.kind == "town" and not q.direct else None

    for p in said:
        if (m := ENDS_IN_PROVINCE.fullmatch(p.words)) and p.kind == "town" and (code := province(m[2])) and not a_name(p.words):
            p.words, p.direct = m[1], code
    for n, p in enumerate(said):
        if p.kind != "province":
            continue
        before, after = beside(reversed(said[:n]), p), beside(said[n + 1:], p)
        # "Toronto, ON", but also "ON - Toronto" and "Client site - AB - Edmonton"
        if after and not (before and _fits(before.words, p.code)) and (not before or _fits(after.words, p.code)):
            after.direct, p.kind = p.code, "bound"
        elif before:
            before.direct, p.kind = p.code, "bound"
        elif n and said[n - 1].direct == p.code:                  # "Airdrie AB, Alberta"
            p.kind = "bound"
    for n, p in enumerate(said):                                 # "Atlanta, GA": neither is in Canada
        if p.kind == "town" and not p.direct and _foreign(p.words, p.before, said[n - 1].words if n else ""):
            p.kind = "abroad"
            if n and said[n - 1].kind == "town" and not said[n - 1].direct and p.before in {",", "("}:
                said[n - 1].kind = "abroad"
    return said


def _fits(words, code):
    return any(named(w, code) for w in (*_wordings(words), STREET_TOWN.sub("", words)))


def _wordings(words):
    """A place as written, then the town inside longer words: "Ottawa area", "Calgary Office", "City of Airdrie", "850 4th St Hope"."""
    yield words
    if ":" in words:                                              # "at one of our offices: Halifax (NS), Moncton (NB)"
        yield words.rsplit(":", 1)[1].strip()
    tidy = re.sub(r"^.{0,40}\b(?:based|located|situated|on-?site|basée?|située?|sur place) (?:in|at|à) ", "", words, flags=re.I)
    tidy = re.sub(r"^(?:the )?(?:à |city of|town of|village of|municipality of|district of|ville de|ville d['’]|various locations in|locations? in|"
                  r"other locations? - |a vacancy in|downtown|based in|(?:\w+ )?offices in|(?:which |that )include|centre-ville de|metro|greater|office in|bureau de)\s*", "", tidy, flags=re.I)
    tidy = re.split(r"\s+(?:may|will|depending|with|downtown|or other|on a)\b", tidy, flags=re.I)[0]
    if tidy != words:
        yield tidy
    if (m := re.fullmatch(r"(?:the )?(\S.*?) (?:area|region|and area|&amp; area)", tidy, re.I)):
        yield m[1]
    if (m := re.fullmatch(r"(\S.*?) (?:office|HQ|headquarters|hub|township|branch|head office)", tidy, re.I)) and key(m[1]) not in OFFICES:
        yield m[1]


def _town(p, code, own, look):
    """The place meant by one piece of an address. `code`: the province it lies in if nothing says otherwise; `own`: that province
    stands in the same address, not only in the rest of the posting or with the employer. `look`: what _segment knows."""
    if key(p.words) in NOT_A_TOWN:
        return None
    pick = look["pick"]
    if p.direct:
        for words in _wordings(p.words):
            if spots := named(words, p.direct):
                return pick(spots)
        after_street = STREET_TOWN.sub("", p.words)
        if after_street != p.words and (spots := named(after_street, p.direct)):
            return pick(spots)
        words = p.words.split()
        if BUILDING.search(p.words):
            rest = re.sub(r"^.*\b(?:rue|chemin|avenue|boulevard)\s+\S+\s+", "", p.words, flags=re.I)
            # some Québec street addresses end with the city without a comma
            return pick(named(rest, p.direct)) if rest != p.words and re.search(r"\d", p.words) else None
        if len(words) > 1 and key(words[-1]) in {"north", "south", "east", "west", "downtown", "central", "nord", "sud", "est", "ouest"}:
            return pick([s for s in named(" ".join(words[:-1]), p.direct) if s.kind in ("town", "district")])
        return None
    if BUILDING.search(p.words) and not re.fullmatch(r"\S.* office", p.words, re.I):
        return None
    careful, alone = look["careful"], look["alone"]
    for words in _wordings(p.words):
        if again := next((t for t in look["beside"] if key(t.name) == key(words) and (not code or t.code == code)), None):
            return again
        if key(words) in REGIONS and (careful or not alone):      # "Oshawa, Durham": the region, not the town far from it
            return None
        common = key(words) in ORDINARY
        if common and (careful or not alone or not look["listing"]):
            continue
        best, there = well_known(words), named(words, code) if code else []
        spot = pick(there)
        if spot and (careful or not own and not alone) and (spot.kind in ("place", "part") or spot.weight < 1000 and p is not look["first"]
                                                                          and (careful or not any(km(spot.at, s.at) < 100 for s in look["held"]))):
            spot = None
        if spot and spot.of and key(spot.of) in look["names"]:    # "Prince Rupert, Edmonton, AB": that city's neighbourhood
            return spot
        if spot and best and best.code != code and best.weight > 20 * max(spot.weight, 100):
            spot = None                                           # "Toronto" for an employer in Alberta
        elif spot:
            return spot
        elif there and not (best and best.weight >= 20000):
            return None                                           # its province has several places with this name
        if best and careful and look["within"] and best.code not in look["within"] and (alone or best.weight < 100000):
            return None
        if best and not abroad(words, best.weight, alone and look["single"], look["mixed"]):
            enough = 20000 if own else 5000 if careful else 0 if alone and not common and only_one(words) else 1000
            if best.weight >= enough:
                return best
    return None


def _listed_abroad(p):
    """Whether a name without a province shows that a list goes beyond Canada: Paris, Denver."""
    from .gazetteer import ABROAD
    best = well_known(p.words)
    return p.kind == "town" and not p.direct and ABROAD.get(key(p.words), 0) > 10 * max(best.weight if best else 0, 50000)


def read(text, hint=None, careful=False, beside=(), within=(), sure=False, listing=True):
    """Read an address, or a list of them. `hint`: the only province this employer works in, or that the posting names. `careful`:
    the words come from running text, where a name can be an ordinary word: hamlets and neighbourhoods then need their province
    beside them, and other towns must lie in the provinces the posting names (`within`). `beside`: the towns it names already.
    `listing`: the words are what the employer gives as the job's place, all of it. `sure`: the words were checked (sources.json "places"), so namesakes are no doubt."""
    out = Reading()
    out.canada = bool(re.search(r"\bcanada\b|\bCAN?\b", text, re.I))
    text = re.sub(r"^(?:\d+\+?|various|multiple|several)\s+(?:work )?(?:locations|sites)(?: available)?\s*[:–-]\s*", "", text, flags=re.I)
    text = re.sub(r"^(?:various|multiple|several|any|all)(?: locations?)? (?:in|across|throughout) ", "", text, flags=re.I)
    text = re.sub(r"Newfoundland (?:and|&) Labrador|Terre-Neuve-et-Labrador", "NL", text, flags=re.I)
    if "not" in text or "pas" in text:
        text = NOT_REMOTE.sub("", text)                                                      # "Armstrong, ON (this position is not remote)"
    text = re.sub(r"\bà Qu[ée]bec\b", "Québec, QC", text)                                    # the province is "au Québec"
    text = text.replace(" : ", ", ")                                                         # "Canada : Ontario : Renfrew"
    text = re.sub(r"\bCA-(?=[A-Z])|\bCanada-(?=[A-Z])|(?<=[a-zé])\s+Canada\b", "", text)      # "Vaughan, CA-ON", "Canada-Toronto", "Toronto Canada"
    text = re.sub(rf"(?<![\w-])({CODE})-(?=[A-ZÉ][a-zé])", r"\1 - ", text)                                  # "NL-St. John's"
    segments, everywhere = [], set()
    for words in re.split(r"[;|\n•]", text):
        code = next(iter(POSTAL_CODE.findall(words)), None)
        words = POSTAL_CODE.sub("", words)
        if words.strip() or code:
            parts = _bind(_parts(words))
            segments.append((parts, code, words))
            everywhere.update(p.code or p.direct for p in parts if p.code or p.direct)
    pieces = [p for parts, _, _ in segments for p in parts]
    out.abroad = any(p.kind == "abroad" for p in pieces)
    look = dict(careful=careful, within=within, sure=sure, listing=listing, single=len(segments) == 1, beside=list(beside),
                mixed=out.abroad or len(pieces) > 1 and any(map(_listed_abroad, pieces)))
    only = next(iter(everywhere)) if len(everywhere) == 1 else hint
    for parts, postal, words in segments:
        _segment(out, parts, postal, words, only, look)
    if len(segments) > 1 and listing and not sure:
        out.spots = among(out.spots)
    return out


def _segment(out, parts, postal, words, only, look):
    """Read one address, or one list of towns between commas, into `out`."""
    here = {p.code or p.direct for p in parts if p.code or p.direct}
    own = next(iter(here)) if len(here) == 1 else None
    towns = [p for p in parts if p.kind == "town"]
    abroad_too = any(p.kind == "abroad" for p in parts)
    area = POSTAL.get(postal)
    for p in towns if area else ():                               # "Vernon, ON, CA, V1T2C6": the postal code shows that ON is a mistake
        if p.direct and p.direct != area[1] and named(p.words, area[1]):
            p.direct = area[1]
            here.add(area[1])
    address = bool(postal) or any(re.search(r"\d", p.words) and re.search(rf"\b{STREET}\b", p.words, re.I) for p in towns)
    held, sure = [], None                                         # the towns found; the first of them that has its province beside it

    def pick(spots):
        return spots[0] if look["sure"] and spots else likeliest(spots, [area[0]] if area else (), look["beside"] + held)

    look = {**look, "pick": pick, "held": held, "names": {key(p.words) for p in towns}, "alone": len(towns) == 1, "first": towns[0] if towns and not look["careful"] else None}
    fame = {id(p): best.weight if (best := well_known(p.words)) else 0 for p in towns}
    for p in sorted(towns, key=lambda p: (not p.direct, p.bracket, -fame[id(p)])):       # the certain ones first: they help to place the others
        if sure and address and not p.direct:                     # one street address: the rest is the building's name
            p.kind = "building"
            continue
        n = towns.index(p)
        base = next((q.spot for q in reversed(towns[:n]) if q.spot and not q.bracket), None) if p.bracket and not p.direct else None
        if base:                                                  # "Montreal (St. Laurent)": a part of that city, never a town elsewhere
            spot = pick([s for s in named(p.words, base.code) if s.of and s.of in (base.name, base.of)])
            p.spot, p.kind = spot, p.kind if spot else "building"
        else:
            later = next((q.code or q.direct for q in parts[parts.index(p):] if q.code or q.direct), None)
            around = {s.code for s in held}
            guess = later or own or (next(iter(around)) if len(around) == 1 and not only else None)
            p.spot = _town(p, guess or only, bool(guess), look)
            if p.spot and sure and p.dash and not p.direct and p.spot.weight < 20000 and p.spot.of != sure.name:
                p.spot, p.kind = None, "building"                 # "Panorama - Calgary AB", "King Edward - Vancouver BC"
        if p.spot and abroad_too and not p.direct and p.spot.weight < 100000:
            p.spot = None
        if p.spot:
            held.append(p.spot)
            sure = sure or p.direct and p.spot
    # "Bacancour, QC, G9H 2Y8" is a slip of the pen; "Kearl Lake, AB, T6B 3P9" is another place than the office with that postal code
    named_there = area and any(p.direct and not re.search(r"\d", p.words) and not BUILDING.search(p.words) and
                               SequenceMatcher(None, key(p.words), key(area[2])).ratio() < 0.7 for p in towns)
    if not held and area and not named_there and not look["careful"] and postal[1] != "0" and not here - {area[1]} and not abroad_too:
        if spot := likeliest(named(area[2], area[1]), [area[0]]):      # only a street and a postal code: the town of that code
            held.append(spot)
    for p in parts:
        if p.kind in ("province", "area") or p.kind == "town" and p.direct and not p.spot:
            if (p.code or p.direct) not in out.codes:
                out.codes.append(p.code or p.direct)
        if p.kind == "building" and not held or p.kind == "town" and not p.spot and key(p.words) not in NOT_A_TOWN:
            out.unknown = True
    remote = bool(REMOTE.search(words)) and not PRESENT.search(words)
    if remote and held and not any(ALTERNATIVE.search(q.before) for q in parts):       # "Toronto - Remote": only the employer is there
        out.remote = True
        out.codes.extend(c for c in dict.fromkeys(s.code for s in held) if c not in out.codes)
        return
    out.remote |= remote and not held
    held = [p.spot for p in towns if p.spot] or held              # in the order they are written
    held = list(dict.fromkeys(city_of(s) or s if s.kind == "part" else s for s in held))
    if len(held) == 2:                                            # "Scarborough, Toronto, ON" is one place
        held = next(([a] for a, b in (held, held[::-1]) if a.of and city_of(a) == b), held)
    for s in held:
        out.add(s)


def sites(text, hint):
    """(province, town) for each place some words name; the town is "" when only its province is known."""
    said = read(text, hint)
    yield from ((s.code, s.name) for s in said.spots)
    yield from ((code, "") for code in said.codes if code not in {s.code for s in said.spots})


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
            if not OPEN_AREA.search(row) and key(row) not in AREAS and not read(row).spots:
                break
        yield row


def by_province(lines):
    """'New Brunswick: Fredericton, Moncton' -> 'Fredericton, NB; Moncton, NB', for the rows that start so."""
    for line in lines:
        name, _, towns = line.lstrip("•- ").partition(":")
        if not towns or not (code := province(name.strip())):
            return
        yield "; ".join(f"{town.strip()}, {code}" for town in re.split(r",|\band\b", towns) if town.strip())


# the names at the start of a sentence's end: "Toronto, Ontario and requires travel" -> "Toronto, Ontario"
NAMES = re.compile(r"(?:(?:our|the|one of our|either|(?:the )?(?:[A-Z][\w'’&-]+ ){1,3}offices? in|any of the following locations?:?|downtown|central|beautiful|our offices? in|notre|nos bureaux de) )*"
                   r"((?:(?:[A-ZÀ-ÖØ-Þ0-9][\w'’.À-ÿ-]*|and|or|et|ou|de|la|le|du|the|of|sur|en|office|area)(?![\w'’-])[\s,;/&()–-]*)+)")


def _statements(line):
    """The places in sentences about the job: "This role is based in Halifax or Moncton"."""
    for sentence in SENTENCE_END.split(line):
        if not NON_SITE.search(sentence):
            for said in BASED.findall(sentence):
                if names := NAMES.match(said):
                    yield "list" if "following locations" in sentence.lower() else "words", names[1].strip(" ,;/&(–-")


COMPANY_BASES = {"keewatinair"}         # "Locations:" in its postings lists the company's bases, not the job's


def evidence(text, about=()):
    """Only read location fields and work-site statements, not office contacts or employer history: ("label", words) for a place
    beside a label, ("list", words) beside one that announces several places, ("words", words) for a sentence about the job.
    `about`: read only the sentences with one of these towns (the rest cannot change a place that is known already)."""
    lines = [s.strip(" \t#*") for s in text.splitlines() if s.strip()]
    for i, line in enumerate(lines):
        label, sep, val = line.lstrip("•- ").partition(":")
        if not sep and (dash := re.match(r"(\S[^–—]{2,30}?) [-–—] (?=\S)", line)) and LABEL.fullmatch(dash[1]):      # "Lieu de travail — Toronto"
            label, sep, val = dash[1], "-", line[dash.end():]
        if label.lower().startswith("ports ") and re.search(r"\bfly[- ]in\b", text, re.I):          # the airports a camp's workers leave from
            continue
        if LABEL.fullmatch(label) and (sep or len(line) < 35):
            kind = "list" if PLURAL.search(label) or re.match(r"\s*(?:other|additional|alternate|possible|eligible|autres)\b", label, re.I) else "label"
            if val.strip():
                if label.lower() == "province" and province(val.strip()):
                    yield "label", province(val.strip())
                else:
                    place = SERVED.sub("", SENTENCE_END.split(val.strip(), maxsplit=1)[0])
                    if len(place.split()) > 8 and SENTENCE.search(place):
                        yield from _statements(val.strip())
                    elif place and not NON_SITE.search(place):
                        yield kind, place
            if label.lower() != "province":
                rows = list(location_lines(lines, i + 1, bool(val.strip())))
                yield from (("list" if len(rows) > 1 else kind, row) for row in rows)
        elif line.endswith(":") and "following" in line and (heading := HEADING.search(line)):
            rows = list(by_province(lines[i + 1:])) or location_lines([line, *lines[i + 1:]], 1, True)
            yield from (("list", row) for row in rows)
            if heading[1]:
                yield "list", "Other locations"
        elif "include" in line.lower() and (listed := SITE_LIST.search(line)):
            place = SENTENCE_END.split(listed[1], maxsplit=1)[0]
            if not NON_SITE.search(line[:listed.start()] + place):
                yield "list", place
        elif about and "following locations" not in line and not any(town in line for town in about):
            continue
        elif re.search(r"\b(?:based|located|situated|basée?|située?|work|locations?|lieu|travaillera|will be|is on-?site|is hybrid|join our)\b", line, re.I):
            yield from _statements(line)


def town_first(location, code):
    """'Edmonton Regional Office; Calgary' -> 'Edmonton, AB; Calgary, AB': the town each part starts with."""
    towns = []
    for words in (part.split() for part in location.split(";")):
        for n in range(min(5, len(words)), 0, -1):
            if town := CITIES.get(key(" ".join(words[:n])), {}).get(code):
                towns.append(f"{town}, {code}")
                break
    return "; ".join(towns)


PROVINCE_FIRST = re.compile(r"(?:[A-Z]{3} )?(%s)[ -](?=[A-Z])([^,()]+)" % CODE)


def province_first(location):
    """'NS Truro; NS Telehealth Dartmouth' (Medavie) -> 'Truro, NS; Dartmouth, NS': the town each part ends with.
    'ON-Markham' (Bayshore) -> 'Markham, ON'."""
    location = re.sub(r"\bCAN - (\D+?) (%s)\b[^;]*" % CODE, r"\1, \2", location)       # "CAN - Winnipeg MB Gamble Pl" (Ryder)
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
    Name a town only for an employer all of whose jobs are there: a job that says nothing about its place is pinned in that town.
    "places" says what an employer's own words mean, when they are the job's whole place or, for a job without one, stand in
    its title: {"Peel/Dufferin": "Brampton, ON; Orangeville, ON"}, {"Stratford Centre": "Stratford, ON"}. pdf_list.py also looks
    for them at the top of a document. A building goes there only when the employer's own site says which town it is in.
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


WORK_FIELD = re.compile(r"(?im)^\s*(?:[-•*]\s*)?(?:(?:primary|other|additional|alternate|possible) )?(?:work locations?|work sites?|work address|place of work|lieux? de travail)(?:\s*:| +[-–—] )[ \t]*(.*)$")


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


class _Search:
    """What is known about one posting's place so far, and whether it says that there are more places."""

    def __init__(self, hint):
        self.hint, self.spots, self.codes = hint, [], []
        self.several = self.open = self.unknown = self.canada = self.remote = False
        self.expected = 0

    def read(self, text, careful=False, sure=False, listing=False):
        """What some words say, read beside what is known already."""
        context = {s.code for s in self.spots} or set(self.codes)
        return read(text, next(iter(context)) if len(context) == 1 else self.hint, careful, self.spots, context, sure, listing)

    def add(self, said):
        """Take over what was read. Whether it names a town."""
        if len(self.spots) == 1 and self.spots[0] not in said.spots:              # "Toronto", then "Toronto (North York)": one work site
            self.spots = [next((s for s in said.spots if s.of == self.spots[0].name and s.code == self.spots[0].code), self.spots[0])]
        for s in said.spots:
            # the park or mall beside a town that is known already is the same work site
            if s not in self.spots and not (s.kind == "place" and any(km(s.at, t.at) < 15 for t in self.spots)):
                self.spots.append(s)
        self.codes.extend(c for c in said.codes if c not in self.codes)
        self.unknown |= said.unknown
        self.canada |= said.canada
        self.remote |= said.remote
        return bool(said.spots)

    def correct(self, said, line=""):
        """The posting's own text names another place than the site's list does ("Toronto" in the list, "Location: Kincardine, Ontario"
        in the text): the text is about this one job. The more exact of the two stays when they are the same place (Dorval, Montréal)."""
        if not said.spots or len(self.spots) != 1 or self.spots[0] in said.spots:
            return self.add(said)
        listed, told = self.spots[0], said.spots[0]
        close = len(said.spots) == 1 and km(listed.at, told.at) < 30
        exact = not line or bool(WITH_PROVINCE.search(line))
        if exact and re.search(r"\d", line) and told.weight < 20 * listed.weight:           # a street address
            close = False
        if listed.of and listed.of == told.name or close and told.of != listed.name and (told.weight > 3 * listed.weight or told.kind == "place"):
            return True
        if told.of and told.of != listed.name and not exact:                     # "Location - Cumberland" is a shop on that street
            return True
        self.spots = []
        return self.add(said)

    def coverage(self, line):
        """Notice "3 Locations", "across Alberta" and the like: places that are not all named."""
        for match in MULTI.finditer(line):
            self.several = True
            if match[1]:
                self.expected = max(self.expected, int(match[1]) + int("+" in match[0]))
        # A province after a comma qualifies the town. A separate region in
        # "Wetaskiwin, AB; Calgary, AB; Alberta" leaves additional towns open.
        line = PATH.sub(lambda m: m[0].replace(" | ", ", "), line)
        sections = [part.strip() for part in re.split(r"[;|\n]", line) if part.strip()]
        self.several |= bool(re.fullmatch(r"(?:multiple|various|plusieurs)\b.{0,12}", line.strip(), re.I))
        names = {key(x) for x in re.split(r"[;,|\n]", line)}
        if OPEN_AREA.search(line) or names & set(AREAS) or len(names & REGIONS) > 1:
            self.open = True
        if len(sections) > 1 and any(province(x) or re.fullmatch(r"(?:various|multiple)(?: locations)?", x, re.I) for x in sections):
            self.open = True

    def answer(self, blank, named=False):
        """({province: [towns]}, why a part of the place is not confirmed)."""
        regions = {}
        for s in self.spots:
            regions.setdefault(s.code, []).append(s.name)
        for code in self.codes or ([self.hint] if self.hint and not self.spots and not (self.remote and self.canada) else []):
            regions.setdefault(code, [])
        without = ",".join(code for code, towns in regions.items() if not towns)
        if self.spots:
            # Explicit towns remain searchable even when another part of the posting has no precise site.
            more = self.open or without or len(self.spots) < self.expected or self.several and not self.expected and len(self.spots) < 2 and not named
            return regions, ("more" + (":" + without if without else "")) if more else ""
        why = "remote" if self.remote else "several" if self.several or self.open or self.expected else "town" if self.unknown else \
            "province" if self.codes or self.hint and not blank else "country" if self.canada else "none" if blank else "town"
        return regions, why + (":" + without if without else "")


FROM_ANYWHERE = re.compile(r"#LI-Remote|\bwork from anywhere\b|\bopen to remote work\b|\bremote[- ]first\b(?! nation)", re.I)        # says little when a town is given
TOWN_LINE = re.compile(rf"[A-ZÉ][\w'’ .-]{{2,30}}, (?:{CODE}|{'|'.join(PROVINCES.values())}|Québec)(?:, Canada)?(?: \([^)]*\))?")
HIRED_FROM = re.compile(r"^Unit: [^\n]{2,60}? in ([^\n]{3,50})\nPoint of Hire Location:", re.M)          # a camp far from the town that hires for it
ADDRESS = re.compile(r"\W*(?:\S+ )?\d+[^:]{3,70}\b[A-Z]\d[A-Z] ?\d[A-Z]\d", re.I)


def remote_job(text):
    """Whether a posting says that all of its work is done from home."""
    low = text.lower()
    for word in ("remote", "virtual", "from home", "from-home", "télétravail", "à distance"):
        at = low.find(word)
        while at >= 0:                                            # only the words around it: this runs for every job
            m = REMOTE_JOB.search(text, max(0, at - 60), at + 160)
            if m and not re.search(r"\b(?:if|elsewhere)\b", text[max(0, m.start() - 60):m.start()], re.I) and not PRESENT.search(m[0]) and not re.search(r"\b(?:office|bureau|come in)\b", m[0], re.I):
                return True
            at = low.find(word, at + len(word))
    return False


TITLE_REMOTE = re.compile(r"(?:^|[(\[|,/–—-]\s*)(?:100 ?% |fully |full[- ]?time )?(?:remote|virtual|télétravail|work from home|home[- ]based)"
                          r"(?: (?:position|role|in|within|from|across) [^)\]|–—-]*| canada| on| bc| ab| qc)?\s*(?:$|[)\]|,–—-])", re.I)


def in_title(title):
    """The pieces of a title that can be its place: "Cook - Terrace, BC", "Nurse (Olds)", "Tutor in Brampton"."""
    pieces = re.split(r"\s+[-–—|:]+\s+|[()\[\]|]", title)
    yield from (p.strip() for p in reversed(pieces) if p.strip() and len(pieces) > 1)
    for p in (title, *pieces):
        if m := re.search(r"\b(?:in|at|à|for) ([A-ZÀ-Þ][^()|]{2,60})$", p.strip()):
            yield m[1]


def in_address(source, url):
    """The town in the web address of a posting: "/job/Terrace-Parts-Specialist-BC/1376722957/" (SuccessFactors), or Workday's."""
    if "/job/" not in url:
        return ""
    slug = unquote(url.split("/job/", 1)[1].split("/")[0])
    if ".myworkday" in url:
        from .workday_place import place
        return place(url) or ""
    if m := re.fullmatch(rf"(.+)-({CODE})(?:-[A-Z]\d[A-Z][- ]?(?:\d[A-Z]\d)?)?", slug):
        words = re.split(r"[-, ]+", m[1])
        for n in range(min(8, len(words) - (source != "canadapost")), 0, -1):
            name = " ".join(words[:n])
            if key(name) not in ORDINARY and (spot := likeliest(named(name, m[2]))) and spot.kind != "part":
                return f"{name}, {m[2]}"
    return ""


def resolve(source, location, description, url="", title="", *, fields=None):
    """Where the work of one posting is: ({province: [towns]}, why a part of it is not confirmed).

    The reason is "" when every place is known, else one word, then ":" and the provinces it may be in when those are known:
    "none", no location given; "country", only Canada; "province", only the province; "town", a place that cannot be confirmed;
    "several", several places without their names; "more", more places than the towns that are named; "remote".
    The posting is read in this order, and the next step only when the one before gives no town: its work address (`fields`), its
    location, a sentence about the work site, its title, its web address, the one town of an employer that works in one town."""
    local = LOCAL.get(source)
    hint = local[-2:] if local else REGIONAL.get(source)
    fields = work_fields(description) if fields is None else fields
    found = _Search(hint)
    advertised, blank = location, not (location or fields)
    building_only = source in BUILDINGS_ONLY
    if fields:
        # The employer can distinguish the actual worksite from the advertised recruiting cities.
        explicit = "; ".join(fields)
        found.add(found.read(location, listing=True))
        found = found if len(found.spots) == 1 and not found.remote else _Search(hint)
        found.codes, found.unknown, found.canada = [], False, False
        said = found.read(explicit)
        if said.spots:
            found.correct(said)
            found.coverage(explicit)
            found.coverage(advertised)
            if more := MORE.search(advertised):
                found.expected = max(found.expected, 1 + int(more[1]))
            return found.answer(blank, bool(local))
        found = _Search(hint)
        if said.remote:
            found.add(said)
            found.coverage(explicit)
            return found.answer(blank)
    if source == "mcgill" and location:
        if location in {"LODS Research Centre", "MacdonaldStewart Bld"}:
            return {"QC": ["Sainte-Anne-de-Bellevue"]}, ""
        if location in {"Burnside Hall", "Bishop Mountain Hall", "Davis House", "McIntyre Medical",
                        "Bronfman Building", "Sherbrooke 1010", "McConnell Eng. Bldg.", "Sherbrooke 680",
                        "Penfield 740", "Stewart Biology Bldg", "McLennan Library", "Brown Student Serv.",
                        "McGill College 2001", "Day, Chancellor,Hall", "Macdonald Eng. Bldg.", "JGH - Jewish General Hosp."}:
            return {"QC": ["Montréal"]}, ""
    location = re.sub(r"^Locations?\s*:?\s+(?=[A-Z])", "", location)         # the label was read too: "Location Newmarket, Ontario" (Zanchin)
    if source in WORDING:
        parts = [p.strip() for p in location.split(";")]
        for pattern, said in WORDING[source]:
            parts = [pattern.sub(said, p).strip() for p in parts]
        location = "; ".join(parts)
    checked = False
    for words, meant in PLACES.get(source, {}).items():
        if re.fullmatch(words, location, re.I) or not location and re.search(words, title, re.I):
            checked = True
            location, description = meant, description.replace(location, meant) if location else description     # its text says "Location: Peel/Dufferin" too
            break
    else:
        if PLACES.get(source) and ";" in location:                     # several places: "MRL L; YQB NE; YYC M" (Siemens Healthineers)
            location = "; ".join(next((meant for words, meant in PLACES[source].items() if re.fullmatch(words, part, re.I)), part)
                                 for part in map(str.strip, location.split(";")))
    if m := HIRED_FROM.search(description):
        location = m[1]
    location = province_first(location)
    if building_only:
        # the location is a school or building name ("Bannerman", "Highfield Building"), and some school names are
        # also neighbourhoods or hamlets elsewhere: these employers work in one city only
        return {hint: [local[:-3]]}, ""
    if source == "nait" and re.search(r"\b(?:Main|Patricia|Souch) Campus\b", location):
        found.add(read("Edmonton, AB"))
    if source in TOWN_FIRST:
        found.add(read(town_first(location, hint)))
    more = MORE.search(location)
    location = CAMPUS.get((source, location)) or MORE.sub("", location)
    found.add(found.read(location, sure=checked, listing=True))
    if more:
        found.expected = max(1, len(found.spots)) + int(more[1])
    found.coverage(location)
    if TITLE_REMOTE.search(title) and not re.search(r"operator \(remote", title, re.I) and not PRESENT.search(title + " " + location):
        found.codes.extend(c for c in dict.fromkeys(s.code for s in found.spots) if c not in found.codes)
        found.spots, found.remote = [], True
    if found.remote and not found.spots:
        # a remote job has a place only when its text names one where the person must be
        for kind, line in evidence(description):
            if kind != "words" and PRESENT.search(line):
                found.add(found.read(line))
        return found.answer(blank)
    incomplete, listed = found.several or found.open or len(found.spots) < found.expected, list(found.spots)
    corrected, about = False, ()
    if listed and not incomplete:
        about = {word for s in listed for word in (s.name, plain(s.name), s.name.upper(), re.split("[-' ]", s.name)[0]) if len(word) > 3}
    for kind, line in evidence(description, about) if not (listed and source in COMPANY_BASES) else ():
        careful = kind == "words" or bool(SENTENCE.search(line)) or len(line) > 300
        said = found.read(line, careful)
        said.unknown &= bool(said.spots) or kind != "words"       # "based in the community": no place was meant
        if listed and any(key(s.name) in key(location) and s not in listed for s in said.spots) and len(said.spots) == 1:
            continue                                              # "St. Clair", an office on St. Clair Avenue in Toronto
        if listed and not incomplete:
            again = any(s in listed for s in said.spots)          # "This role is based in Saint John or Blacks Harbour"
            if kind == "label" and not careful and not corrected and said.spots and not said.remote and len(listed) == 1:
                corrected = True
                if (said.unknown or said.codes) and re.search(r"\b(?:and|or|et|ou)\b|/", line):
                    found.add(said)                               # "Penticton-Main and Nanaimo": one of its places was not read
                else:
                    found.correct(said, line)
            elif said.spots and (kind == "list" or again and len(said.spots) > 1):
                corrected = True
                found.add(said)
            elif kind != "list" or not corrected:                 # "Other locations across Alberta" after the towns still counts
                continue
        elif kind != "words" or not found.spots or found.several:
            found.add(said)
        else:
            continue
        found.coverage(line)
    if remote_job(description) or not found.spots and FROM_ANYWHERE.search(description) and not re.search("#li-(?:hybrid|onsite)", description, re.I):
        found.codes.extend(c for c in dict.fromkeys(s.code for s in found.spots) if c not in found.codes)
        found.spots, found.remote = [], True
        return found.answer(blank)
    if not found.spots:                                           # the site's town or address right under the title
        for line in map(str.strip, description.splitlines()[:8]):
            if (TOWN_LINE.fullmatch(line) and not NON_SITE.search(line) or location and ADDRESS.fullmatch(line)) and found.add(found.read(line, listing=True)):
                found.unknown = False
                break
    for piece in () if found.spots else in_title(title):
        said = found.read(piece, careful=True)
        if said.spots and (not said.unknown or ENDS_IN_PROVINCE.search(piece)) and found.add(said):      # "Sarnia/Lambton County, ON"
            found.unknown = False
            break
    if not found.spots and (said := found.read(in_address(source, url), careful=True)).spots:
        found.add(said)
    if local and not found.spots and not found.remote and (hint in found.codes or not found.codes):
        found.add(read(f"{local[:-3]}, {hint}", sure=True))
        found.unknown = False
    return found.answer(blank, bool(local))
