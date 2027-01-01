"""Why an employer's website was not read (pipeline/failures.py), what scripts/look_up.py does then, and websites that moved (scripts/moved_site.py)."""
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

from pipeline import failures, site_check
from pipeline.fetch import Fetched, FetchError
from scripts import add_found, find_sites, look_up, moved_site

DAY = date(2027, 1, 1)
NEW = "<title>Sandoz</title><h1>Sandoz</h1><a href='/contact'>Contact us</a>"
JOBS = "<h1>Careers</h1>" + "".join(f"<h3>{title}</h3><p>{'You help people in our community with care. ' * 12}</p>" for title in ("Support Worker", "Office Administrator"))


def internet(site, asked=None):
    """fetch() for a pretend internet: {address: HTML, an address to be sent on to, or an error}. Strangers are refused as in the real fetch()."""
    def fetch(url, **_):
        if asked is not None:
            asked.append(url)
        said, final = site.get(url.rstrip("/"), "HTTP 404"), url
        if said.startswith("https://"):
            final, said = said, site.get(said.rstrip("/"), "HTTP 404")
        if not said.startswith("<"):
            raise FetchError(f"{url}: {said}")
        site_check.arrived(url, final, said.encode())
        return Fetched(url, final, 200, "text/html", said.encode(), "x", "2027-01-01T00:00:00+00:00")
    return fetch


def lead(name="Sandoz Canada", domain="sandoz.ca", location="QC", **more):
    return {"key": f"new:{domain}", "name": name, "domain": domain, "start": [], "location": location, "kind": "private", **more}


class WithInternet(unittest.TestCase):
    def on(self, site, asked=None):
        for name, what in (("fetch", internet(site, asked)), ("robots_allows", lambda u: True)):
            patch = mock.patch.object(find_sites, name, what)
            patch.start()
            self.addCleanup(patch.stop)


class Causes(unittest.TestCase):
    def test_each_error_has_its_cause(self):
        for said, cause in (
                ("the site name www.x.ca could not be found", failures.NO_NAME),
                ("the site name www.x.ca could not be looked up right now", failures.LOOKUP),
                ("stopped for safety: its security certificate is not in order (it has expired)", failures.CERTIFICATE),
                ("stopped for safety: www.x.ca points inside a private network (::1)", "not safe"),
                ("stopped for safety: the safety gateway does not answer, so nothing is opened", "our own fault"),
                ("HTTP 403 (download: a robot check)", "robot check"), ("HTTP 404", "page not there"), ("HTTP 403 (download: HTTP 403)", "refused us"),
                ("HTTP 522 (download: HTTP 522)", "the site has a fault"), ("HTTP 429", "too many requests"),
                ("(download: ConnectionError: Failed to perform, curl: (7) CONNECT tunnel failed, response 502.)", "no connection"),
                ("the feed holds jobs of 5 employers: a job board, not an employer's own list", "somebody else's job list")):
            self.assertEqual(failures.cause(f"https://www.x.ca/: {said}"), cause, said)

    def test_the_words_of_an_address_do_not_count(self):
        self.assertEqual(failures.cause("https://www.x.ca/robot check-certificate: HTTP 404"), "page not there")
        self.assertEqual(failures.split("https://www.x.ca/jobs: HTTP 404"), ("https://www.x.ca/jobs", "HTTP 404"))

    def test_the_words_of_the_real_check_are_understood(self):
        with site_check.reading({"id": "x", "company": "X", "official_domain": "x.ca"}), self.assertRaises(FetchError) as e:
            site_check.arrived("https://www.x.ca/", "https://www.stranger.com/en/")
        self.assertEqual((failures.cause(str(e.exception)), failures.moved_to(str(e.exception))), (failures.MOVED, "www.stranger.com"))


class EveryReasonIsKept(WithInternet):
    def test_the_home_pages_reason_comes_first_and_the_others_stay(self):
        self.on({"https://www.sandoz.ca": "HTTP 403 (download: a robot check)", "https://sandoz.ca": "HTTP 500"})
        got = look_up.look(lead())
        self.assertEqual((got["status"], got["cause"]), ("failed", "robot check"))
        self.assertEqual([failures.cause(t) for t in got["tried"]], ["robot check", "the site has a fault", "page not there", "page not there"])

    def test_a_missing_www_does_not_spoil_the_usual_addresses(self):
        gone = "the site name www.sandoz.ca could not be found"
        self.on({"https://www.sandoz.ca": gone, "https://www.sandoz.ca/careers": gone, "https://sandoz.ca": "<p>Hello</p>", "https://sandoz.ca/careers": JOBS})
        pages = {}
        self.assertEqual(find_sites.find(lead(), keep=pages)["careers_url"], "https://sandoz.ca/careers")
        self.on({"https://www.sandoz.ca": gone, "https://sandoz.ca": "HTTP 500", "https://sandoz.ca/careers": JOBS})
        self.assertEqual(find_sites.find(lead())["careers_url"], "https://sandoz.ca/careers")


class MissingOrOnlySilent(WithInternet):
    def turn(self, root, day, row):
        return look_up.run(root, root / "s", 1, say=lambda *_: None, look_at=lambda x: dict(row), today=day)

    def state(self, root):
        return json.loads((root / "s" / "state.json").read_text())["new:x.ca"]

    def project(self):
        root = Path(tempfile.mkdtemp())
        (root / "discover").mkdir()
        (root / "sources.json").write_text('{"sources": []}')
        (root / "discover" / "candidates_x.json").write_text(json.dumps({"candidates": [{"name": "X Society", "domain": "x.ca", "province": "ON"}]}))
        return root

    def every(self, said):
        return {u: said for u in ("https://www.sandoz.ca", "https://sandoz.ca", "https://www.sandoz.ca/careers", "https://www.sandoz.ca/jobs", "https://sandoz.ca/careers",
                                  "https://sandoz.ca/jobs")}

    def test_no_answer_is_not_no_website(self):
        self.on(self.every("the site name could not be looked up right now"))
        self.assertEqual([look_up.look(lead())[k] for k in ("status", "cause")], ["failed", failures.LOOKUP])
        self.on(self.every("the site name could not be found"))
        self.assertEqual([look_up.look(lead())[k] for k in ("status", "cause")], ["no website", failures.NO_NAME])
        self.on({**self.every("the site name could not be found"), "https://sandoz.ca": "the site name could not be looked up right now"})
        self.assertEqual(look_up.look(lead())["cause"], failures.LOOKUP)

    def test_a_website_is_missing_only_after_two_days(self):
        root, gone = self.project(), {"status": "no website", "cause": failures.NO_NAME}
        self.assertEqual([self.turn(root, DAY, gone), self.turn(root, DAY, gone), self.turn(root, DAY + timedelta(1), gone), self.turn(root, DAY + timedelta(2), gone)], [1, 0, 1, 0])
        self.assertEqual(self.state(root)["missing"], 2)
        self.assertEqual(self.turn(root, DAY + timedelta(61), gone), 1)

    def test_a_silent_name_service_wipes_out_nothing(self):
        root, silent = self.project(), {"status": "failed", "cause": failures.LOOKUP}
        self.turn(root, DAY, {"status": "watch", "url": "https://x.ca/jobs"})
        for n in range(1, look_up.SILENT + 1):
            self.assertEqual([self.turn(root, DAY + timedelta(7 + n), silent), self.turn(root, DAY + timedelta(7 + n), silent)], [1, 0])      # once a day
            self.assertEqual((self.state(root)["url"], self.state(root)["silent"]), ("https://x.ca/jobs", n))
        last = DAY + timedelta(8 + look_up.SILENT)
        self.turn(root, last, silent)                                              # it stays silent: now that is what we know
        self.assertEqual(self.state(root)["status"], "failed")
        self.assertEqual([self.turn(root, last, silent), self.turn(root, last + timedelta(1), silent)], [0, 1])

    def test_who_failed_before_is_looked_at_again_first_and_counted(self):
        root = self.project()
        (root / "discover" / "candidates_y.json").write_text(json.dumps({"candidates": [{"name": n, "domain": f"{n}.ca"} for n in ("watched", "gone", "ready")]}))
        (root / "s").mkdir()
        old = {"day": DAY.isoformat(), "look": 3}
        (root / "s" / "state.json").write_text(json.dumps({"new:x.ca": {**old, "status": "failed"}, "new:gone.ca": {**old, "status": "no website"}, "new:ready.ca": {**old, "status": "ready"},
                                                           "new:watched.ca": {**old, "status": "watch", "day": "2026-12-01"}}))
        seen = []
        def look(x):
            seen.append(x["name"])
            return {"status": "ready"} if x["name"] == "gone" else {"status": "failed", "why": "https://www.x.ca/: HTTP 500"}
        self.assertEqual(look_up.run(root, root / "s", 1, say=lambda *_: None, look_at=look, today=DAY, parallel=1), 3)
        self.assertEqual((set(seen[:2]), seen[2]), ({"X Society", "gone"}, "watched"))
        doc = json.loads((root / "s" / "found.json").read_text())
        self.assertEqual(doc["recheck"]["now"], {"failed": {"failed": 1}, "no website": {"ready": 1}})
        self.assertEqual(doc["recheck"]["before"]["no website"], 1)
        self.assertEqual(doc["causes"], {"the site has a fault": 2})

    def test_a_newer_scraper_looks_again_at_what_it_sees_better(self):
        x = lead()
        row = {"status": "failed", "cause": failures.CERTIFICATE, "look": look_up.LOOK, "day": DAY.isoformat()}
        with mock.patch.object(look_up, "sight", lambda: 2):
            self.assertEqual(look_up.due([x], {x["key"]: row}, DAY), [x])
            self.assertEqual(look_up.due([x], {x["key"]: {**row, "sight": 2}}, DAY), [])
            self.assertEqual(look_up.due([x], {x["key"]: {**row, "cause": "robot check"}}, DAY), [])


class Moved(WithInternet):
    HOME = {"https://www.sandoz.ca": "https://www.sandoz.com/", "https://sandoz.ca": "https://www.sandoz.com/", "https://www.sandoz.com": NEW, "https://sandoz.com": NEW,
            "https://www.sandoz.com/contact": "<p>110 De Lauzon, Boucherville, QC J4B 1E6</p>"}

    def prove(self, site, **who):
        self.on(site)
        x = lead(**who)
        return moved_site.prove(x, f"https://www.{x['domain']}/: unsafe site (it sends the reader on to {urlsplit(site['https://www.' + x['domain']]).hostname}, which is not)")

    def test_name_and_address_prove_it(self):
        self.assertEqual(self.prove(self.HOME), {"from": "sandoz.ca", "to": "sandoz.com", "proof": "province"})
        self.assertEqual(self.prove(self.HOME, postal="J4B1E6")["proof"], "postal")
        self.assertEqual(self.prove({**self.HOME, "https://www.sandoz.com/contact": "<p>Boucherville J4B1E6</p>"}, postal="J4B 1E6")["proof"], "postal")
        self.assertEqual(self.prove(self.HOME, location="CA")["proof"], "province")

    def test_an_address_elsewhere_proves_nothing(self):
        self.assertIn("not its address", self.prove(self.HOME, location="BC")["why"])
        self.assertIn("not its address", self.prove(self.HOME, postal="J4B 1E7")["why"])
        self.assertIn("not its address", self.prove({**self.HOME, "https://www.sandoz.com/contact": "HTTP 500"})["why"])

    def test_a_stranger_that_bought_the_address_is_not_the_employer(self):
        site = {"https://www.goldenmuseum.ca": "https://www.lawfirm.com/", "https://www.lawfirm.com": "<title>Law firm</title>Golden, BC V0A 1H0"}
        got = self.prove(site, name="Golden and District Historical Society", domain="goldenmuseum.ca", location="BC")
        self.assertIn("does not show the employer's name", got["why"])

    def test_one_ordinary_word_is_not_enough(self):
        site = {"https://www.ceci.ca": "https://www.stranger.org/", "https://www.stranger.org": "<title>Bienvenue</title>Lisez ceci. Montreal QC H2X 1Y4"}
        self.assertIn("name", self.prove(site, name="CECI", domain="ceci.ca")["why"])
        site = {"https://www.ceci.ca": "https://ceci.org/", "https://ceci.org": "<title>CECI | Accueil</title>Montreal QC H2X 1Y4"}
        self.assertEqual(self.prove(site, name="CECI", domain="ceci.ca")["proof"], "province")

    def test_a_page_on_a_shared_site_is_not_its_website(self):
        for host in ("www.canadahelps.org", "www.facebook.com", "link.me"):
            got = self.prove({"https://www.sandoz.ca": f"https://{host}/en/sandoz", f"https://{host}/en/sandoz": NEW + "QC J4B 1E6"})
            self.assertIn("share", got["why"])
        deep = {"https://www.sandoz.ca": "https://directory.org/sandoz", "https://directory.org/sandoz": NEW + "J4B 1E6", "https://directory.org": "<title>All firms</title>"}
        self.assertIn("front page", self.prove(deep)["why"])

    def test_the_names_a_site_may_use(self):
        self.assertEqual(moved_site.names("Hall Society (Guelph) Inc."), ["hall society"])
        self.assertEqual(moved_site.names("QUEST Cities/Villes de demain"), ["quest cities villes de demain", "quest cities", "villes de demain"])
        self.assertEqual(moved_site.names("3M Canada"), [])
        self.assertEqual(moved_site.names("The Peel Multicultural Council"), ["the peel multicultural council", "peel multicultural council"])
        self.assertEqual(moved_site.names("Penticton Christian School Society"), ["penticton christian school society", "penticton christian school"])
        self.assertEqual(moved_site.names("Blue Sea Society"), ["blue sea society"])                          # "Blue Sea" could be anybody
        self.assertEqual(moved_site.names("Trillium Health Foundation"), ["trillium health foundation"])      # not the hospital itself

    def test_a_proven_one_is_looked_up_there_and_waits_for_a_person(self):
        from pipeline.sources import one_page
        site = {**self.HOME, "https://www.sandoz.com/careers": JOBS}
        self.on(site)
        reader = lambda source, out: one_page.fetch_source(source, out, fetch_fn=internet(site), robots_fn=lambda u: True, sleep=lambda s: None)      # noqa: E731
        row = look_up.look(lead(), reader)
        self.assertEqual((row["status"], row["domain"], row["moved"]["proof"], row["entry"]["official_domain"]), ("read", "sandoz.com", "province", "sandoz.com"))
        self.assertIn("its website moved from sandoz.ca to sandoz.com", row["trial"]["flags"])
        root = Path(tempfile.mkdtemp())
        (root / "discover").mkdir()
        (root / "sources.json").write_text('{"sources": []}')
        (root / "discover" / "candidates_x.json").write_text(json.dumps({"candidates": [{"name": "Sandoz Canada", "domain": "sandoz.ca", "province": "QC"}]}))
        said = []
        self.assertEqual(add_found.add(root, {"found": {"new:sandoz.ca": {**row, "status": "ready"}}}, say=said.append), [])          # not by itself, whatever the file says
        self.assertIn("look at it first", said[0])
        for forged in ({"proof": "name"}, {"to": "stranger.com"}):
            self.assertEqual(add_found.add(root, {"found": {"new:sandoz.ca": {**row, "moved": {**row["moved"], **forged}}}}, {"new:sandoz.ca"}, say=said.append), [])
        self.assertEqual(add_found.add(root, {"found": {"new:sandoz.ca": row}}, {"new:sandoz.ca"}, say=self.fail), ["sandoz"])
        self.assertEqual(json.loads((root / "sources.json").read_text())["sources"][0]["official_domain"], "sandoz.com")

    def test_an_unproven_one_is_for_the_owner(self):
        self.on({**self.HOME, "https://www.sandoz.com/contact": "HTTP 404"})
        row = look_up.look(lead())
        self.assertEqual((row["status"], row["moved"]["to"], row["cause"]), ("unsure", "sandoz.com", failures.MOVED))
        self.assertIn("leads to sandoz.com", row["why"])

    def test_the_owners_word_makes_that_website_its_own(self):
        from pipeline.sources import one_page
        no_address = {**self.HOME, "https://www.sandoz.com/contact": "HTTP 404", "https://www.sandoz.com/careers": JOBS}
        for site in (no_address, {k: v for k, v in no_address.items() if "sandoz.ca" not in k}):          # also when the old address is gone by now
            self.on(site)
            reader = lambda source, out: one_page.fetch_source(source, out, fetch_fn=internet(site), robots_fn=lambda u: True, sleep=lambda s: None)      # noqa: E731, B023
            row = look_up.look(lead(same="sandoz.com"), reader)
            self.assertEqual((row["status"], row["domain"], row["moved"]), ("read", "sandoz.com", {"from": "sandoz.ca", "to": "sandoz.com", "proof": "owner"}))
            self.assertIn("its website moved from sandoz.ca to sandoz.com", row["trial"]["flags"])        # Approve is still the owner's

    def test_the_owners_word_does_not_get_around_the_checks(self):
        self.on({**self.HOME, "https://www.sandoz.com": "unsafe site (its security certificate is broken)", "https://sandoz.com": "unsafe site (its security certificate is broken)"})
        row = look_up.look(lead(same="sandoz.com"))
        self.assertEqual((row["status"], row["moved"]["proof"]), ("failed", "owner"))
        asked = []
        self.on(self.HOME, asked)
        self.assertEqual(look_up.look(lead(same="sandoz.wixsite.com"))["moved"]["to"], "sandoz.com")      # one that many organizations share is never asked
        self.assertFalse([u for u in asked if "wixsite" in u])
        self.assertEqual(look_up.look(lead(same="sandoz.com", homes={"sandoz.com": "sandoz"}))["status"], "already on")

    def test_one_that_leads_to_an_employer_we_have_is_done(self):
        self.on(self.HOME)
        row = look_up.look(lead(homes={"sandoz.com": "sandoz"}))
        self.assertEqual((row["status"], row["id"]), ("already on", "sandoz"))

    def test_a_site_that_moves_twice_is_followed_once(self):
        asked = []
        self.on({"https://www.sandoz.ca": "https://www.sandoz.com/", "https://sandoz.ca": "https://www.sandoz.com/", "https://www.sandoz.com": NEW + "J4B 1E6",
                 "https://www.sandoz.com/careers": "https://third.example/x", "https://third.example/x": JOBS}, asked)
        self.assertIn(look_up.look(lead())["status"], ("no careers page", "failed"))
        self.assertLess(len(asked), 16)


if __name__ == "__main__":
    unittest.main()
