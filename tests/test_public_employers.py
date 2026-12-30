"""Chat 5's governments, agencies, police and towns: what their job sites do that the others did not (2026-12-22)."""
import contextlib
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import browser
from pipeline.fetch import Fetched, FetchError
from pipeline.locations import resolve
from pipeline.sources import (camh_oracle, hiring_platform as hp, listed_jobs, manitoba, newbrunswick, newfoundland,
                              prevueaps, schema_jobs, scout_talent, sf_rmk, vip_jobs)

FIX = Path(__file__).parent / "fixtures"
NOW = "2026-12-22T12:00:00+00:00"


class PublicEmployers(unittest.TestCase):
    def test_places(self):
        for source, written, expected in [
                ("pho", "Toronto-661 University", {"ON": ["Toronto"]}),
                ("portcolborne", "City Hall; Operations Centre", {"ON": ["Port Colborne"]}),
                ("historymuseum", "Canadian Museum of History", {"QC": ["Gatineau"]}),
                ("deltapolice", "Delta Police Department", {"BC": ["Delta"]}),
                ("exo", "Montréal - Siège social, CA-QC", {"QC": ["Montréal"]}),
                ("legalaidon", "Ontario", {"ON": []}),
                ("sha", "Melfort, SK", {"SK": ["Melfort"]}),
                ("saugeenshores", "Port Elgin, Ontario", {"ON": ["Port Elgin"]})]:
            self.assertEqual(resolve(source, written, ""), (expected, "" if any(expected.values()) else "province:ON"), written)

    def test_a_list_longer_than_the_limit_closes_nothing(self):
        """Saskatchewan Health Authority lists more jobs than the reader's limit."""
        def fetch(url, **kw):
            start = int(url.split("offset=")[1].split(",")[0]) if "offset=" in url else None
            if start is None:
                raise AssertionError("no job page is read here")
            rows = [{"Id": str(n), "Title": f"Nurse {n}", "PrimaryLocation": "Regina, SK"} for n in range(start, start + 100)]
            body = json.dumps({"items": [{"TotalJobsCount": 250, "requisitionList": rows}]}).encode()
            return Fetched(url, url, 200, "application/json", body, "sha", NOW)
        saved = []
        whole = camh_oracle.listed_jobs.save
        camh_oracle.listed_jobs.save = lambda source, root, rows, **kw: saved.append((len(rows), kw["complete"]))
        try:
            for limit in (200, 6000):
                camh_oracle.fetch_source({"id": "sha", "host": "h", "max_jobs": limit}, "x", fetch_fn=fetch,
                                         robots_fn=lambda u: True, sleep=lambda s: None)
        finally:
            camh_oracle.listed_jobs.save = whole
        self.assertEqual(saved, [(200, False), (300, True)])

    def test_closing_date_under_the_title(self):
        """Saugeen Shores' HiringPlatform list has the closing date where Barrie has the kind of job."""
        page = (FIX / "hiring_platform_barrie_list.html").read_text(encoding="utf-8")
        page = page.replace("Co-op Student - 2 vacancies", "Closing Date: January 22, 2027 at 4:30 pm EST")
        first = hp.parse_listing(page, "https://saugeenshores.hiringplatform.ca/list/careers")[0]
        self.assertEqual((first["employment_status"], first["closing_date"]), (None, "2027-01-22"))

    def test_posts_for_the_employers_own_staff_are_left_out(self):
        """Lethbridge Police lists courses and assignments for its own officers beside the open jobs."""
        rows = [{"url": f"https://x.ca/{n}", "job_id": str(n), "title": t, "text": "text"} for n, t in enumerate(
            ("Experienced Police Officer", "26-31T Mentorship Program (INTERNAL APPLICANTS ONLY)"))]
        with tempfile.TemporaryDirectory() as tmp:
            listed_jobs.save({"id": "x", "company": "X", "url": "https://x.ca", "skip_titles": "internal applicants only"}, tmp, rows)
            saved = json.loads((Path(tmp) / "raw" / "x" / "postings.json").read_text(encoding="utf-8"))
        self.assertEqual([p["title"] for p in saved["postings"]], ["Experienced Police Officer"])

    def test_a_list_on_two_pages(self):
        """Orillia has more jobs than one HiringPlatform page shows; without its second page they would look closed."""
        page = (FIX / "hiring_platform_barrie_list.html").read_text(encoding="utf-8")
        first = page.replace("</body>", '<div class="paginate"><a class="next_page" href="/list/careers?page=2">Next</a></div></body>')
        second = page.replace("/processes/", "/processes/2-")
        job = (FIX / "hiring_platform_barrie_job.html").read_text(encoding="utf-8")
        base, broken = "https://orillia.hiringplatform.ca/list/careers", []

        def fetch(url, **kw):
            if broken and "page=2" in url:
                raise FetchError("HTTP 500")
            body = first if url == base else second if url.endswith("?page=2") else job
            return Fetched(url, url, 200, "text/html", body.encode(), "sha", NOW)
        run = lambda out: hp.fetch_source({"id": "orillia", "company": "City of Orillia", "url": base}, out, fetch_fn=fetch,
                                          robots_fn=lambda u: True, sleep=lambda s: None)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run(tmp).status, "ok")
            saved = json.loads((Path(tmp) / "raw" / "orillia" / "postings.json").read_text(encoding="utf-8"))
            self.assertEqual(len(saved["postings"]), 2 * len(hp.parse_listing(page, base)))
            broken.append(True)
            self.assertEqual(run(tmp).status, "fetch_failed")

    def test_manitoba(self):
        rows = manitoba.parse_listing((FIX / "manitoba_list.html").read_text(encoding="utf-8"), "https://jobsearch.gov.mb.ca/search.action")
        self.assertEqual(rows[0], {
            "url": "https://jobsearch.gov.mb.ca/advancedResult.action?ID=130060", "job_id": "45517",
            "title": "Child and Family Service Worker", "department": "Department of Families", "location": "Winnipeg, MB",
            "posted_date": "2026-12-21", "closing_date": "2027-01-10", "closing_text": "2027-01-10"})
        self.assertTrue(rows[1]["location"].startswith("Ashern, MB; Cowan, MB; Dauphin, MB"))
        job = manitoba.parse_job_page((FIX / "manitoba_job.html").read_text(encoding="utf-8"))
        self.assertEqual((job["title"], job["employment_status"]), (rows[0]["title"], "Regular/full-time"))
        self.assertIn("$66,139.00 - $94,055.00 per year", job["salary_text"])
        self.assertIn("Post secondary degree in social sciences", job["text"])
        self.assertNotIn("Back to Search Result", job["text"])
        with self.assertRaises(manitoba.ParseError):
            manitoba.parse_listing("<html><body>Service unavailable</body></html>", "https://jobsearch.gov.mb.ca/search.action")

    def test_whose_job_it_is_on_a_shared_site(self):
        """careers.wrha.mb.ca lists the jobs of all of Manitoba's health regions."""
        row = """<table id="searchresults"><tr class="data-row"><td><a class="jobTitle-link" href="/job/Brandon-Nurse-2-MB/608992217/">Nurse 2</a>
              </td><td><span class="jobFacility">Prairie Mountain Health</span></td><td><span class="jobLocation">Brandon, MB, CA</span></td></tr></table>"""
        rows, _ = sf_rmk.parse_listing(row, "https://careers.wrha.mb.ca/search/")
        self.assertEqual((rows[0]["title"], rows[0]["department"]), ("Nurse 2", "Prairie Mountain Health"))

    def test_newfoundland(self):
        base, body = "https://www.hiring.gov.nl.ca/Competitions/Public", (FIX / "newfoundland_list.json").read_bytes()
        rows = newfoundland.parse_list(body, base)
        self.assertEqual({k: rows[1][k] for k in ("url", "job_id", "title", "location", "closing_date", "employment_status")}, {
            "url": "https://www.hiring.gov.nl.ca/Competitions/Details/33287", "job_id": "EECD.26.27.0902",
            "title": "Program Development Specialist B", "location": "St. John's, NL", "closing_date": "2027-01-07",
            "employment_status": "Permanent"})
        self.assertEqual((rows[0]["location"], rows[0]["closing_date"]), ("Newfoundland and Labrador", None))
        self.assertIn("Grand Falls-Windsor, NL", rows[2]["location"])
        for change in ({"isInternal": True}, {"isCancelled": True}):
            jobs = json.loads(body)
            jobs[0].update(change)
            self.assertEqual(len(newfoundland.parse_list(json.dumps(jobs).encode(), base)), 2)
        with self.assertRaises(newfoundland.ParseError):
            newfoundland.parse_list(b'{"error": "x"}', base)
        text = newfoundland.parse_job_page((FIX / "newfoundland_job.html").read_text(encoding="utf-8"))["text"]
        self.assertIn("Reporting to the Director of Evaluation and Research", text)
        for menu in ("Public Career Opportunities", "Apply Now"):
            self.assertNotIn(menu, text)
        with self.assertRaises(newfoundland.ParseError):
            newfoundland.parse_job_page('<body class="competition-details"><main>This competition has closed.</main></body>')

    def test_new_brunswick(self):
        """One table with every open competition. A posting opens when its title is pressed (the owner's yes of 2026-12-23) and then
        names its own address, which is used from then on. Jobs on the new Career Portal are left to that entry."""
        url = "https://www.ere.gnb.ca/competition.aspx"
        page = (FIX / "newbrunswick_list.html").read_text(encoding="utf-8")
        rows = newbrunswick.parse_list(page, url)
        self.assertEqual([(r["url"].partition("#")[2], r["job_id"], r["title"], r["location"], r["closing_date"]) for r in rows], [
            ("18163", "18163", "Administrative Officer", "Fredericton, NB", "2027-01-06"),
            ("r76-2026-27-39", "R76-2026-27-39", "Administrative Support", "St. Stephen, NB", "2026-12-29"),
            ("r76-2025-26-12", "R76-2025-26-12", "Casual Opportunities", "New Brunswick", None),
            ("18182", "18182", "Financial Accountant", "Fredericton, NB", "2027-01-04"),
            ("15000", "15000", "Highway Supervisor I-II", "Robinsonville, NB", None),
            ("r78-2026-0253", "R78-2026-0253", "Legal Assistant - ASL 4", "Bathurst, Campbellton & Edmundston, NB", None),
            ("16007", "16007", "Mechanic (AST or T&T)", "Fredericton, NB", None),
            ("on-call-employee-asl-2", None, "On-Call Employee (ASL 2)", "New Brunswick", "2027-03-31")])
        self.assertEqual({r["posting_url"] for r in rows}, {url})
        with self.assertRaises(newbrunswick.ParseError):
            newbrunswick.parse_list(page.replace("Closing Date", "Date"), url)
        twice = page.replace("</table>", '<tr><td><a href="#">Casual "Pool"</a></td><td>N/A</td><td>SD</td><td>Moncton</td><td></td></tr>' * 2 + "</table>")
        self.assertEqual([newbrunswick.title_of(r) for r in newbrunswick.parse_list(twice, url)[-2:]],
                         [f':nth-match(table#dgCompetition tr:has(td:text-is("N/A")) a:text-is("Casual \\"Pool\\""), {n})' for n in (1, 2)])
        own = url + "?compno=%d&lang=E"
        posting = ('<form><h1>Open Competitions</h1><div id="divCompDetail"><span id="lblCompDetail">{}</span><input type="submit" value="Apply Online">'
                   '<a id="hlDirect" href="https://www.ere.gnb.ca/competition.aspx?compno={}&amp;lang=E">address</a></div></form>')
        moved = '<h2>The selected competition is posted on the new Career Portal.</h2><a id="aManual" href="https://portal.example/job/1">here</a>'
        asked, pressed = [], []

        class Visit:
            def press_title(self, address, title, **kw):
                pressed.append(title)
                number = 26100 + len(pressed)
                return address, [posting.format(moved if "On-Call" in title else "<p>You will answer the telephone.</p>", number)]

        def fetch(address, **kw):
            asked.append(address)
            return Fetched(address, address, 200, "text/html", (posting.format("<p>Read again.</p>", 26101) if "compno" in address else page).encode(), "sha", NOW)
        with tempfile.TemporaryDirectory() as tmp:
            source = {"id": "newbrunswick", "company": "Government of New Brunswick", "url": url, "portal": "newbrunswickportal", "refresh_hours": 0}
            portal = Path(tmp) / "raw" / "newbrunswickportal" / "postings.json"
            portal.parent.mkdir(parents=True)
            portal.write_text(json.dumps({"postings": [{"source_job_id": "18163", "listed_now": True}, {"source_job_id": "18182", "listed_now": False}]}))
            run = lambda: newbrunswick.fetch_source(source, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None,
                                                    visit=lambda: contextlib.nullcontext(Visit()))
            result = run()
            # 18163, 18182, 15000 and 16007 have a number of the portal; three of them are closed there
            self.assertEqual((result.status, len(result.postings), asked, len(pressed)), ("ok", 4, [url], 4))
            self.assertIn("4 more belong to the new Career Portal (newbrunswickportal); 3 of them are closed there", result.message)
            first = result.postings[0]
            self.assertEqual((first["posting_url"], first["application_url"], first["document_text"]),
                             (url, own % 26101, "You will answer the telephone."))
            self.assertIn("moved to the new Career Portal", result.postings[-1]["retrieval_error"])
            again = run()
            count = (len(asked), len(pressed))
            portal.unlink()
            self.assertEqual(sum(p["listed_now"] for p in run().postings), 8)                 # an unread portal hides nothing
        self.assertEqual((again.postings[0]["posting_url"], again.postings[0]["document_text"]), (own % 26101, "Read again."))
        self.assertEqual(count, (1 + 1 + 3, 4 + 1))             # each address is read as a page, only the one without an address is pressed again

    def test_only_sites_with_the_owners_yes_are_pressed(self):
        self.assertEqual(browser.MAY_PRESS, {"www.ere.gnb.ca",                        # yes of 2026-12-23
                                             "viprecprod.ad.umanitoba.ca", "jobs-ca.technomedia.com/yorkuniversity/", "careers.coquitlam.ca"})   # 2026-12-30
        self.assertTrue(browser.may_press("https://jobs-ca.technomedia.com/yorkuniversity/?x=1"))
        for other in ("https://jobs-ca.technomedia.com/another/", "https://jobs-ca.technomedia.com/yorkuniversity2/", "https://jobs-ca.technomedia.com/",
                      "http://careers.coquitlam.ca/", "https://careers.coquitlam.ca.example.com/", "https://umanitoba.ca/"):
            self.assertFalse(browser.may_press(other), other)
        with self.assertRaisesRegex(FetchError, "the owner has not allowed"):
            browser.Visit(None, ValueError).press_title("https://jobs.example.ca/", "a", rows="a")

    def test_the_last_day_on_an_oracle_site(self):
        """Closing times are in UTC: 04:00 on January 7 is midnight at the end of January 6 in New Brunswick."""
        for written, day in (("2027-01-07T04:00:00+00:00", "2027-01-06"), ("2027-01-07T05:59:00+00:00", "2027-01-06"),      # Fredericton, Winnipeg
                             ("2027-01-01T08:00:00+00:00", "2026-12-31"), ("2026-12-24T22:00:00+00:00", "2026-12-24"),      # Vancouver, 5 p.m. in Toronto
                             ("2027-04-29T00:00:00+00:00", "2027-04-29"), ("2027-01-07T04:00:00.000Z", "2027-01-06"),       # a date without a time
                             ("2027-01-07T04:00:00-04:00", "2027-01-07"), ("2027-01-05", "2027-01-05"), (None, None), ("soon", None)):
            self.assertEqual(camh_oracle.last_day(written), day, written)
        detail = {"items": [{"Title": "Clerk", "ExternalDescriptionStr": "<p>Text</p>", "ExternalPostedEndDate": "2027-01-07T04:00:00+00:00"}]}
        job = camh_oracle.parse_detail(json.dumps(detail).encode())
        self.assertEqual((job["closing_date"], job["closing_date_text"]), ("2027-01-06", "Last day: 2027-01-06"))
        # a job saved a day late is corrected at once; its changed closing text has the page read again. The others are left alone
        rows = [{"url": "a"}, {"url": "b"}, {"url": "new"}]
        saved = [{"canonical_url": "a", "structured": {"closing_date_text": "Posting ends 2027-01-01"}},
                 {"canonical_url": "b", "structured": {"closing_date_text": "Last day: 2027-01-06"}}]
        self.assertEqual(camh_oracle._corrected(rows, saved),
                         [{"url": "a", "closing_date": "2026-12-31", "closing_text": "Last day: 2026-12-31"}, {"url": "b"}, {"url": "new"}])

    def test_prevueaps(self):
        base, body = "https://northcowichan.prevueaps.ca/jobs/", (FIX / "prevueaps_list.json").read_bytes()
        first, last = prevueaps.parse_list(body, base)
        self.assertEqual((first["title"], first["location"], first["posted_date"]),
                         ("CAC Maintenance Worker (Casual)", "North Cowichan, BC", "2026-10-01"))
        self.assertEqual((first["closing_date"], first["salary_text"]), (None, None))      # until filled; only the highest pay
        self.assertEqual(last["salary_text"], "$121,610 to $132,886 per year")
        dated = json.loads(body)
        dated["data"]["jobs"][0].update(untilFilled=0, endDateRef="Jan 15, 2027")
        self.assertEqual(prevueaps.parse_list(json.dumps(dated).encode(), base)[0]["closing_date"], "2027-01-15")
        dated["data"]["jobs"][0]["title"] = "Safety &amp; Training Officer - (Internal/External- #26/145) (Casual)"
        noise = r"\s*-?\s*\(Internal/External\s*-?\s*#[\d/]+\)"
        self.assertEqual(prevueaps.parse_list(json.dumps(dated).encode(), base)[0]["title"],
                         "Safety & Training Officer - (Internal/External- #26/145) (Casual)")
        self.assertEqual(prevueaps.parse_list(json.dumps(dated).encode(), base, noise)[0]["title"], "Safety & Training Officer (Casual)")
        with self.assertRaises(prevueaps.ParseError):
            prevueaps.parse_list(b"<html>", base)
        self.assertEqual(prevueaps.site_number('var x = { rootDomainId : 30, domainId : 849, domainName : "prevueaps.ca" }'), "849")
        page = schema_jobs.parse_job_page((FIX / "prevueaps_job.html").read_text(encoding="utf-8"))
        self.assertIn("permanent, full-time position based in Castlegar", page["text"])

    def test_scout_talent(self):
        html = (FIX / "scout_talent_list.html").read_text(encoding="utf-8")
        rows = scout_talent.parse_listing(html, "https://rdos.scouterecruit.net/")
        self.assertEqual(len(rows), 3)
        self.assertEqual(len(scout_talent.parse_listing(html, "https://rdos-list.scouterecruit.net/")), 3)     # the list on its own address
        with self.assertRaises(scout_talent.ParseError):
            scout_talent.parse_listing(html, "https://elsewhere.example/")
        homes = html.replace("RDOS.scouterecruit.net", "viva-barrhaven.applynow.net.au")                          # V!VA: one address per home
        self.assertEqual(len(scout_talent.parse_listing(homes, "https://viva-retirement-communities.applynow.net.au/")), 3)
        self.assertEqual({k: rows[0][k] for k in ("job_id", "title", "location", "posted_date", "closing_date")}, {
            "job_id": "EXT2652", "title": "Scale Attendant (Part-Time Temporary)", "location": "Keremeos and Oliver, BC",
            "posted_date": "2026-12-09", "closing_date": "2026-12-24"})
        own_staff = scout_talent.parse_listing(html.replace('data-external="true"', 'data-external="false"', 1), "https://rdos.scouterecruit.net/")
        self.assertEqual(len(own_staff), 2)
        job = scout_talent.parse_job_page((FIX / "scout_talent_job.html").read_text(encoding="utf-8"))
        self.assertIn("$32.59 plus 15% in lieu of benefits", job["text"])
        self.assertFalse(job["text"].endswith("Apply Now"))

    def test_text_written_as_html_twice(self):
        """applytojobs.ca (Thompson, Colchester, Pier 21) encodes the posting's own HTML a second time."""
        data = {"@type": "JobPosting", "title": "Ice Plant Operator", "description": "&lt;div&gt;&lt;strong&gt;Job Type&lt;/strong&gt;: Full-time&lt;/div&gt;"}
        page = f'<script type="application/ld+json">{json.dumps(data)}</script>'
        self.assertEqual(schema_jobs.parse_job_page(page)["text"], "Job Type: Full-time")

    def test_vip(self):
        """Victoriaville and Blainville: the table of a page drawn by script; each posting opens at the address its share button names."""
        html, url = (FIX / "vip_jobs_blainville.html").read_text(encoding="utf-8"), "https://emplois.blainville.ca/default"
        rows = vip_jobs.parse_list(html, url)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0], {
            "url": url + "#00826", "posting_url": "https://emplois.blainville.ca/rep.aspx?REQ_ID=00826&Language=2", "job_id": "NS1226-E022", "category": "Emploi étudiant et stages",
            "title": "Coordonnateur (trice) adjoint (e) - Camps de jour (poste étudiant)", "location": None,
            "employment_status": "Temps partiel - Temporaire", "posted_date": "2026-12-17", "closing_text": "06/01/2027", "closing_date": "2027-01-06"})
        # Victoriaville's table has a place and no last day
        cell = lambda n, *said: f'<td colidx="{n}">' + "".join(f'<span cor="1">{x}</span>' for x in said) + "</td>"
        heads = ("Titre de l'emploi", "Type de l'emploi", "Région Emplacement", "Date d'affichage", "Partager")
        line = "".join((cell(0, "Préventionniste", "No de requête :  00744 - Catégorie: Sécurité incendie", "No de concours : 2026-43"),
                        cell(1, "Temps plein - Temporaire"), cell(2, "Victoriaville", ""), cell(3, "03/09/2026"), cell(4)))
        table = f'<table><thead><tr>{"".join(f"<td colidx={n}>{h}</td>" for n, h in enumerate(heads))}</tr></thead><tbody>%s</tbody></table>'
        row = vip_jobs.parse_list(table % f'<tr recno="1">{line}</tr>', url)[0]
        self.assertEqual((row["job_id"], row["location"], row["posted_date"], row["closing_date"], row["category"]),
                         ("2026-43", "Victoriaville, QC", "2026-09-03", None, "Sécurité incendie"))
        with self.assertRaises(vip_jobs.ParseError):
            vip_jobs.parse_list("<html><body>Votre navigateur</body></html>", url)
        source = {"id": "x", "company": "Ville", "url": url}
        with tempfile.TemporaryDirectory() as tmp:
            asked, opened = [], []

            class Visit:
                def parts(self, address, **kw):
                    opened.append(address)
                    frame = "<html><head><title>ContentDoc</title></head><body>%s</body></html>"
                    fields = '<input value="Temporaire"><input value="06/01/2027"><input value="00826">'
                    return address, [fields, frame % "Foire aux questions", frame % "", frame % "<p>Encadrer les camps</p>", frame % "<b>Horaire</b><p>30 heures</p>"]
            run = lambda page, ok=True: vip_jobs.fetch_source(source, tmp, robots_fn=lambda u: ok, visit=lambda: contextlib.nullcontext(Visit()),
                                                              render=lambda u, **kw: asked.append((u, kw)) or [page])
            result = run(html)
            self.assertEqual((result.status, len(result.postings)), ("ok", 2))
            self.assertEqual(opened, [f"https://emplois.blainville.ca/rep.aspx?REQ_ID={r['url'][-5:]}&Language=2" for r in rows])
            self.assertEqual(result.postings[0]["document_text"], "Encadrer les camps\nHoraire\n30 heures")
            self.assertIn("does not show that job", result.postings[1]["retrieval_error"])          # another job's page is never taken for it
            self.assertEqual(asked, [(url, {"wait_for": "tr[recno]", "scroll_rows": "tr[recno]"})])      # nothing is pressed
            self.assertEqual(run(table % "").status, "no_postings_found")
            self.assertEqual(run(html, ok=False).status, "blocked_by_robots")
            self.assertEqual(len(asked), 2)

    def test_vip_in_english(self):
        """University of Manitoba: ten jobs a page; the page numbers are pressed (allowed by the owner), and a campus is no town."""
        url = "https://viprecprod.ad.umanitoba.ca/default"
        cell = lambda n, *said: f'<td colidx="{n}">' + "".join(f'<span cor="1">{x}</span>' for x in said) + "</td>"
        heads = "".join(f"<td colidx={n}>{h}</td>" for n, h in enumerate(("Job Title", "Job Type", "Region Location", "Posting Date", "Share")))

        def page(*jobs):
            lines = "".join(f'<tr recno="{i}">' + cell(0, title, f"Requisition No: {number} - Category: STUDENTS") + cell(1, "Part Time - Temporary")
                            + cell(2, "Manitoba", place) + cell(3, "Dec/23/2026") + cell(4) + "</tr>" for i, (number, title, place) in enumerate(jobs, 1))
            return f"<table><thead><tr>{heads}</tr></thead><tbody>{lines}</tbody></table>"
        self.assertEqual([vip_jobs._place(["Manitoba", x], "MB") for x in ("Off Campus within Manitoba [033]", "MANITOBA [001]", "Off Campus out of province [044]")],
                         ["Manitoba", "Manitoba", "Off Campus out of province"])
        seen = [page((52554, "Assistant", "Fort Garry Campus [011]"), (52549, "Marker", "Glenlea")), page((52549, "Marker", "Glenlea"), (52506, "Tutor", "Bannatyne Campus [021]"))]
        source = {"id": "x", "company": "U", "url": url, "paged": True, "job_url": "/default.aspx?REQ_ID={id}", "province": "MB", "default_location": "Winnipeg, MB"}
        asked = []

        class Visit:
            def parts(self, address, **kw):
                fields = f'<span>Expected Start Date :</span><input value="Feb/01/2027"><span>Posting End Date :</span><input value="Dec/30/2026"><input value="{address[-5:]}">'
                return address, [fields, "<html><body><p>You will help students with their work.</p></body></html>"]
        with tempfile.TemporaryDirectory() as tmp:
            run = lambda s: vip_jobs.fetch_source(s, tmp, robots_fn=lambda u: True, visit=lambda: contextlib.nullcontext(Visit()),
                                                  render=lambda u, **kw: asked.append(kw) or seen)
            jobs = run(source).postings
            self.assertEqual(run(dict(source, url="https://emplois.blainville.ca/default")).status, "fetch_failed")       # pressing was not allowed there
        self.assertEqual(asked, [{"wait_for": "tr[recno]", "next_button": vip_jobs.NEXT_PAGE}])
        self.assertEqual(sorted((j["source_job_id"], j["structured"].get("location", "")) for j in jobs), [("52506", ""), ("52549", "Glenlea, MB"), ("52554", "")])
        first = next(j for j in jobs if j["source_job_id"] == "52554")
        self.assertEqual((first["posting_url"], first["structured"]["posted_date"], first["structured"]["closing_date"], first["document_text"]),
                         ("https://viprecprod.ad.umanitoba.ca/default.aspx?REQ_ID=52554", "2026-12-23", "2026-12-30", "You will help students with their work."))

    def test_the_full_posting_behind_a_summary(self):
        """MD of Greenview: the job's page is a summary that links to the whole posting as a PDF."""
        url = "https://town.example/job/lifeguard/"
        link = '<p>Lifeguard summary.</p><a href="https://elsewhere.example/a.pdf">x</a> <a href="/files/lifeguard.pdf">CLICK HERE TO SEE THE FULL POSTING</a>'
        data = {"@type": "JobPosting", "title": "LIFEGUARD 2", "description": link, "identifier": {"value": "https://dev.example/?p=25851"}}
        page = f'<script type="application/ld+json">{json.dumps(data)}</script>'
        self.assertEqual(schema_jobs.linked_posting(page, url), "https://town.example/files/lifeguard.pdf")
        self.assertIsNone(schema_jobs.parse_job_page(page)["source_job_id"])                 # an address is not a job number
        source = {"id": "x", "company": "Town", "url": "https://town.example/jobs/", "sitemap_url": "https://town.example/s.xml",
                  "job_path": "/job/", "linked_posting": True}
        sitemap = f"<urlset><url><loc>{url}</loc><lastmod>2026-12-17</lastmod></url></urlset>"
        asked = []

        def fetch(u, **kw):
            asked.append(u)
            if u.endswith(".pdf"):
                if self.pdf_error:
                    raise FetchError(self.pdf_error)
                return Fetched(u, u, 200, "application/pdf", b"%PDF", "sha", NOW)
            return Fetched(u, u, 200, "text/html", (sitemap if u.endswith(".xml") else page).encode(), "sha", NOW)
        whole = schema_jobs.pdf_to_text
        schema_jobs.pdf_to_text = lambda body: ("Wage: $30.12 to $36.40 per hour", 1)
        try:
            for error, text, problem in (("", "Wage: $30.12 to $36.40 per hour", None), ("expected a PDF but got a Word file", "Lifeguard summary.", None),
                                         ("HTTP 503", None, "HTTP 503")):
                self.pdf_error = error
                with tempfile.TemporaryDirectory() as tmp:
                    result = schema_jobs.fetch_source(source, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
                    if text is None:                      # read again in the next run, never saved half
                        self.assertNotEqual(result.status, "ok")
                        continue
                    self.assertIn(text, result.postings[0]["document_text"])
                    self.assertTrue(result.postings[0]["document_text"].startswith("Lifeguard summary."))
        finally:
            schema_jobs.pdf_to_text = whole
        self.assertNotIn("https://elsewhere.example/a.pdf", asked)


if __name__ == "__main__":
    unittest.main()
