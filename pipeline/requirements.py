"""Reads a posting's requirements out of its text, separating:
   essential   what the posting says is required (qualifications / requirements / minimum standards)
   asset       what it says is preferred (assets, "preference will be given...")
   skill       "skills required for success" lists (City of Edmonton): assessed at interview, not screened
   condition   conditions of employment (licence, checks, physical demands...)
   equivalency the posting's own statement of what may substitute for the education/experience

Nothing is invented. A posting with no recognisable qualifications section returns found=False, so the job is
kept for reading by hand. Lines that are not requirements (apply instructions, diversity statements, links,
template leftovers) are skipped, and each requirement keeps the exact line it came from."""
import re
from dataclasses import dataclass, field

from .relevance import BOILERPLATE_LINE, _heading, _key

# Heading text (as _key() writes it: lower case, punctuation turned into spaces) -> what the section holds.
_ESSENTIAL = ["qualifications", "minimum qualifications", "required qualifications", "essential qualifications",
              "mandatory qualifications", "qualifications and experience", "education and experience",
              "education training and experience", "education and training", "required education and experience",
              "minimum education and experience", "education experience and qualifications",
              "requirements", "minimum requirements", "essential requirements", "mandatory requirements",
              "basic requirements", "job requirements", "position requirements", "required skills and experience",
              "minimum recruitment standards", "what you bring", "what you will bring", "what we are looking for",
              "what we re looking for", "who you are", "you have", "your qualifications", "required", "education",
              "experience", "licences and certifications", "licenses and certifications", "certifications and licences",
              "certifications and licenses", "licences", "licenses", "certifications", "certifications and competencies", "certifications and licences",
              "certifications and licenses"]
_ASSET = ["assets", "asset", "preferred", "preferred qualifications", "desired qualifications", "desirable",
          "desirable qualifications", "desirable skills", "nice to have", "bonus", "would be an asset",
          "additional qualifications that are an asset", "preferred experience", "preferred skills"]
_SKILL = ["skills required for success", "knowledge skills and abilities", "skills and abilities", "knowledge and skills",
          "key skills", "core skills"]
_COND = ["conditions of employment", "other requirements", "special requirements", "additional requirements",
         "security requirements", "working conditions requirements", "availability", "availability for casual shifts",
         "shift availability", "availability for shifts"]
START = {**{k: "essential" for k in _ESSENTIAL}, **{k: "asset" for k in _ASSET}, **{k: "skill" for k in _SKILL},
         **{k: "condition" for k in _COND}}
# "Education: Bachelor's degree ..." (heading and requirement on one line). Only these labels are read this way.
LABELLED = re.compile(r"^(?P<label>education|experience|qualifications?|requirements?|licen[cs]es?(?: and certifications?)?|"
                      r"certifications?|assets?|preferred|desired|desirable|required|minimum requirements|"
                      r"minimum qualifications|minimum recruitment standards?)\s*[:\-\u2013]\s*(?P<rest>\S.*)$", re.I)
BULLET = re.compile(r"^\s*(?:[\u2022\u2023\u25aa\u25cf\u25e6\u2043\u2219\u00b7\u2013\u2014*\-]|o|\d{1,2}[.)])\s+")

# Sentences that state a requirement even when no heading introduces them.
SIGNAL = re.compile(
    r"\b(bachelor|master['\u2019]?s|doctorate|ph\.?d|degree|diploma)\b|"
    r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\+?\s*(\(\d+\)\s*)?(or more\s+)?years?\b.{0,60}\bexperience|"
    r"\byears?['\u2019]?\s+(of\s+)?(related\s+|progressive\w*\s+|relevant\s+)?experience|"
    r"\b(must|required to)\s+(have|hold|possess|be able|be eligible)\b|"
    r"\bvalid\b.{0,40}\b(licen[cs]e|certificate|certification|card|permit)\b|\bmandatory\b|"
    r"\bminimum\s+(of\s+)?(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b", re.I)
SKIP_LINE = re.compile(
    r"cover letter|\bresum[eé]\b|cannot measure or screen|minimum recruitment standards outline|"
    r"applications? will be|alignment to our|embracing a culture|talent sourced|may be considered for similar|"
    r"job description is provided|for further details on this position|^please (?:(?:also|clearly|briefly|kindly)\s+)*(outline|include|provide|indicate|summari[sz]e|describe|submit|attach)|"
    r"^in your (resume|cover letter|application)|^please click|thanks applicants|rests in the heart of|treaty six|the rates quoted|"
    r"^(hr technician|recruitment consultant)\s*:|^\$[\d,.]+|^\d{1,3}[a-z]?,\s*salary grade|"
    r"^(salary( range| grade)?|job level|opportunity concept level|number of openings.*|hours of work|posting date|closing date|union|department|classification title|recruitment consultant|"
    r"work locations?|ministry|scope|permanent/temporary[a-z/]*|up to:?\s*\d+)\s*(:|$)|^e\.g\.|^example:|^please (specify|state|list)|"
    r"responsibility of the candidate|will not be reimbursed", re.I)
ASSET_MARK = re.compile(r"\b(are|is|as)\s+(the\s+|an\s+)?assets?\b[^.]{0,40}:\s*$|\bassets?\b[:\s]*$|considered (as )?(an )?assets?\b.*:$|preference will be given|"
                        r"^(preferred|preferences?)\b.*:$|\bwould be (an )?assets?\b.*:$", re.I)
ESSENTIAL_MARK = re.compile(r"^(required|requirements?|minimum (recruitment )?(standards|requirements|qualifications))\s*:?$|"
                            r"following (experience|knowledge|skills?)[^:]* (is|are) required\s*:$", re.I)
DUTY_REQ = re.compile(r"^must\s+(have|be able|hold|possess)\b|\b(possesses?|holds?|maintains?)\s+(a\s+)?valid\b|\bvalid\b.{0,30}\b(licen[cs]e|certificate)\b", re.I)
INTRO_ESSENTIAL = re.compile(r"\b(must|required to|need to|will need to|should)\s+(have|possess|hold|meet|be able to)\b.*(:|following)\s*$|"
                             r"\b(requires?|required)\s*(to have)?\s*:\s*$|\bmust possess the following\b|"
                             # "Success in this role requires the following:" introduces a list; it is not itself a requirement
                             r"\brequires?\s+the\s+following\b[^.]{0,60}:\s*$", re.I)
INTRO_SKILL = re.compile(r"\b(will|should|must)\s+demonstrate\b[^.]*:?\s*$", re.I)
# Headings and lead-in lines the postings word in many ways. Matched on the heading key (lower case, punctuation removed).
ASSET_HEAD = re.compile(r"^(the following\b.*\bassets?\b.*|additional assets\b.*|assets and preferences\b.*|assets? (include|includes|are)\b.*)$")
ESS_HEAD = re.compile(r"^(the following\b.*\b(is|are) required|required (skills|experience|education|qualifications|knowledge)|"
                      r"minimum recruitment standards?|(the )?successful candidates? must also have|you must also have|"
                      r"candidates must also have)$")
COND_HEAD = re.compile(r"^((pre employment|other|additional|special|physical|job|working)( job| role)? requirements?( include| are)?|"
                       r"additional role and application requirements|(required )?travel( requirements?)?|other items may include|other considerations)$")
DROP_HEAD = re.compile(r"^(notes( cont d| continued)?|continued notes|for (any )?(post secondary education|employment experience)|instructions for your resume|how competencies will apply to this role|terms? of employment|additional position details|position information|recruitment process|other application information|application requirements|positions and locations|"
                       r"perks of living in .*|as part of the application process you are required to)$")
EQUIV_INTRO = re.compile(r"(considered on the basis of|that will be considered is as follows|considered as follows)\s*:?\s*$", re.I)
# Condition-sounding lines found in sections that are otherwise skipped (Notes, Work Environment, Job Information...).
COND_HARVEST = re.compile(r"criminal record|records check|\bcrc\b|security (screening|clearance|check)|vulnerable sector|"
                          r"reliability (status|clearance)|pre-?employment|must be able to|must (have|hold|maintain)\b|"
                          r"required to undergo|\bfitness test\b|canadian citizen|must be willing|willing to work|required to (participate|attend|complete)|must be available|available to work|travel requirement|requires? \d+% .{0,30}travel|\blift(ing)?\b.{0,20}\blbs?\b|\b\d+\s*lbs?\b|"
                          r"eligible to work in canada|valid (class|driver)|driver['\u2019]?s? licen[cs]e|"
                          r"overnight travel|travel (is )?required|required travel|work outdoors|on[- ]call|"
                          r"shift work|evenings? and weekends|\bweekends?\b.{0,30}\brequired\b", re.I)
APPLY_INSTRUCTION = re.compile(r"\b(in your (cover letter|resume|application)|cover letter)\b.*\b(summari[sz]e|outline|include|indicate|describe|address)\b[^.]*:\s*$", re.I)
LEVEL_LINE = re.compile(r"^[A-Z][\w&/ ]{2,40}?\s+(\d{1,2}|I{1,3}|IV|V)\s*[\u2013\u2014:-]\s+\S")
URL_TAIL = re.compile(r"\s*(?:for more information,?\s*)?(?:please\s+)?(?:visit|see)?\s*(?:https?://\S+|www\.\S+)\.?", re.I)
REQ_START = re.compile(r"^\W*(?:an?\s+|the\s+)?(?:minimum|university|college|post-?secondary|diploma|degree|bachelor|master|doctor|grade|"
                       r"completion|\d|one|two|three|four|five|six|seven|eight|nine|ten|[a-z]+-year|valid|current|certificate|"
                       r"licen[cs]e|experience|knowledge|ability|proficien|registration|registered|must)", re.I)
EDU_YEARS = re.compile(r"\b(bachelor|master['\u2019]?s|doctorate|ph\.?d|degree|diploma)\b|"
                       r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\+?\s*(\(\d+\)\s*)?years?\b.{0,60}\bexperience", re.I)
EQUIV_BODY = re.compile(r"\b(years?|education|experience)\b.*\b(for|per)\b.*\b(years?|education|experience)\b|(;|\bor)\s*$|"
                        r"equivalen|in lieu|one[- ]for[- ]one|\bcredit(ed)? (for|towards)|"
                        r"^an?\s+related\s+\S+[- ]year\s+(diploma|certificate|degree)", re.I)
# A sentence that itself says "this is preferred / an asset": it is never essential, wherever it sits in the posting.
ASSET_INLINE = re.compile(r"^(preference|priority)\s+(will|may|is|shall)\s+(be\s+)?given\b|\bwill be given (preference|priority)\b|"
                          r"\b(is|are|would be|will be)\s+(considered\s+)?(an?\s+|strong\s+)?(asset|assets|an advantage|preferred)\b|"
                          r"^preferred\b|\bconsidered (an? )?(strong )?assets?\b", re.I)
EQUIV_START = re.compile(r"^equivalenc(y|ies)\b", re.I)
EQUIV_INLINE = re.compile(r"equivalenc|in lieu of|on the basis of", re.I)
CLARIFY = re.compile(r"\b(may|might) (also )?be considered\b|\bmaybe considered\b", re.I)
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                "ten": 10, "twelve": 12, "fifteen": 15}
YEARS = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen)\s*(?:\(\d+\)\s*)?[- ]?"
                   r"(?:to\s+\d+\s+)?years?\b", re.I)
SPLITTERS = re.compile(r",?\s+(?:plus|supplemented by|and|combined with|with)\s+(?=(?:an?\s+|a\s+minimum\s+(?:of\s+)?|at\s+least\s+|minimum\s+(?:of\s+)?)?(?:\d+|one|two|three|four|five|six|"
                       r"seven|eight|nine|ten)\b[^,;]{0,15}\b(?:years?|months?)\b)", re.I)

DESIGNATION = re.compile(r"\bp\.?\s?eng\b|\bc\.?e\.?t\b|\bcpa\b|\bcma\b|\bcga\b|\bchrp\b|\bcphr\b|\bpmp\b|\bcissp\b|"
                         r"professional engineer|certified engineering technologist|professional designation|"
                         r"accounting designation|\bdesignation\b|registered (nurse|social worker|psychologist)|"
                         r"registration with|licensed (practical )?nurse|\bapega\b|\baset\b|bar admission|called to the bar", re.I)
DRIVER = re.compile(r"driver['’]?s?\s+licen[cs]e|driving licen[cs]e|class\s*[1-5]\b|valid driver", re.I)
LANGUAGE = re.compile(r"bilingual|\bfrench\b|second official language|fluen(t|cy)|\bfirst nations language|"
                      r"\b(spanish|punjabi|mandarin|cantonese|arabic|cree|tagalog|hindi|urdu)\b", re.I)
EDUCATION = re.compile(r"\b(degree|diploma|bachelor|master|doctorate|ph\.?d|certificate|certification program|"
                       r"university graduation|post-secondary|postsecondary|high school|graduation)\b", re.I)
# "Grade 12", "grade twelve (12)", "the twelfth (12th) school grade", "12th grade". Grade ranges ("ECS to Grade 12") are not
# education. GRADE12_REQ is the wording of a requirement to have completed it ("Completion of Grade 12", a line that starts with
# it, "Grade 12 diploma / or GED / or equivalent"), not a mention such as "teach Grade 12 Mathematics".
GRADE12 = re.compile(r"(?<!to )(?<!through )(?<!k-)(?<!k to )\bgrade\s*(?:12|twelve)\b(?:\s*\(\s*12\s*\))?|"
                     r"\b(?:twelfth|12th)\b(?:\s*\(\s*12(?:th)?\s*\))?\s+(?:school\s+)?grade\b", re.I)
_G12_THEN = (r"(?=\s*(?:$|[.,;:(]|\s+(?:or|and|with|including|plus|supplemented|complemented|is\s+required|required|minimum|"
             r"graduate|certificate|equivalent|level|[A-Z][a-z]+\s+\d{2})\b))")
_G12 = r"(?:" + GRADE12.pattern + r")"
GRADE12_REQ = re.compile(
    # a line that starts with it, when what follows reads like a requirement ("Grade 12 or GED", "Grade 12 Math 30-1", not
    # "Grade 12 teaching experience")
    r"^\W*(?:(?:education|requirements?|qualifications?)\s*:\s*)?" + _G12 + _G12_THEN +
    # "Completion of Grade 12", "Applicants must have Grade 12", "Graduation from Grade 12", "GED or Grade 12"
    # "complete" and "requires" only where the applicant is the subject ("must complete", a line that starts with it), not
    # "assist students to complete Grade 12"
    r"|(?:\b(?:completion\s+of|successful(?:ly)?\s+complet\w*(?:\s+of)?|minimum(?:\s+of)?|at\s+least|achievement\s+of|"
    r"graduation\s+from|have|has|possess|hold|holds|ged\s+or)|^\W*(?:completed?|requires?)|\b(?:must|will)\s+(?:have\s+)?completed?)"
    r"\s+(?:the\s+|a\s+|an\s+)?" + _G12 +
    # "Grade 12 diploma", "Grade 12 or equivalent" (not "Grade 12 diploma exams", "Grade 12 completion rates")
    r"|(?<!complete )(?<!completing )(?<!toward )(?<!towards )" + _G12 + r"\s+(?:diploma(?!\s+exam)|education|completion(?!\s+rates?)|graduation|or\s+(?:a\s+)?(?:ged|equivalent|high\s+school))\b",
    re.I)
SCREEN_ANY = re.compile(r"(security|reliability) clearance|canadian citizen|permanent resident|eligible to work in canada|"
                        r"criminal record|records check|\bcrc\b|security (screening|clearance|check)|reliability status|"
                        r"vulnerable sector|written assignment|\bapplicants? may be tested\b|\btested\b", re.I)
CONDITION_ONLY = re.compile(r"allerg|lifting|\blbs\b|standing|walking|exposure|availab|evenings|weekends|\bshifts?\b|"
                            r"travel|own transportation|physical|hybrid|personal protective|\bppe\b|"
                            r"compliance with (corporate|the city)", re.I)


@dataclass
class Requirement:
    kind: str                 # essential | asset | skill | condition
    text: str                 # the part being checked
    source: str               # the exact posting line
    type: str                 # education | years | designation | licence | language | screening | experience
    years: int = 0
    topic: str = ""           # for 'years': what the years must be in
    flags: list = field(default_factory=list)
    notes: list = field(default_factory=list)       # clarifying lines that follow it in the posting
    section: str = ""         # the heading it was found under, as the posting words it
    unlabelled: bool = False  # found by its wording, not under a recognised heading: needs a human look


@dataclass
class Extracted:
    found: bool = False
    requirements: list = field(default_factory=list)
    equivalency: list = field(default_factory=list)      # exact clauses the posting gives
    notes: list = field(default_factory=list)
    review: list = field(default_factory=list)       # (code, plain-language reason): any entry means "needs manual review"
    headings: list = field(default_factory=list)     # short heading-like lines seen (for coverage audits)
    orphans: list = field(default_factory=list)      # requirement-sounding lines outside any recognised section

    @property
    def essential(self):
        return [r for r in self.requirements if r.kind == "essential"]

    @property
    def equivalency_allowed(self):
        return bool(self.equivalency)


def _num(s):
    s = s.lower()
    return int(s) if s.isdigit() else NUMBER_WORDS.get(s, 0)


def classify(text: str, kind: str):
    if DESIGNATION.search(text):
        return "designation"
    if DRIVER.search(text):
        return "licence"
    if re.search(r"\b(security|first aid|cpr|whmis|licen[cs]e|licen[cs]ed|certified|certification)\b", text, re.I) \
            and not re.search(r"\b(degree|diploma|certificate program|graduation)\b", text, re.I) \
            and re.search(r"\b(valid|current|hold|holds|possess|licen[cs]e|licen[cs]ed|certified|certification)\b", text, re.I) \
            and not re.search(r"\byears?\b", text, re.I):
        return "licence"
    if SCREEN_ANY.search(text) or (kind == "condition" and CONDITION_ONLY.search(text)):
        if not re.search(r"\b(degree|diploma)\b", text, re.I):
            return "screening"
    if re.match(r"^\W*(?:a\s+)?(?:minimum\s+(?:of\s+)?|at\s+least\s+)?" + YEARS.pattern + r"[^.;(]{0,60}?\bexperience", text, re.I):
        return "years"                    # "5 years related experience (only for those who completed the certificate)": the years
    edu_text = re.sub(r"\([^)]*\)", " ", text)                      # an aside in brackets does not decide what the line is
    edu_text = re.sub(r"\b(?:an?\s+)?(?:high|great|considerable|significant)?\s*degree of\b", " ", edu_text, flags=re.I)   # "a high degree of professionalism"
    if (EDUCATION.search(edu_text) or GRADE12_REQ.search(text)) and not re.match(r"^(demonstrated|proven|experience|knowledge)", text, re.I):
        return "education"
    if YEARS.search(text):
        return "years"
    if LANGUAGE.search(text):
        return "language"
    return "experience"


LOWER_ROUTE = re.compile(r",?\s+or\s+(?=(?:an?\s+)?(?:\S+\s+){0,2}(?:degree|diploma|certificate|high school|grade)\b)", re.I)


def lower_routes(line: str) -> list:
    """'4 years of related experience or a related degree and 2 years of related experience': two whole routes."""
    bits = [x.strip(" -;,.") for x in LOWER_ROUTE.split(line) if x and x.strip(" -;,.")]
    exp = lambda b: re.search(YEARS.pattern + r"[^.;]{0,60}?\bexperience", b, re.I)     # years OF EXPERIENCE, not a "two-year diploma"
    return bits if len(bits) == 2 and exp(bits[0]) and exp(bits[1]) else []


def _split(line: str) -> list:
    """'degree ..., plus 2 years ...' -> two parts. Also drops a trailing '; or equivalent as described below'."""
    line = re.sub(r";?\s*or equivalent as described below\.?", "", line, flags=re.I).strip()
    if re.search(r"\S.*?(?:-\s*OR\s*-|\bOR\b)", line) or lower_routes(line):
        return [line.strip(" ;.,")]                 # whole alternative routes ("A plus 2 years OR B plus 4 years"): judged route by route
    parts = SPLITTERS.split(line, maxsplit=1)
    return [p.strip(" ;.,") for p in parts if p.strip(" ;.,")]


PDF_SPLITS = [(re.compile(r"\bdi ploma\b", re.I), "diploma"), (re.compile(r"\bW orking\b"), "Working"),
              (re.compile(r"\bA ll\b"), "All"), (re.compile(r"\bcer tificat", re.I), "certificat"),
              (re.compile(r"\bdeg ree\b", re.I), "degree")]


def repair_split_words(text: str) -> str:
    """PDF text sometimes breaks a word after its first letters ('di ploma'). Fixed only for a short known list,
    and only in the copy that is compared; the requirement's `source` keeps the posting's exact line."""
    for rx, fix in PDF_SPLITS:
        text = rx.sub(fix, text)
    return text


# ------------------------------------------------------------------ paragraphs
# A posting may write its qualifications as a paragraph. Each sentence is a separate requirement (a degree sentence must never
# answer for the experience sentences around it). A sentence that does not read as a requirement is kept as a note on the
# requirement next to it; a paragraph with no requirement-like sentence at all is kept whole and sent to manual review.
REQ_SIGNAL = re.compile(r"\b(experience|experienced|knowledge|understanding|ability|abilities|able to|skills?|degree|diploma|"
                        r"bachelor|master|doctorate|graduat|certificat|licen[cs]|years?|required|requires?|must|demonstrat|"
                        r"proficien|familiar|background|bring|training|education|designation|registration|registered|eligib|"
                        r"clearance|screening|check|competen|fluen|language|valid|expertise|capacity|record of|"
                        r"enrolled|completion|qualif)\w*", re.I)
_ABBR = {"e.g", "i.e", "etc", "vs", "approx", "incl", "no", "st", "dr", "mr", "ms", "mrs", "jr", "sr", "inc", "ltd", "dept",
         "govt", "min", "max", "ft", "pt", "hrs", "yrs", "a.m", "p.m"}


def sentences(text: str) -> list:
    """Split a posting line into sentences. Abbreviations ("e.g.", "P.Eng.", "LL.B.", "Ph.D.") do not end a sentence."""
    out, start = [], 0
    for m in re.finditer(r"[.!?](?=\s+[\"\u201c(]?[A-Z0-9])", text or ""):
        before = text[start: m.start()]
        tok = re.search(r"(\S+)$", before)
        word = (tok.group(1) if tok else "").lstrip("(\"\u201c").lower()
        if word in _ABBR or re.fullmatch(r"(?:[a-z]{1,3}\.)+[a-z]{1,4}", word) or len(word) <= 1:
            continue
        piece = text[start: m.end()].strip()
        if piece:
            out.append(piece)
        start = m.end()
    tail = (text or "")[start:].strip()
    if tail:
        out.append(tail)
    return out or ([text] if text else [])


INTRO_LINE = re.compile(r"^(?:additionally,?\s+)?(?:the\s+(?:position|role)\s+requires|the following|any combination|as the ideal|"
                        r"for example|knowledge of the following)\b", re.I)


# "asset" in its preference sense ("is an asset", "considered assets", "Assets:"), not a noun such as "asset management"
ORPHAN_ASSET = re.compile(r"\b(?:an?|definite|strong|considered|as|are|be|is)\s+(?:an?\s+)?(?:definite\s+|strong\s+)?assets?\b|"
                          r"\bassets?\s*:|\b(?:preferred|an advantage|desirable|nice to have)\b", re.I)


def _orphan_groups(line: str) -> list:
    """[(kind, text)] for a requirement-sounding line found outside any section. Normally one group, with the kind of the
    whole line, exactly as before. Only when its sentences (or the two halves of 'X is required; Y is an asset') disagree is
    the line cut where the kind changes."""
    units = []
    for sent in sentences(line):
        parts = [p.strip() for p in re.split(r";\s+", sent) if p.strip()]
        units += parts if len(parts) > 1 and len({bool(ORPHAN_ASSET.search(p)) for p in parts}) > 1 else [sent]
    kinds = [("asset" if ORPHAN_ASSET.search(u) else "essential", u) for u in units]
    if len({k for k, _ in kinds}) <= 1:
        return [("asset" if ORPHAN_ASSET.search(line) else "essential", line)]
    groups = []
    for k, u in kinds:
        if groups and groups[-1][0] == k:
            groups[-1][1].append(u)
        else:
            groups.append((k, [u]))
    return [(k, " ".join(us)) for k, us in groups]


def _emit(out, kind, raw, section, split_years=True, unlabelled=False):
    """Make the requirements of one posting line: one per sentence (and per 'degree plus N years' half)."""
    sents = sentences(raw)
    para = len(sents) > 1
    made, pending, pending_flags = [], [], []
    if para and not any(REQ_SIGNAL.search(x) and not CLARIFY.search(x) and not EQUIV_INLINE.search(x) for x in sents):
        r = _make(kind, raw, raw, section)
        r.type = "unread"
        r.flags.append("from_paragraph")
        r.unlabelled = unlabelled
        out.requirements.append(r)
        return [r]
    for sent in sents:
        if para and (not REQ_SIGNAL.search(sent) or CLARIFY.search(sent) or EQUIV_INLINE.search(sent)):
            (made[-1].notes if made else pending).append(sent)        # explains the sentence before it
            if not (CLARIFY.search(sent) or EQUIV_INLINE.search(sent)):
                (made[-1].flags if made else pending_flags).append("unchecked_sentence")
            continue
        if para and kind == "condition" and made and classify(sent, kind) == made[-1].type:
            made[-1].notes.append(sent)             # "Clearances are renewed every 5 years" explains the clearance above
            continue
        for piece in (_split(sent) if split_years and (kind == "essential" or SPLITTERS.search(sent)) else [sent]):
            r = _make(kind, piece, raw, section)
            r.unlabelled = unlabelled
            if para:
                r.flags.append("from_paragraph")
            if pending:
                r.notes += pending
                r.flags += pending_flags
                pending, pending_flags = [], []
            made.append(r)
    out.requirements.extend(made)
    return made


ROUTE_END = re.compile(r"(?:;\s*or|[;,]?\s*(?:-\s*)?\bOR\b\s*(?:-\s*)?)\.?$")      # "...; or" / "... OR" / "- OR -" at the end of a line
ROUTE_START = re.compile(r"^\s*(?:-\s*)?\bOR\b\s*(?:-\s*)?")


def _merge_routes(reqs: list) -> list:
    """Lines joined by a capital OR ("Master of Social Work and 3 years; OR" / "Related degree with 4 years; OR" / ...) are
    alternative routes to ONE requirement, not several requirements that all apply. They are joined into one line, which the
    matcher then checks route by route."""
    groups = []
    for r in reqs:
        if groups and groups[-1][0] == r.source and groups[-1][1][0].kind == r.kind:
            groups[-1][1].append(r)
        else:
            groups.append((r.source, [r]))
    route_like = lambda src: bool(EDUCATION.search(src) or YEARS.search(src) or re.fullmatch(r"\W*OR\W*", src))
    out, i = [], 0
    while i < len(groups):
        chain = [groups[i]]
        while i + 1 < len(groups) and groups[i + 1][1][0].kind == chain[0][1][0].kind and route_like(groups[i + 1][0]) \
                and route_like(chain[-1][0]) and (ROUTE_END.search(chain[-1][0]) or ROUTE_START.match(groups[i + 1][0])):
            i += 1
            chain.append(groups[i])
        # A route line can carry a sentence that is not part of the route ("Degree and 4 years of experience. Formal
        # certification is desirable."). Only the route sentences go into the joined line; the others are kept as their own
        # requirements, once each even when every route repeats them, and as assets when they say so ("desirable").
        bodies, extra = [], []
        for src, _ in chain:
            sents = sentences(ROUTE_START.sub("", ROUTE_END.sub("", src)).strip(" ;,"))
            route = [s for s in sents if route_like(s)] or sents
            # A route that is itself two sentences ("Diploma and 4 years of experience. Must include 2 years of leading
            # people") stays one route, joined with "; " so the joined line is still one sentence.
            bodies.append("; ".join(re.sub(r"\.$", "", x.strip()) if len(route) > 1 else x for x in route).strip(" ;,."))
            extra += [s for s in sents if s not in route and s not in extra]
        bodies = [b for b in bodies if b]
        if len(chain) > 1 and len(bodies) >= 2:
            first = chain[0][1][0]
            source = " ".join(src for src, _ in chain)
            r = _make(first.kind, " OR ".join(bodies), source, first.section)
            r.flags.append("routes_joined")
            out.append(r)
            for s in extra:
                out.append(_make("asset" if ORPHAN_ASSET.search(s) else first.kind, s, source, first.section))
        else:
            out.extend(chain[0][1] if len(chain) == 1 else [x for _, rs in chain for x in rs])
        i += 1
    return out


def _make(kind, piece, source, section=""):
    piece = repair_split_words(piece)
    t = classify(piece, kind)
    r = Requirement(kind=kind, text=piece, source=source, type=t, section=section)
    m = YEARS.search(piece)
    if m and t in ("years", "experience", "education"):
        r.years = _num(m.group(1))
        r.topic = re.sub(r"^(of|in)\s+", "", piece[m.end():].strip(), flags=re.I)
    if re.search(r"\bplus\b", source, re.I) and t == "education" and re.search(r"or equivalent", source, re.I):
        r.flags.append("or_equivalent_mentioned")
    return r


REVIEW_TEXT = {
    "no_text": "No posting text was read, so no requirement could be checked.",
    "no_qualification_heading": "No qualifications / requirements / assets heading was recognised in this posting.",
    "zero_essential": "A qualifications section was found but no essential requirement could be read from it.",
    "unlabelled_requirements": "Requirement-sounding lines were found outside any recognised section, so the list may be incomplete.",
    "multiple_levels": "This posting lists several job levels with different requirements; check the level you would apply for.",
    "matching_error": "A requirement could not be compared automatically.",
}


def _rkey(line: str) -> str:
    """Heading key that also reads '&' as 'and' and 'REQUIREMENT(S)' as 'requirements'."""
    return _key(re.sub(r"\(s\)", "s", line.replace("&", " and "), flags=re.I))


# Headings that END a requirements section. "duties" lists describe the work; they are not qualifications.
# "selection process" describes how the employer tests applicants (written test, interview weights): not a requirement.
END_HEADINGS = {
    "essential duties": "duties", "duties": "duties", "major duties": "duties", "duties and responsibilities": "duties",
    "essential duties and responsibilities": "duties", "the responsibilities of this role include": "duties",
    "key responsibilities include": "duties", "responsibilities include": "duties",
    "selection process": "drop", "general": "drop", "application process": "drop", "how to apply": "drop",
}


def _is_caps_heading(raw: str) -> bool:
    letters = [c for c in raw if c.isalpha()]
    return (len(letters) >= 4 and all(c.isupper() for c in letters) and len(raw) <= 60
            and not raw.endswith((".", ",", ";")) and len(raw.split()) <= 8 and ":" not in raw[:-1])


def _is_head_like(raw: str, key_of) -> bool:
    k = key_of(raw)
    return (len(raw) <= 70 and (k in START or k in END_HEADINGS or bool(_heading(raw)) or _is_caps_heading(raw)
                                or (raw.endswith(":") and len(raw.split()) <= 8)))


def logical_lines(text: str) -> list:
    """Rejoins lines that a PDF or e-mail wrapped in the middle of a sentence ('...in a fast-' / 'paced team').
    A line starts a new item when it is blank, bulleted, a heading, or starts a new sentence after a finished one.
    Without this a wrapped fragment such as 'required.' on its own line reads as a heading."""
    out = []
    prev_raw = ""
    raw_lines = [l.strip() for l in text.splitlines() if l.strip()]
    # A PDF that was hard-wrapped at a fixed width has many lines of almost the same length and none much longer.
    # Only then is "this line is nearly full width and has no full stop" evidence that the sentence continues.
    hard = bool(raw_lines) and max(len(l) for l in raw_lines) <= 105 and sum(1 for l in raw_lines if 80 <= len(l) <= 105) >= 5
    for line in text.splitlines():
        t = line.strip()
        if not t:
            out.append("")
            prev_raw = ""
            continue
        join = False
        if out and out[-1] and prev_raw and not BULLET.match(t) \
                and (t[0].islower() or not _is_head_like(t, _rkey)):
            p = out[-1]
            ended = p.endswith((".", ":", ";", "!", "?"))
            if BULLET.match(p) and hard:          # a bulleted item that the PDF wrapped onto the next line
                join = (t[0].islower() and not ended) or p.endswith(("-", "/", "(")) \
                    or bool(re.search(r"\b(and|or|of|to|the|a|in|with)$", p)) \
                    or (len(prev_raw) >= 75 and not ended)
            elif BULLET.match(p):
                join = t[0].islower() and not ended
            else:                        # plain lines are separate items unless clearly cut mid-sentence
                join = t[0].islower() and len(prev_raw) >= 75 and not ended
        if join:
            sep = "" if out[-1].endswith("-") and not out[-1].endswith(" -") else " "
            out[-1] = out[-1] + sep + t
        else:
            out.append(t)
        prev_raw = t
    return out


def _looks_like_heading(raw: str) -> bool:
    return len(raw) <= 60 and not raw.endswith((".", ",", ";")) and len(raw.split()) <= 7 and raw[:1].isalpha()


def extract_requirements(text) -> Extracted:
    out = Extracted()
    if not text or not text.strip():
        out.review.append(("no_text", REVIEW_TEXT["no_text"]))
        return out
    region = None            # essential | asset | skill | condition | None
    kind = None
    section = ""
    dropped = False          # inside a heading such as "How to apply" / "Notes" / "Work environment"
    in_equiv = False
    skip_list = False
    drop_name = ""
    seen_heading = False
    for raw in (BULLET.sub("", l.strip()) for l in logical_lines(text)):
        raw = raw.strip()
        if not raw:
            continue
        if URL_TAIL.search(raw):       # 'For more information, visit www.example.ca' must not delete the requirement before it
            cleaned = URL_TAIL.sub("", raw).strip(" ,;")
            if len(cleaned) >= 20 and (SIGNAL.search(cleaned) or DESIGNATION.search(cleaned) or REQ_START.match(cleaned)):
                raw = cleaned
        key = _rkey(raw)
        if _looks_like_heading(raw) or raw.endswith(":") and len(raw) <= 70:
            out.headings.append(raw.rstrip(":"))
        # --- section headings
        if len(raw) <= 70:
            if key in START:
                region = kind = START[key]
                skip_list = False
                section, in_equiv, dropped = raw.rstrip(":"), False, False
                seen_heading = seen_heading or region in ("essential", "asset")
                continue
            end = END_HEADINGS.get(key)
            if end or (_is_caps_heading(raw) and key not in ("required", "preferred")):
                region = kind = None
                in_equiv, dropped = False, (end is not None)
                drop_name = raw.rstrip(":") if end == "drop" else ("duties" if end else "")
                continue
            h = _heading(raw)
            if h:                      # any other recognised heading (duties, notes, work environment...) ends it
                region = kind = None
                in_equiv, dropped = False, (h == "drop")
                drop_name = raw.rstrip(":") if h == "drop" else ""
                continue
        # --- lead-in lines worded in many ways ("The following experience is considered as assets", "Terms of employment")
        if len(raw) <= 120 and not raw.endswith((".", ";", ",")) and key not in START:
            act = ("asset" if ASSET_HEAD.match(key) else "essential" if ESS_HEAD.match(key) else
                   "condition" if COND_HEAD.match(key) else "drop" if DROP_HEAD.match(key) else None)
            if act == "drop":
                region = kind = None
                in_equiv, dropped, drop_name = False, True, raw.rstrip(":")
                continue
            if act:
                region = kind = act
                skip_list = False
                section, in_equiv, dropped = raw.rstrip(":"), False, False
                seen_heading = seen_heading or act in ("essential", "asset")
                continue
            if EQUIV_INTRO.search(raw) and region is not None:
                in_equiv = True
                out.equivalency.append(raw)
                continue
        # --- "To be successful, the candidate must possess the following:" opens a requirements list
        if len(raw) <= 200 and (raw.endswith(":") or not raw.endswith((".", ";", ","))) and key not in START:
            if (INTRO_ESSENTIAL.search(raw) or INTRO_SKILL.search(raw)) and re.search(r"competenc", raw, re.I):
                region, kind, dropped, in_equiv = None, None, True, False
                drop_name = "competencies"
                continue
            if INTRO_ESSENTIAL.search(raw):
                region = kind = ("condition" if region == "condition" or re.search(r"prior to|before (hire|you start|starting)|documents", raw, re.I)
                                 else "essential")
                section, in_equiv, dropped = raw.rstrip(":"), False, False
                seen_heading = True
                continue
            if INTRO_SKILL.search(raw) and re.search(r"competenc", raw, re.I):
                region, kind, dropped, in_equiv = None, None, True, False
                continue
            if INTRO_SKILL.search(raw):
                region = kind = "skill"
                section, in_equiv, dropped = raw.rstrip(":"), False, False
                continue
        # --- "Education: Bachelor's degree ..." on one line
        m = LABELLED.match(raw)
        if m and not (BOILERPLATE_LINE.search(raw) or SKIP_LINE.search(raw)):
            lab = _rkey(m.group("label"))
            lab_kind = START.get(lab) or ("asset" if lab.startswith(("asset", "prefer", "desir")) else "essential")
            region, kind, section, in_equiv, dropped = lab_kind, lab_kind, m.group("label").strip(), False, False
            seen_heading = True
            raw = m.group("rest").strip()
        if region is None:
            if dropped and drop_name == "duties":
                if DUTY_REQ.search(raw):
                    out.notes.append("Stated under duties, not counted as a requirement: " + raw)
            elif dropped and drop_name not in ("duties", "competencies") and "competenc" not in drop_name.lower() \
                    and EDU_YEARS.search(raw) and len(raw) <= 600 and not (BOILERPLATE_LINE.search(raw) or SKIP_LINE.search(raw)):
                out.orphans.append(raw)       # an education / experience line inside a skipped section: a human must look
            elif dropped and "competenc" not in drop_name.lower() and COND_HARVEST.search(raw) and len(raw) <= 700 \
                    and not (BOILERPLATE_LINE.search(raw) or SKIP_LINE.search(raw)):
                for piece in re.split(r"(?<=[.;])\s+(?=[A-Z])", raw):
                    if COND_HARVEST.search(piece) and not (SKIP_LINE.search(piece) or BOILERPLATE_LINE.search(piece)):
                        out.requirements.append(_make("condition", piece.strip(), raw,
                                                      "%s (condition stated here)" % (drop_name or "skipped section")))
            if not dropped and SIGNAL.search(raw) and not (BOILERPLATE_LINE.search(raw) or SKIP_LINE.search(raw)) \
                    and len(raw) <= 600:
                out.orphans.append(raw)
            continue
        # --- markers inside the section
        if skip_list:
            if len(raw) < 200 and not (ASSET_MARK.search(raw) or ESSENTIAL_MARK.search(raw) or EQUIV_START.match(raw)):
                continue
            skip_list = False
        if APPLY_INSTRUCTION.search(raw):          # 'In your cover letter, please summarize your:' + its short list
            skip_list = True
            continue
        if BOILERPLATE_LINE.search(raw) or SKIP_LINE.search(raw):
            continue
        if re.match(r"^note\s*[:\-\u2013]\s*\S", raw, re.I) and not EQUIV_INLINE.search(raw):       # 'Note - if missing certifications...' explains the item above
            (out.requirements[-1].notes if out.requirements else out.notes).append(raw)
            continue
        if EQUIV_START.match(raw):
            in_equiv = True
            rest = raw.split(":", 1)[1].strip() if ":" in raw else raw      # 'Equivalencies considered based on ...'
            if rest and not rest.lower().startswith(("directly related", "related")) :
                out.equivalency.append(rest)
            elif rest:
                out.equivalency.append(raw)
            continue
        if ESSENTIAL_MARK.search(raw) and len(raw) < 90:
            kind, in_equiv = "essential" if region != "condition" else "condition", False
            continue
        if ASSET_MARK.search(raw) and (raw.endswith(":") or len(raw) < 40):
            kind, in_equiv = "asset", False
            continue
        if in_equiv and EQUIV_BODY.search(raw):
            out.equivalency.append(raw)
            continue
        in_equiv = False             # a line that is not part of the equivalency list is read as a normal requirement
        if EQUIV_INLINE.search(raw) and len(raw) < 200:
            sents = [x.strip() for x in re.split(r"(?<=[.;])\s+", raw) if x.strip()]
            eq = [x for x in sents if EQUIV_INLINE.search(x)]
            rest = [x for x in sents if not EQUIV_INLINE.search(x)]
            pure = re.match(r"^(equivalen|an equivalent|equivalent)", raw, re.I) or not (YEARS.search(raw) or EDUCATION.search(raw))
            req_like = bool(REQ_START.match(raw) and (YEARS.search(raw) or EDUCATION.search(raw)))
            if rest and any(REQ_START.match(x) for x in rest):   # 'Two-year diploma plus 2 years. Equivalencies may be considered.'
                out.equivalency.extend(eq)
                raw = " ".join(rest)
            elif pure or not req_like:
                out.equivalency.append(raw)
                continue
            else:                          # one sentence that states the requirement and its own 'in lieu of'
                out.equivalency.append(raw)
        if CLARIFY.search(raw) and len(raw) < 120 and out.requirements:
            out.requirements[-1].notes.append(raw)
            continue
        if region == "skill" and kind == "skill":
            for r in _emit(out, "skill", raw, section, split_years=False):
                if r.type != "unread":
                    r.type = "experience"        # skills named for success are explored at interview, compared by their words
            continue
        if region == "condition" and kind == "condition":
            _emit(out, "condition", raw, section, split_years=False)
            continue
        # essential / asset lines (Edmonton "Assets:" line sets kind = asset until another marker)
        cur = kind or region
        if raw.rstrip().endswith(":") and not re.search(r":\s*\S", raw.rstrip()[:-1]) and \
                (len(raw.split()) <= 4 or INTRO_LINE.match(raw)) and not (EDUCATION.search(raw) or YEARS.search(raw)):
            # "Related experience:" / "The following knowledge and experience is preferred:" introduces a list; it is not itself
            # something to check. A preference intro makes the list that follows assets.
            out.notes.append(raw)
            pref = re.search(r"\bprefer|\bpreference\b|\basset", raw, re.I)
            req = re.search(r"\brequire|\bmust\b|\bminimum\b", raw, re.I)
            if pref and not req:                     # "Assets and Requirements:" is mixed: the kind is left as it was
                kind = "asset"
            elif req and not pref:
                kind = "essential" if region != "condition" else "condition"
            continue
        if cur == "essential" and ASSET_INLINE.search(raw):
            # 'Some high school. A diploma is an asset but not required.' / 'Preference will be given to candidates with ...'
            sents = sentences(raw)
            for sent in sents:
                k2 = "asset" if ASSET_INLINE.search(sent) else "essential"
                for piece in _split(sent):
                    r = _make(k2, piece, raw, section)
                    if len(sents) > 1:
                        r.flags.append("from_paragraph")
                    out.requirements.append(r)
            continue
        _emit(out, cur, raw, section, split_years=(cur in ("essential", "asset")))

    # --- requirement-sounding lines outside any recognised section: shown, flagged, never trusted
    for line in out.orphans:
        groups = _orphan_groups(line)
        if len(groups) == 1:
            _emit(out, groups[0][0], line, "(not under a recognised heading)", split_years=True, unlabelled=True)
            continue
        # a paragraph that mixes requirements with an asset ("... 10 years of experience. A degree is required; a graduate
        # degree is an asset."): each part keeps its own kind, so the asset wording does not turn the requirements into assets
        for k, text in groups:
            for r in _emit(out, k, text, "(not under a recognised heading)", split_years=True, unlabelled=True):
                r.source = line
                if "from_paragraph" not in r.flags:
                    r.flags.append("from_paragraph")

    out.requirements = _merge_routes(out.requirements)
    n_ess = len([r for r in out.requirements if r.kind == "essential" and not r.unlabelled])
    out.found = n_ess >= 1
    if not seen_heading:
        out.review.append(("no_qualification_heading", REVIEW_TEXT["no_qualification_heading"]))
    elif n_ess == 0:
        out.review.append(("zero_essential", REVIEW_TEXT["zero_essential"]))
    levels = list({r.source for r in out.requirements if r.kind == "essential" and LEVEL_LINE.match(r.source)})   # one line = one level
    level_blocks = len(re.findall(r"^\s*(?:job |opportunity |concept )*level\s*:", text, re.I | re.M))
    if len(levels) >= 2 or level_blocks >= 2:
        out.review.append(("multiple_levels", REVIEW_TEXT["multiple_levels"]))
    if out.orphans:
        out.review.append(("unlabelled_requirements", REVIEW_TEXT["unlabelled_requirements"]))
    if not out.found:
        out.notes.append("No essential requirement could be read from this posting's text.")
    return out
