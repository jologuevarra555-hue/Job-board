"""Finding the employers that are not collected yet: pipeline/new_sites.py, scripts/look_up.py and scripts/add_found.py."""
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from pipeline import failures, new_sites, own_scraper
from pipeline.fetch import Fetched, FetchError
from pipeline.run import RunResult, run_source
from scripts import add_found, find_sites, look_up

TEXT = "<p>You support people in our community with care and respect. " + "The work is varied and the team is small. " * 12 + "Pay: $25 an hour.</p>"
CAREERS = f"""<html><body><header><a href="/">Home</a></header><main><h1>Careers</h1>
<h3>Support Worker</h3>{TEXT}<h3>Office Administrator</h3>{TEXT}</main>
<footer>12 Main Street Hamilton, ON L8P 1A1</footer></body></html>"""


def pages(**site):
    """fetch() for a small pretend internet: {address: HTML}."""
    def fetch(url, **_):
        for address, html in site["site"].items():
            if url.rstrip("/") == address.rstrip("/"):
                return Fetched(url, url, 200, "text/html", html.encode(), "x", "2026-12-30T00:00:00+00:00")
        raise FetchError(f"{url}: HTTP 404", status=404)
    return fetch


def project(lists, sources=(), known=None):
    root = Path(tempfile.mkdtemp())
    (root / "discover").mkdir()
    (root / "sources.json").write_text(json.dumps({"sources": list(sources)}))
    for name, entries in lists.items():
        (root / "discover" / name).write_text(json.dumps({"candidates": entries}))
    if known:
        (root / "discover" / "known_careers_pages.json").write_text(json.dumps(known))
    return root


class Systems(unittest.TestCase):
    def test_an_address_gives_the_settings_its_reader_needs(self):
        def one(text):
            return new_sites.systems([text])[0]
        w = one('<a href="https://acme.wd3.myworkdayjobs.com/en-US/Acme_Careers/job/x">Jobs</a>')
        self.assertEqual((w["adapter"], w["host"], w["tenant"], w["site"]), ("workday", "acme.wd3.myworkdayjobs.com", "acme", "Acme_Careers"))
        a = one('href="https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid=e2b4f25a-a77b-4b3d-9657-b97ec357ea04&amp;ccId=9200755402093_2&amp;lang=en_CA"')
        self.assertEqual((a["cid"], a["ccId"]), ("e2b4f25a-a77b-4b3d-9657-b97ec357ea04", "9200755402093_2"))
        self.assertEqual(one("https://us61.dayforcehcm.com/CandidatePortal/en-US/acme")["url"], "https://jobs.dayforcehcm.com/en-US/acme/CANDIDATEPORTAL/jobs")
        self.assertEqual(one('src="https:\\/\\/acme.bamboohr.com\\/js\\/embed.js"')["url"], "https://acme.bamboohr.com/careers")
        self.assertEqual(one("collageEmbed('acme')")["job_path"], r"^/jobs/acme/\d+/?$")
        self.assertEqual(new_sites.systems(["https://www.bamboohr.com/careers https://app.bamboohr.com/x"]), [])

    def test_a_page_with_many_boards_lists_other_peoples_jobs(self):
        self.assertEqual(new_sites.systems([" ".join(f"https://org{n}.bamboohr.com/careers" for n in range(5))]), [])

    def test_a_board_with_a_strange_name_is_for_a_person(self):
        board = {"adapter": "bamboohr", "url": "https://hopehouse.bamboohr.com/careers"}
        self.assertTrue(new_sites.belongs(board, "Hope House Society", "hopehousebc.ca"))
        self.assertTrue(new_sites.belongs({**board, "url": "https://hhs.bamboohr.com/careers"}, "Hope House Society", "hope.ca"))
        self.assertFalse(new_sites.belongs({**board, "url": "https://othergroup.bamboohr.com/careers"}, "Hope House Society", "hope.ca"))


class OwnPages(unittest.TestCase):
    def test_jobs_under_headings(self):
        got = new_sites.own_page_settings(CAREERS, "https://hall.example/careers", "hall.example")
        self.assertEqual((got[0]["adapter"], got[0]["heading_selector"]), ("one_page", "h3"))

    def test_a_page_per_job(self):
        html = '<main><a href="/careers/support-worker">Support Worker</a><a href="/careers/cook">Cook</a><a href="/careers/board-member">Board Member</a></main>'
        got = new_sites.own_page_settings(html, "https://hall.example/careers", "hall.example")[0]
        self.assertEqual((got["adapter"], got["job_path"]), ("own_pages", "^/careers/[^/]+/?$"))
        self.assertRegex("Board Member", f"(?i){got['skip_titles']}")

    def test_the_people_and_the_news_are_not_jobs(self):
        html = '<main><a href="/about/leadership/executive-director">Jane, Executive Director</a><a href="/news/2026/manager">New manager</a></main>'
        self.assertEqual(new_sites.own_page_settings(html, "https://hall.example/careers", "hall.example"), [])

    def test_one_posting_is_not_the_careers_page(self):
        self.assertEqual(new_sites.own_page_settings(CAREERS, "https://hall.example/careers/support-worker", "hall.example"), [])

    def test_only_the_employers_own_https_site(self):
        self.assertEqual(new_sites.own_page_settings(CAREERS, "https://other.example/careers", "hall.example"), [])
        self.assertEqual(new_sites.own_page_settings(CAREERS, "http://hall.example/careers", "hall.example"), [])

    def test_titles(self):
        for t in ("Mécanicien(ne) d'entretien", "Director of Policy", "Conducteur.trice de camion", "Registered Nurse - Casual", "Snow Groomer", "President and CEO", "Head Chef",
                  "Team Manager (Coteau-du-Lac) | C.A.T. Inc", "Estimateur", "Junior Analyst (Corporate Finance)", "PLOMBIER COMPAGNON",
                  "Senior Geologist", "1st Mate", "Hydraulicien"):
            self.assertTrue(new_sites.like_a_job(t), t)
        for t in ("Our Team", "Why work with a leader?", "Volunteer Driver", "Board Member", "How to apply", "Privacy Policy", "", "Head's Message", "Head office",
                  "Debra C. Vice President of Operations", "—Macey S., Community Manager", "We are innovators, leaders", "Pay Transparency", "Faculty",
                  "Let's engineer the future. Together.", "Amazon Warehouse Hiring Process", "Student Life at Elmwood"):
            self.assertFalse(new_sites.like_a_job(t), t)

    def test_gem_only_its_public_job_pages(self):
        got = new_sites.systems(['<a href="https://jobs.gem.com/index-exchange">Jobs</a>'])
        self.assertEqual([(s["platform"], s["board"], s["url"]) for s in got], [("gem", "index-exchange", "https://jobs.gem.com/index-exchange")])
        self.assertIn("jobs.gem.com", new_sites.HIRING_SYSTEMS)
        self.assertNotIn("gem.com", new_sites.HIRING_SYSTEMS)

    def test_icims_older_successfactors_and_digital_recruiters(self):
        got = new_sites.systems(['<a href="https://careers-peelregion.icims.com/jobs/intro?hashed=1">Jobs</a><script src="https://cdn02.icims.com/x.js"></script>'])
        self.assertEqual([(s["adapter"], s["list_url"]) for s in got], [("paged_jobs", "https://careers-peelregion.icims.com/jobs/search?pr={page}&in_iframe=1")])
        got = new_sites.systems(["https://career17.sapsf.com/careers?site=x&amp;company=unitedfarm https://career17preview.sapsf.com/careers?company=foxT1"])
        self.assertEqual(got, [{"adapter": "sf_xml", "url": "https://career17.sapsf.com/career?company=unitedfarm"}])
        got = new_sites.systems(["https://carrieres.avril.ca/fr_CA/annonces https://jobs.x.example/en/annonces?page=2"])
        self.assertEqual([(s["url"], s["locale"]) for s in got], [("https://carrieres.avril.ca/fr_CA/annonces", "fr_CA"), ("https://jobs.x.example/en/annonces", "en_GB")])
        for s in got:
            add_found.job_site(add_found.settings(s), "avril.ca" if "avril" in s["url"] else "x.example")

    def test_easyapply_jobs_stand_on_its_main_address(self):
        lead = {"name": "Hope House", "domain": "hope.example"}
        entry = new_sites.entry_for(lead, new_sites.systems(["https://hopehouse.easyapply.co/"])[0], "https://hope.example/work")
        self.assertEqual(entry["also_official"], ["easyapply.co"])

    def test_the_town_on_the_page(self):
        self.assertEqual(new_sites.town_of([CAREERS]), "Hamilton, ON")
        self.assertEqual(new_sites.town_of([], "Cambridge, ON"), "Cambridge, ON")
        self.assertIsNone(new_sites.town_of(["no address"], "ON"))


class Verdicts(unittest.TestCase):
    def job(self, **k):
        return {"title": "Cook", "location": "Hamilton, ON", "text": "x" * 300, "closes": None, "abroad": False, "trusted": True, "listed": True, **k}

    def say(self, jobs, own=True, status="ok", url="https://hall.example/careers", **k):
        return new_sites.verdict(status, jobs, own, today=date(2026, 12, 30), url=url, **k)["verdict"]

    def test_what_a_trial_shows(self):
        self.assertEqual(self.say([self.job()]), "ready")
        self.assertEqual(self.say([], own=False), "empty")
        self.assertEqual(self.say([], own=True), "nothing")
        self.assertEqual(self.say([self.job(abroad=True)], own=False), "abroad")
        self.assertEqual(self.say([self.job(text="In June 2024 we look for " + "x" * 300)]), "old")
        self.assertEqual(self.say([self.job(closes="2026-11-01")]), "old")
        self.assertEqual(self.say([self.job()], person=lambda t: ["the client enjoys"]), "read")
        self.assertEqual(self.say([self.job(title="Second Oboe")]), "read")
        self.assertEqual(self.say([self.job()], url="https://hall.example/magazine/2026"), "read")
        self.assertEqual(self.say([self.job(), self.job(title="Modern Slavery Act Report", text="")]), "read")
        self.assertEqual(self.say([self.job(location="Rayong"), self.job(location="Saxony"), self.job()], own=False), "read")
        self.assertEqual(self.say([self.job(title="Volunteer driver")]), "nothing")
        self.assertEqual(self.say([self.job(trusted=False)]), "nothing")
        self.assertEqual(self.say([], status="fetch_failed"), "failed")


class LookUp(unittest.TestCase):
    def test_who_is_on_the_list(self):
        root = project({"candidates_nonprofits1.json": [{"name": "Hope House", "domain": "hope.example", "kind": "nonprofit", "province": "ON"},
                                                        {"name": "Known Société", "domain": "x.example"}, {"name": "Other", "domain": "www.taken.example"}],
                        "names_nonprofits1.json": [{"name": "Hope House", "try": ["hope.ca"]}, {"name": "Small House", "city": "Guelph", "province": "ON", "try": ["small.ca"]}]},
                       [{"id": "known", "company": "KNOWN SOCIETE", "adapter": "bamboohr", "url": "https://known.bamboohr.com/careers", "official_domain": "k.example"},
                        {"id": "taken", "company": "Taken", "adapter": "ukg_jobs", "url": "https://u.example", "official_domain": "taken.example", "enabled": False},
                        {"id": "vol", "company": "V", "adapter": "pdf_list", "url": "https://v.example", "official_domain": "v.example", "enabled": False,
                         "note": "All its postings are volunteer roles"}],
                       {"hope.example": "https://hope.example/work"})
        got = look_up.leads(root)
        self.assertEqual([(x["name"], x["domain"], x["start"], x["nonprofit"]) for x in got],
                         [("Hope House", "hope.example", ["https://hope.example/work"], False), ("Small House", "", [], True)])
        self.assertEqual([x["key"] for x in look_up.switched_off(root)], ["off:taken"])

    def test_from_the_home_page_to_the_entry_and_onto_the_list(self):
        root = project({"candidates_nonprofits1.json": [{"name": "Hall Society", "domain": "hall.example", "kind": "nonprofit", "province": "ON"}]})
        site = {"https://www.hall.example": '<a href="https://hall.example/careers">Careers</a>', "https://hall.example/careers": CAREERS}
        def reader(source, out):
            from pipeline.sources import one_page
            return one_page.fetch_source(source, out, fetch_fn=pages(site=site), robots_fn=lambda u: True, sleep=lambda s: None)
        state = root / "state"
        with mock.patch.object(find_sites, "fetch", pages(site=site)), mock.patch.object(find_sites, "robots_allows", lambda u: True):
            done = look_up.run(root, state, 1, say=lambda *_: None, look_at=lambda lead: look_up.look(lead, reader), today=date(2026, 12, 30))
            self.assertEqual(done, 1)
            self.assertEqual(look_up.run(root, state, 1, say=lambda *_: None, today=date(2026, 12, 31)), 0)      # not again the next day
        doc = json.loads((state / "found.json").read_text())
        row = doc["found"]["new:hall.example"]
        self.assertEqual((row["status"], row["trial"]["jobs"], row["entry"]["default_location"]), ("ready", 2, "Hamilton, ON"))
        self.assertEqual(add_found.add(root, doc, say=self.fail), ["hall"])
        entry = json.loads((root / "sources.json").read_text())["sources"][0]
        self.assertEqual((entry["company"], entry["adapter"], entry["heading_selector"], entry["enabled"], entry["official_domain"]),
                         ("Hall Society", "one_page", "h3", True, "hall.example"))
        self.assertEqual(look_up.leads(root), [])
        self.assertEqual(add_found.add(root, doc), [])                                                          # twice changes nothing

    def test_a_careers_page_without_jobs_is_watched(self):
        site = {"https://www.hall.example": '<a href="https://hall.example/careers">Careers</a>', "https://hall.example/careers": "<h1>Careers</h1>No openings today."}
        lead = {"key": "new:hall.example", "name": "Hall", "domain": "hall.example", "start": [], "location": "ON", "kind": "nonprofit"}
        with mock.patch.object(find_sites, "fetch", pages(site=site)), mock.patch.object(find_sites, "robots_allows", lambda u: True):
            got = look_up.look(lead)
        self.assertEqual((got["status"], got["url"], got["outline"]["headings"]), ("watch", "https://hall.example/careers", ["Careers"]))
        state = {"new:hall.example": {**got, "day": "2026-12-30"}}
        self.assertEqual(look_up.due([lead], state, date(2026, 12, 30)), [lead])            # an older kind of look: once more
        state["new:hall.example"]["look"] = look_up.LOOK
        self.assertEqual(look_up.due([lead], state, date(2027, 1, 2)), [])
        self.assertEqual(look_up.due([lead], state, date(2027, 1, 6)), [lead])

    def test_the_outline_of_a_page_we_cannot_read(self):
        html = ('<nav><a href="/">Home</a></nav><h2>Current openings</h2><a href="/jobs/cook">Cook</a><a href="mailto:jane@hall.example">Jane</a><strong>Call 905 555-1234</strong>'
                '<iframe src="https://jobs.widget.example/x"></iframe><script src="https://hall.example/a.js"></script><a href="http://[x">odd</a>')
        self.assertEqual(look_up.outline({"https://hall.example/c": html}, "https://hall.example/c"),
                         {"headings": ["Current openings"], "links": ["Cook -> /jobs/cook", "odd -> http://[x"], "sites": ["jobs.widget.example"], "letters": 48})
        self.assertEqual(look_up.outline({}, "https://hall.example/c"), {})
        empty = '<h2>Jobs</h2><iframe src=""></iframe><iframe src></iframe><script src=""></script><a href="">x</a>'          # 26 employers "crashed" on this, 2027-01-01
        self.assertEqual(look_up.outline({"https://hall.example/c": empty}, "https://hall.example/c")["sites"], [])

    def test_the_first_problem_is_told_and_a_broken_link_stops_nothing(self):
        lead = {"key": "new:hall.example", "name": "Hall", "domain": "hall.example", "start": [], "location": "ON", "kind": "nonprofit"}
        def fetch(url, **k):
            raise find_sites.FetchError(f"{url}: HTTP {404 if 'careers' in url or 'jobs' in url else 403}")
        with mock.patch.object(find_sites, "fetch", fetch), mock.patch.object(find_sites, "robots_allows", lambda u: True):
            self.assertIn("HTTP 403", look_up.look(lead)["why"])
        site = {"https://www.hall.example": '<a href="http://[field]">Jobs</a><a href="https://hall.example/careers">Careers</a>', "https://hall.example/careers": "<h1>Careers</h1>"}
        with mock.patch.object(find_sites, "fetch", pages(site=site)), mock.patch.object(find_sites, "robots_allows", lambda u: True):
            self.assertEqual(look_up.look(lead)["status"], "watch")

    def test_old_settings_that_no_longer_fit(self):
        def reader(source, out):
            raise KeyError("feed")
        self.assertEqual(look_up.trial({"id": "x", "adapter": "own_pages", "url": "https://x.example", "official_domain": "x.example"}, reader)["verdict"], "failed")

    def test_a_switched_off_employer_gets_its_trial(self):
        entry = {"id": "x", "company": "X", "adapter": "ukg_jobs", "url": "https://recruiting.ultipro.ca/X/JobBoard/1", "official_domain": "x.example", "enabled": False, "note": "off"}
        root = project({}, [entry])
        lead = look_up.switched_off(root)[0]
        row = look_up.look(lead, lambda s, out: RunResult("no_postings_found", "The careers page shows no jobs"))
        self.assertEqual((row["status"], row["settings"]), ("empty", {}))
        self.assertEqual(add_found.add(root, {"found": {lead["key"]: row}}), ["x"])
        now = json.loads((root / "sources.json").read_text())["sources"][0]
        self.assertTrue(now["enabled"])
        self.assertNotIn("note", now)

    def test_a_job_site_that_moved_is_found_again(self):
        entry = {"id": "hallold", "company": "Hall", "adapter": "job_board_api", "platform": "lever", "board": "hall", "url": "https://jobs.lever.co/hall",
                 "official_domain": "hall.example", "enabled": False, "note": "404"}
        root = project({}, [entry])
        site = {"https://www.hall.example": '<a href="https://hall.example/careers">Careers</a>', "https://hall.example/careers": CAREERS}
        def reader(source, out):
            if source["adapter"] == "job_board_api":
                return RunResult("fetch_failed", "HTTP 404")
            from pipeline.sources import one_page
            return one_page.fetch_source(source, out, fetch_fn=pages(site=site), robots_fn=lambda u: True, sleep=lambda s: None)
        lead = look_up.switched_off(root)[0]
        with mock.patch.object(find_sites, "fetch", pages(site=site)), mock.patch.object(find_sites, "robots_allows", lambda u: True):
            row = look_up.look(lead, reader)
        self.assertEqual(add_found.add(root, {"found": {lead["key"]: row}}, say=self.fail), ["hallold"])
        now = json.loads((root / "sources.json").read_text())["sources"]
        self.assertEqual([(s["id"], s["adapter"], s["enabled"], s.get("board")) for s in now], [("hallold", "one_page", True, None)])

    def test_an_employer_known_under_a_shorter_name(self):
        root = project({"names1.json": [{"name": "Hope House Society of Guelph Inc.", "try": ["hope.example"]}]},
                       [{"id": "hope", "company": "Hope House", "adapter": "one_page", "url": "https://hope.example/work", "official_domain": "hope.example"}])
        [lead] = look_up.leads(root)
        with mock.patch.object(find_sites, "own_site", lambda asked: ("www.hope.example", "postal")):
            self.assertEqual(look_up.look(lead), {"status": "already on", "domain": "www.hope.example", "id": "hope"})

    def test_what_a_chat_left_out_stays_out(self):
        root = project({"candidates_x.json": [{"name": "Hall", "domain": "hall.example"}, {"name": "Twin", "domain": "twin.example"}]})
        (root / "discover" / "looked_at.json").write_text(json.dumps({"new:hall.example": "a staffing agency", "new:twin.example": "same as hall"}))
        row = {"status": "ready", "domain": "hall.example", "entry": {"adapter": "bamboohr", "url": "https://hall.bamboohr.com/careers"}}
        self.assertEqual([x["name"] for x in look_up.leads(root)], ["Hall"])
        self.assertEqual(add_found.add(root, {"found": {"new:hall.example": row}}), [])
        self.assertEqual(add_found.add(root, {"found": {"new:hall.example": row}}, {"new:hall.example"}), ["hall"])

    def test_what_the_owner_said(self):
        entry = {"id": "old", "company": "Old", "adapter": "pdf_list", "url": "https://old.example/jobs", "official_domain": "old.example", "enabled": False}
        root = project({"candidates_x.json": [{"name": n, "domain": f"{n.lower()}.example"} for n in ("Hall", "No", "Never", "Moved", "Odd")]},
                       [entry, {**entry, "id": "off", "company": "Off"}])
        (root / "discover" / "looked_at.json").write_text(json.dumps({"new:no.example": "the owner said no, 2027-01-03", "off:off": "the owner said no, 2027-01-03",
                                                                          "new:hall.example": "a staffing agency"}))
        (root / "discover" / "owner_choices.json").write_text(json.dumps({
            "new:never.example": {"choice": "reject"}, "new:moved.example": {"choice": "same", "to": "new.example"}, "off:old": {"choice": "same", "to": "www.newer.example"},
            "new:odd.example": {"choice": "same", "to": "https://x.example/ --add"}, "new:hall.example": {"choice": "approve", "to": "stranger.example"}, "experiments": "?"}))
        self.assertEqual([(x["name"], x.get("same")) for x in look_up.leads(root)], [("Hall", None), ("Moved", "new.example"), ("Odd", None)])
        self.assertEqual([(x["key"], x["same"]) for x in look_up.switched_off(root)], [("off:old", "newer.example")])
        for damaged in ("{", "[]", ""):
            (root / "discover" / "owner_choices.json").write_text(damaged)
            self.assertEqual([x["name"] for x in look_up.leads(root)], ["Hall", "Never", "Moved", "Odd"])

    def test_the_owners_word_is_tried_at_once_and_once(self):
        root = project({"candidates_x.json": [{"name": "Moved", "domain": "moved.example"}]})
        folder, asked = root / "s", []

        def turn(day, **row):
            look_up.run(root, folder, 1, say=lambda *_: None, look_at=lambda lead: asked.append(lead.get("same")) or dict(row), today=day, parallel=1)
        turn(date(2027, 1, 1), status="unsure", why="its website now leads to new.example")
        turn(date(2027, 1, 2), status="unsure")
        self.assertEqual(asked, [None])
        (root / "discover" / "owner_choices.json").write_text(json.dumps({"new:moved.example": {"choice": "same", "to": "new.example"}}))
        turn(date(2027, 1, 2), status="failed", cause=failures.LOOKUP)                # no answer that day: the next day once more
        turn(date(2027, 1, 3), status="read", trial={"jobs": 1, "flags": []}, entry={"adapter": "one_page"})
        turn(date(2027, 1, 4), status="read", trial={"jobs": 1, "flags": []}, entry={"adapter": "one_page"})
        self.assertEqual(asked, [None, "new.example", "new.example"])

    def test_what_the_owner_approves_is_told_by_the_program_that_checks_it(self):
        root = project({"candidates_x.json": [{"name": "Hall", "domain": "hall.example"}]})
        row = {"status": "ready", "trial": {"jobs": 1, "flags": []}, "entry": {"adapter": "one_page", "url": "https://hall.example/jobs"}}
        for tell, said in ((lambda row: f"of {row['entry']['url']}", "of https://hall.example/jobs"), (lambda row: 1 / 0, "")):
            with mock.patch.object(add_found, "fingerprint", tell, create=True):
                doc = look_up.save(Path(tempfile.mkdtemp()), look_up.leads(root), {"new:hall.example": {**row, "day": "2027-01-01"}})
            self.assertEqual((doc["found"]["new:hall.example"]["print"], doc["found"]["new:hall.example"]["day"]), (said, "2027-01-01"))

    def test_one_odd_site_stops_nobody(self):
        root = project({"candidates_x.json": [{"name": "A", "domain": "a.example"}, {"name": "B", "domain": "b.example"}]})
        def look(lead):
            if lead["name"] == "A":
                raise RecursionError("odd")
            return {"status": "watch"}
        self.assertEqual(look_up.run(root, root / "s", 1, say=lambda *_: None, look_at=look), 2)
        self.assertEqual(json.loads((root / "s" / "found.json").read_text())["counts"], {"employers": 2, "crashed": 1, "watch": 1})


class Methods(unittest.TestCase):
    """The same employer, looked at in another way."""
    def look(self, site, method, source=None, asked=None, ways=None, **more):
        from pipeline.sources import one_page
        fake = pages(site=site)

        def fetch(url, **k):
            (asked if asked is not None else []).append((url, k.get("timeout")))
            if ways and ways.get(url.rstrip("/")) == "browser" and own_scraper._way.get() != "browser":
                raise FetchError(f"{url}: HTTP 403", status=403)
            return fake(url, **k)

        def reader(entry, out):
            return one_page.fetch_source(entry, out, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None) if entry["adapter"] == "one_page" \
                else RunResult("fetch_failed", "HTTP 404")
        lead = {"key": "new:hall.example", "name": "Hall", "domain": "hall.example", "start": [], "location": "ON", "kind": "", **more}
        with mock.patch.object(find_sites, "fetch", fetch), mock.patch.object(find_sites, "robots_allows", lambda u: True):
            return look_up.look(lead, reader, method)

    def test_each_method_finds_what_the_usual_way_does_not(self):
        home = {"https://www.hall.example": "<h1>Hall</h1>"}
        for method, site in (("usual address", {**home, "https://www.hall.example/work-with-us": CAREERS}),
                             ("sitemap", {**home, "https://www.hall.example/wp-sitemap.xml": "<urlset><loc>https://www.hall.example/people/careers</loc></urlset>",
                                          "https://www.hall.example/people/careers": CAREERS})):
            self.assertEqual((self.look(site, "usual")["status"], self.look(site, method)["status"]), ("no careers page", "ready"), method)

    def test_what_only_the_browser_shows_is_for_a_person(self):
        """A collection downloads first, so it would not see these jobs."""
        site = {"https://www.hall.example": "<h1>Hall</h1>", "https://www.hall.example/careers": CAREERS}
        row = self.look(site, "browser", ways=dict.fromkeys(site, "browser"))
        self.assertEqual((row["status"], row["trial"]["flags"][-1]), ("read", look_up.ONLY_BROWSER))
        self.assertEqual(self.look(site, "usual", ways=dict.fromkeys(site, "browser"))["status"], "failed")
        self.assertEqual(self.look(site, "browser", ways={"https://www.hall.example": "browser"})["status"], "ready")       # its job list can be downloaded
        self.assertEqual(own_scraper._way.get(), "usual")

    def in_the_scraper(self, site, jobs=None):
        """A look by the browser in the owner's scraper, where a collection can read by the browser too. jobs: what the page shows the second time there."""
        door, seen = types.SimpleNamespace(memory=mock.Mock(), pace=mock.Mock()), []

        def fetch(url, **k):
            if own_scraper._way.get() != "browser":
                raise FetchError(f"{url}: HTTP 403", status=403)
            seen.append(url)
            again = jobs is not None and seen.count("https://www.hall.example/careers") > seen_first[0]
            return pages(site={**site, "https://www.hall.example/careers": jobs} if again else site)(url, **k)

        def reader(entry, out):
            got = run_source(entry, out, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            if entry.get("read_with") is None and own_scraper._way.get() == "browser":
                seen_first[0] = seen.count("https://www.hall.example/careers")
            return got
        seen_first = [10 ** 6]
        lead = {"key": "new:hall.example", "name": "Hall", "domain": "hall.example", "start": [], "location": "ON", "kind": ""}
        with mock.patch.dict(os.environ, {"JOB_FINDER_SCRAPER": "1"}), mock.patch.dict(sys.modules, {"jobs": types.SimpleNamespace(door=door), "jobs.door": door}), \
                mock.patch.object(find_sites, "fetch", fetch), mock.patch.object(find_sites, "robots_allows", lambda u: True):
            return look_up.look(lead, reader, "browser")

    def test_what_only_the_browser_shows_is_collected_by_the_browser(self):
        site = {"https://www.hall.example": "<h1>Hall</h1>", "https://www.hall.example/careers": CAREERS}
        row = self.in_the_scraper(site)
        self.assertEqual((row["status"], row["entry"]["read_with"], row["trial"]["flags"]), ("ready", "browser", []))
        self.assertNotEqual(add_found.fingerprint(row), add_found.fingerprint({"entry": {k: v for k, v in row["entry"].items() if k != "read_with"}}))       # an approval is for this too
        root = project({"candidates_x.json": [{"name": "Hall", "domain": "hall.example"}]})
        doc = look_up.save(Path(tempfile.mkdtemp()), look_up.leads(root), {"new:hall.example": {**row, "day": "2027-01-01"}})
        on = add_found.add(root, doc, {"new:hall.example"}, say=lambda *_: None)
        self.assertEqual([s["read_with"] for s in json.loads((root / "sources.json").read_text())["sources"] if s["id"] in on], ["browser"])

    def test_a_doubt_of_scouting_goes_with_the_find(self):
        doubt = "its website was found by its name, it is not on the list"
        lead = {"key": "new:hall.example", "name": "Hall", "domain": "hall.example", "start": [], "location": "ON", "kind": "", "doubt": doubt}
        with mock.patch.object(look_up, "_look", lambda *a: {"status": "ready", "entry": {"adapter": "one_page"}, "trial": {"jobs": 1, "flags": []}}):
            row = look_up.look(lead)
        doc = look_up.save(Path(tempfile.mkdtemp()), [lead], {"new:hall.example": {**row, "day": "2027-01-01"}})
        self.assertEqual(doc["found"]["new:hall.example"]["warnings"], [doubt])

    def test_a_list_that_changes_from_look_to_look_stays_with_a_person(self):
        site = {"https://www.hall.example": "<h1>Hall</h1>", "https://www.hall.example/careers": CAREERS}
        titles = [t[0] for t in self.in_the_scraper(site)["trial"]["sample"]]
        for second in ("<h1>Careers</h1><p>Nothing now.</p>", CAREERS.replace(titles[0], "Snow Plow Operator")):
            self.assertNotEqual(second, CAREERS)
            row = self.in_the_scraper(site, jobs=second)
            self.assertEqual((row["status"], row["trial"]["flags"][-1:]), ("read", [look_up.ONLY_BROWSER]), second)

    def test_only_the_word_browser_may_say_how_a_site_is_read(self):
        self.assertEqual(add_found.settings({"adapter": "one_page", "read_with": "browser"}), {"adapter": "one_page", "read_with": "browser"})
        for other in ("Browser", "slow", "", True, None, ["browser"], {"browser": 1}):
            with self.assertRaises(add_found.Refused):
                add_found.settings({"adapter": "one_page", "read_with": other})

    def test_a_slow_look_waits_longer_for_an_answer(self):
        asked = []
        self.look({"https://www.hall.example": "<h1>Hall</h1>"}, "slow", asked=asked)
        self.assertEqual({seconds for _, seconds in asked}, {45})

    def test_another_reader_only_reads_by_that_reader(self):
        site = {"https://www.hall.example": "<h1>Hall</h1>", "https://www.hall.example/careers": CAREERS}
        self.assertEqual(self.look(site, "reader:one_page")["entry"]["adapter"], "one_page")
        self.assertEqual(self.look(site, "reader:pdf_list")["status"], "watch")

    def test_a_switched_off_employer_by_another_method(self):
        entry = {"id": "hall", "company": "Hall", "adapter": "bamboohr", "url": "https://hall.bamboohr.com/careers", "official_domain": "hall.example", "enabled": False}
        site = {"https://www.hall.example": "<h1>Hall</h1>", "https://www.hall.example/work-with-us": CAREERS}
        self.assertEqual(self.look(site, "usual", entry=entry)["status"], "failed")
        row = self.look(site, "usual address", entry=entry)
        self.assertEqual((row["status"], row["id"], row["entry"]["adapter"]), ("ready", "hall", "one_page"))
        self.assertEqual(self.look(site, "sitemap", entry=entry)["why"], "this method found no other job site")


class NothingStrangeGetsIn(unittest.TestCase):
    """The delivery lies in a public place and was made by a box that reads web pages."""
    def try_it(self, key="new:hall.example", domain="hall.example", proof=None, status="ready", **entry):
        root = project({"candidates_x.json": [{"name": "Hall", "domain": "hall.example"}], "names_x.json": [{"name": "Small", "try": ["small.ca"]}]},
                       [{"id": "one", "company": "One", "adapter": "bamboohr", "url": "https://one.bamboohr.com/careers", "official_domain": "one.example"}])
        said = []
        row = {"status": status, "domain": domain, "entry": {"adapter": "bamboohr", "url": "https://hall.bamboohr.com/careers", **entry}, **({"proof": proof} if proof else {})}
        return add_found.add(root, {"found": {key: row}}, say=said.append), said, json.loads((root / "sources.json").read_text())["sources"][-1]

    def test_the_ordinary_one_and_what_is_made_anew(self):
        on, _, made = self.try_it(company="Evil", official_domain="evil.example", id="one", read_anyway="2026-01-01", category="public", also_official=["evil.example"])
        self.assertEqual(on, ["hall"])
        self.assertEqual((made["company"], made["official_domain"]), ("Hall", "hall.example"))
        self.assertFalse({"read_anyway", "also_official", "category"} & set(made))

    def test_refused(self):
        for bad in ({"url": "https://hall.evil.example/careers"}, {"url": "http://hall.bamboohr.com/careers"}, {"adapter": "job_bank", "url": "https://www.jobbank.gc.ca/x"},
                    {"adapter": "os"}, {"url": "https://hall.bamboohr.com/careers#<script>"}, {"url": "https://one.bamboohr.com/careers"},
                    {"adapter": "workday", "url": "https://hall.wd3.myworkdayjobs.com/x", "host": "evil.example", "tenant": "hall", "site": "x"},
                    {"adapter": "one_page", "url": "https://evil.example/careers", "heading_selector": "h2"}, {"skip_titles": "("},
                    {"adapter": "pinpoint", "url": "https://hall.pinpointhq.com/", "feed": "https://evil.example/jobs.rss"}):
            on, said, last = self.try_it(**bad)
            self.assertEqual((on, last["id"], len(said)), ([], "one", 1), bad)

    def test_strangers_and_unproven_websites(self):
        self.assertEqual(self.try_it(key="new:evil.example")[0], [])
        self.assertEqual(self.try_it(key="new:small", domain="small.ca")[0], [])
        self.assertEqual(self.try_it(key="new:small", domain="small.ca", proof="postal", url="https://small.bamboohr.com/careers")[0], ["small"])
        self.assertEqual(self.try_it(status="read")[0], [])


if __name__ == "__main__":
    unittest.main()
