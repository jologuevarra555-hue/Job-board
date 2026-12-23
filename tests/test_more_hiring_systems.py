"""BambooHR (Hamilton), Jobvite (EPCOR), Avature (National Bank) and ADP Workforce Now (Markham, Moncton) readers, with
pages shaped like the real ones checked on 2026-12-21. Nothing here touches the network."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import locations
from pipeline.fetch import Fetched
from pipeline.sources import ADAPTERS, adp_wfn, avature, bamboohr, jobvite


def fake(pages):
    asked = []

    def get(url, **kw):
        asked.append(url)
        for key, body in pages.items():
            if key in url:
                return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-21T00:00:00+00:00")
        raise AssertionError(f"unexpected request {url}")
    return get, asked


def run(module, source, pages):
    get, asked = fake(pages)
    with tempfile.TemporaryDirectory() as tmp:
        r = module.fetch_source(source, tmp, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None)
        f = Path(tmp) / "raw" / source["id"] / "postings.json"
        saved = {p["source_job_id"]: p for p in json.loads(f.read_text())["postings"]} if f.exists() else {}
    return r, saved, asked


class Registered(unittest.TestCase):
    def test_registered(self):
        for name, mod in (("bamboohr", bamboohr), ("jobvite", jobvite), ("avature", avature), ("adp_wfn", adp_wfn)):
            self.assertIs(ADAPTERS[name], mod)
        for sid, city in (("hamilton", "Hamilton ON"), ("markham", "Markham ON"), ("moncton", "Moncton NB")):
            self.assertEqual(locations.LOCAL[sid], city)


class BambooHR(unittest.TestCase):
    SRC = {"id": "hamilton", "company": "City of Hamilton", "url": "https://cityofhamilton.bamboohr.com/careers"}

    def test_list_and_detail(self):
        listing = json.dumps({"result": [{"id": "2189", "jobOpeningName": "Change Lead", "departmentLabel": "CMO",
                                          "employmentStatusLabel": "Temporary, Full-Time",
                                          "location": {"city": "Hamilton", "state": "Ontario"}}]})
        detail = json.dumps({"result": {"jobOpening": {
            "jobOpeningName": "Change Lead", "description": "<p>Lead change.</p><p>Closing Date: January 9, 2027</p>",
            "compensation": "$105,334.32 - $131,667.90 /annual", "datePosted": "2026-06-30",
            "location": {"city": "Hamilton", "state": "Ontario"}}}})
        r, saved, asked = run(bamboohr, self.SRC, {"/careers/2189/detail": detail, "/careers/list": listing})
        self.assertEqual(r.status, "ok", r.message)
        job = saved["2189"]
        self.assertEqual(job["posting_url"], "https://cityofhamilton.bamboohr.com/careers/2189")
        self.assertIn("Lead change.", job["document_text"])
        self.assertEqual(job["structured"]["closing_date"], "2027-01-09")
        self.assertEqual(job["structured"]["salary_text"], "$105,334.32 - $131,667.90 /annual")
        self.assertEqual(asked, ["https://cityofhamilton.bamboohr.com/careers/list",
                                 "https://cityofhamilton.bamboohr.com/careers/2189/detail"])

    def test_changed_list_is_an_error(self):
        r, _, _ = run(bamboohr, self.SRC, {"/careers/list": "<html>Not found</html>"})
        self.assertEqual(r.status, "parse_failed")


JV_LIST = """<html><div class="jv-page-body"><table class="jv-job-list">
<tr><td><a href="/epcor/job/aaa1">Engineer</a></td><td>Edmonton, Alberta</td></tr>
<tr><td><a href="/epcor/job/bbb2">Water Operator</a></td><td>Lexington, Texas</td></tr>
<tr><td><a href="/epcor/job/ccc3">Manager, Safety</a></td><td>2 Locations</td></tr>
<tr><td><a href="/epcor/job/ddd4">US Tax Lead</a></td><td>2 Locations</td></tr></table></div></html>"""


def jv_job(title, *places):
    locs = [{"@type": "Place", "address": {"addressLocality": c, "addressRegion": r, "addressCountry": k}}
            for c, r, k in places]
    ld = {"@type": "JobPosting", "title": title, "datePosted": "2026-12-07", "employmentType": "Permanent Full Time",
          "jobLocation": locs}
    return (f'<html><script type="application/ld+json">{json.dumps(ld)}</script><h2 class="jv-header">{title}</h2>'
            f'<div class="jv-job-detail-description"><p>About {title}. Closes: January 15, 2027</p></div></html>')


class Jobvite(unittest.TestCase):
    SRC = {"id": "epcor", "company": "EPCOR", "url": "https://jobs.jobvite.com/epcor/jobs"}

    def test_only_jobs_in_canada(self):
        pages = {"/epcor/jobs": JV_LIST, "/job/aaa1": jv_job("Engineer", ("Edmonton", "Alberta", "Canada")),
                 "/job/ccc3": jv_job("Manager, Safety", ("Edmonton", "Alberta", "Canada"),
                                     ("Tempe", "Arizona", "United States")),
                 "/job/ddd4": jv_job("US Tax Lead", ("Phoenix", "Arizona", "United States"),
                                     ("Austin", "Texas", "United States"))}
        r, saved, asked = run(jobvite, self.SRC, pages)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(set(saved), {"aaa1", "ccc3"})
        self.assertIn("2 job(s) outside Canada", r.message)
        self.assertFalse(any("bbb2" in u for u in asked))             # a US place in the list: page never opened
        self.assertEqual(sum("ccc3" in u for u in asked), 1)           # opened once to check, then reused
        self.assertEqual(saved["aaa1"]["structured"]["closing_date"], "2027-01-15")
        self.assertIn("Edmonton, Alberta", saved["ccc3"]["structured"]["location"])

    def test_a_job_number_is_not_a_place(self):
        row = '<tr><td><a href="/epcor/job/{}">{}</a></td>{}</tr>'
        html = ('<table class="jv-job-list">' + row.format("aaa1", "Nurse", "<td>ReqID: 45618</td>")
                + row.format("aaa2", "Cook", "<td>ReqID: 45619</td><td>Trenton, Ontario</td>")
                + row.format("aaa3", "Clerk", "<td>Sarnia, Ontario</td>") + "</table>")
        self.assertEqual([r["location"] for r in jobvite.parse_list(html, self.SRC)], [None, "Trenton, Ontario", "Sarnia, Ontario"])

    def test_where(self):
        self.assertEqual(jobvite.where("Regina, Saskatchewan"), "canada")
        self.assertEqual(jobvite.where("Edmonton, AB"), "canada")
        self.assertEqual(jobvite.where("Round Rock, Texas"), "abroad")
        self.assertIsNone(jobvite.where("2 Locations"))
        self.assertIsNone(jobvite.where("Toronto, CA"))                # CA could be California or Canada: look


def av_row(jid, title, place):
    return (f'<tr><th><a href="https://emplois.bnc.ca/en_CA/careers/JobDetail/X/{jid}">{title}</a></th>'
            f"<td>{place}</td><td>Hybrid</td></tr>")


class Avature(unittest.TestCase):
    SRC = {"id": "nationalbank", "company": "National Bank of Canada",
           "url": "https://emplois.bnc.ca/en_CA/careers/SearchJobs"}

    def test_pages_and_jobs(self):
        page0 = ('<html><p>1-20 of 3</p><table class="table table--jobs">' + av_row(1, "Advisor", "Montreal, Quebec")
                 + av_row(2, "Trader", "New York, New York") + "</table></html>")
        page1 = ('<html><p>21-21 of 3</p><table class="table table--jobs">'
                 + av_row(3, "Analyst", "2 possible locations") + "</table></html>")

        def job(jid):
            return ('<html><div class="article__content__view__field"><div class="article__content__view__field__label">'
                    f'Job number</div><div class="article__content__view__field__value">{jid}</div></div>'
                    '<div class="article__content__view__field"><div class="article__content__view__field__label">'
                    'Type of Contract</div><div class="article__content__view__field__value">Permanent</div></div>'
                    '<div class="article__content__view__field"><p>Location(s): Montreal, Toronto</p>'
                    "<p>You will analyse things.</p></div></html>")
        pages = {"jobOffset=0": page0, "jobOffset=20": page1, "JobDetail/X/1": job(1), "JobDetail/X/3": job(3)}
        r, saved, asked = run(avature, self.SRC, pages)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(set(saved), {"1", "3"})
        self.assertIn("1 job(s) outside Canada", r.message)
        self.assertIn("You will analyse things.", saved["1"]["document_text"])
        self.assertEqual(saved["3"]["structured"]["location"], "Montreal, Toronto")
        self.assertEqual(saved["1"]["structured"]["location"], "Montreal, Quebec")
        self.assertFalse(any("qtvc" in u for u in asked))

    def test_wrong_job_page_is_an_error(self):
        with self.assertRaises(avature.ParseError):
            avature.parse_job('<div class="article__content__view__field"><div class="article__content__view__field'
                              '__label">Job number</div><div class="article__content__view__field__value">9</div></div>',
                              "1")

    def test_french_only_posting_has_a_title(self):
        # The English list leaves a French-only posting's link empty; the address and the job page still name it.
        rows, _ = avature.parse_list(
            '<p>of 1</p><table class="table--jobs"><tr><th><a href="https://emplois.bnc.ca/en_CA/careers/JobDetail/'
            '39921-CONSEILLER-EN-GESTION-DE-PATRIMOINE/37564"> </a></th><td>Montreal</td></tr></table>')
        self.assertEqual(rows[0]["title"], "39921 CONSEILLER EN GESTION DE PATRIMOINE")
        job = avature.parse_job(
            '<h2 class="title title--11 fw--500">39921 - CONSEILLER EN GESTION DE PATRIMOINE</h2>'
            '<div class="article__content__view__field"><div class="article__content__view__field__label">Job number'
            '</div><div class="article__content__view__field__value">37564</div></div>', "37564")
        self.assertEqual(job["title"], "39921 - CONSEILLER EN GESTION DE PATRIMOINE")


class AdpWorkforceNow(unittest.TestCase):
    SRC = {"id": "markham", "company": "City of Markham", "cid": "c-1", "ccId": "19000101_000001",
           "url": "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid=c-1"}

    @staticmethod
    def req(item, title, lo=0.0, hi=18.31):
        return {"itemID": item, "clientRequisitionID": item.split("_")[1], "requisitionTitle": title,
                "postDate": "2026-12-20T10:00:00",
                "payGradeRange": {"minimumRate": {"amountValue": lo}, "maximumRate": {"amountValue": hi}},
                "customFieldGroup": {"codeFields": [{"nameCode": {"codeValue": "SalaryType"}, "shortName": "Hourly"}]},
                "requisitionLocations": [{"address": {"cityName": "MARKHAM",
                                                      "countrySubdivisionLevel1": {"codeValue": "ON"}}}]}

    def test_pages_and_detail(self):
        p0 = json.dumps({"jobRequisitions": [self.req("92_1", "Maintenance")], "meta": {"totalNumber": 2}})
        p1 = json.dumps({"jobRequisitions": [self.req("92_2", "Planner", 40.0, 50.0)], "meta": {"totalNumber": 2}})
        d1 = json.dumps({**self.req("92_1", "Maintenance"),
                         "requisitionDescription": "<p>Fix things.</p><p>Deadline: January 10, 2027</p>"})
        d2 = json.dumps({**self.req("92_2", "Planner", 40.0, 50.0), "requisitionDescription": "<p>Plan.</p>"})
        pages = {"job-requisitions/92_1?": d1, "job-requisitions/92_2?": d2, "$skip=0": p0, "$skip=1": p1}
        r, saved, asked = run(adp_wfn, self.SRC, pages)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(set(saved), {"1", "2"})
        one = saved["1"]
        self.assertTrue(one["posting_url"].endswith("cid=c-1&ccId=19000101_000001&jobId=92_1&lang=en_CA"))
        self.assertEqual(one["structured"]["location"], "Markham, ON")
        self.assertEqual(one["structured"]["salary_text"], "Up to $18.31 an hour")
        self.assertEqual(one["structured"]["closing_date"], "2027-01-10")
        self.assertEqual(saved["2"]["structured"]["salary_text"], "$40.00 to $50.00 an hour")
        self.assertTrue(all(u.startswith("https://workforcenow.adp.com/mascsr/default/careercenter/public/")
                            for u in asked))

    def test_town_names(self):
        town = lambda name: adp_wfn._place({"requisitionLocations": [{"address": {"cityName": name, "countrySubdivisionLevel1": {"codeValue": "NL"}}}]})
        self.assertEqual([town("ST. JOHN&apos;S"), town("ST. JOHN'S"), town("GANDER")], ["St. John's, NL", "St. John's, NL", "Gander, NL"])

    def test_skipped_titles_are_never_read(self):
        p0 = json.dumps({"jobRequisitions": [self.req("92_1", "Support Home Contractor - North"), self.req("92_2", "Cook")],
                         "meta": {"totalNumber": 2}})
        pages = {"job-requisitions/92_2?": json.dumps({**self.req("92_2", "Cook"), "requisitionDescription": "<p>Cook.</p>"}),
                 "$skip=0": p0}
        r, saved, asked = run(adp_wfn, {**self.SRC, "skip_titles": "support home contractor"}, pages)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(set(saved), {"2"})
        self.assertNotIn("The list showed", r.message)                 # the list was read whole
        self.assertFalse([u for u in asked if "92_1?" in u])

    def test_an_employer_that_posts_in_french_only(self):
        p0 = json.dumps({"jobRequisitions": [self.req("92_1", "Commis")], "meta": {"totalNumber": 1}})
        pages = {"job-requisitions/92_1?": json.dumps({**self.req("92_1", "Commis"), "requisitionDescription": "<p>Trier.</p>"}),
                 "$skip=0": p0}
        r, saved, asked = run(adp_wfn, {**self.SRC, "lang": "fr_CA"}, pages)
        self.assertEqual(r.status, "ok", r.message)
        self.assertTrue(all("lang=fr_CA&locale=fr_CA" in u for u in asked))
        self.assertTrue(saved["1"]["posting_url"].endswith("&lang=fr_CA"))

    def test_jobs_posted_in_french_only_are_read_too(self):
        def listing(total, *jobs):
            return json.dumps({"jobRequisitions": [self.req(*j) for j in jobs], "meta": {"totalNumber": total}})
        cook, clerk, driver = ("92_1", "Cook"), ("92_2", "Commis"), ("92_3", "Chauffeur")
        pages = {"job-requisitions/92_1?cid=c-1&ccId=19000101_000001&lang=en_CA":
                     json.dumps({**self.req(*cook), "requisitionDescription": "<p>Cook.</p>"}),
                 "job-requisitions/92_2?cid=c-1&ccId=19000101_000001&lang=fr_CA":
                     json.dumps({**self.req(*clerk), "requisitionDescription": "<p>Trier.</p>"}),
                 "job-requisitions/92_3?cid=c-1&ccId=19000101_000001&lang=fr_CA":
                     json.dumps({**self.req(*driver), "requisitionDescription": "<p>Livrer.</p>"}),
                 "lang=en_CA&locale=en_CA&$top=20&$skip=0": listing(1, cook),
                 "lang=fr_CA&locale=fr_CA&$top=20&$skip=0": listing(3, ("92_1", "Cuisinier"), clerk),   # Cook, in both
                 "lang=fr_CA&locale=fr_CA&$top=20&$skip=2": listing(3, driver)}
        r, saved, asked = run(adp_wfn, self.SRC, pages)
        self.assertEqual(r.status, "ok", r.message)
        self.assertNotIn("The list showed", r.message)
        self.assertEqual({k: (p["title"], p["posting_url"][-5:]) for k, p in saved.items()},
                         {"1": ("Cook", "en_CA"), "2": ("Commis", "fr_CA"), "3": ("Chauffeur", "fr_CA")})
        self.assertFalse([u for u in asked if "lang=en_US" in u])
        pages["lang=fr_CA&locale=fr_CA&$top=20&$skip=2"] = listing(3)                                  # one it states is not shown
        r, saved, asked = run(adp_wfn, self.SRC, pages)
        self.assertIn("The list showed 3 of the 4 jobs it states.", r.message)

    def test_an_empty_list_is_looked_up_in_the_other_languages(self):
        none = json.dumps({"jobRequisitions": [], "meta": {"totalNumber": 0}})
        some = json.dumps({"jobRequisitions": [self.req("92_1", "Cook")], "meta": {"totalNumber": 1}})
        pages = {"job-requisitions/92_1?": json.dumps({**self.req("92_1", "Cook"), "requisitionDescription": "<p>Cook.</p>"}),
                 "lang=en_CA": none, "lang=fr_CA": none, "lang=en_US": some}
        r, saved, asked = run(adp_wfn, self.SRC, pages)
        self.assertEqual(r.status, "ok", r.message)
        self.assertTrue(saved["1"]["posting_url"].endswith("&lang=en_US"))
        r, saved, asked = run(adp_wfn, self.SRC, {"job-requisitions?": none})
        self.assertEqual(r.status, "no_postings_found")
        self.assertEqual([u.partition("&lang=")[2][:5] for u in asked], ["en_CA", "fr_CA", "en_US"])
        r, saved, asked = run(adp_wfn, {**self.SRC, "lang": "fr_CA"}, {"job-requisitions?": none})
        self.assertEqual(len(asked), 1)                                # a language that was given is the only one asked


if __name__ == "__main__":
    unittest.main()


class CovenantOnAhsPlatform(unittest.TestCase):
    """Covenant Health's careers site is the AHS platform on its own host; /jobs/search makes a fresh search address."""

    def test_links_on_each_host(self):
        from pipeline.sources import ahs_careers
        cov = "https://careers.covenanthealth.ca/jobs/search/1"
        self.assertEqual(ahs_careers.job_link("https://careers.covenanthealth.ca/jobs/chaplain-609871", cov),
                         ("https://careers.covenanthealth.ca/jobs/chaplain-609871", "609871"))
        self.assertIsNone(ahs_careers.job_link("https://careers.albertahealthservices.ca/jobs/x-1", cov))
        self.assertIsNone(ahs_careers.job_link("https://example.com/jobs/x-1", "https://example.com/jobs/search/1"))

    def test_follows_the_fresh_search_address(self):
        from pipeline.sources import ahs_careers
        row = ('<div class="job_list_row"><a class="job_link" href="https://careers.covenanthealth.ca/jobs/{s}-{n}">'
               '{s}</a><span class="location">Covenant Zone, Camrose, St. Mary\'s Hospital</span></div>')
        page = ('<div id="job_results_list_hldr"><span class="total_results">2</span>{}</div>')
        asked = []

        def get(url, **kw):
            asked.append(url)
            if url.endswith("/jobs/search"):
                body, final = page.format(row.format(s="chaplain", n=6098)), "https://careers.covenanthealth.ca/jobs/search/77"
            elif url.endswith("/jobs/search/77/page2"):
                body, final = page.format(row.format(s="cook", n=6099)), url
            else:
                body, final = "<html><h1>Job</h1></html>", url
            return Fetched(url, final, 200, "text/html", body.encode(), "sha", "2026-12-21T00:00:00+00:00")
        src = {"id": "covenant", "company": "Covenant Health", "url": "https://careers.covenanthealth.ca/jobs/search"}
        with tempfile.TemporaryDirectory() as tmp:
            r = ahs_careers.fetch_source(src, tmp, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual(r.status, "ok", r.message)
        self.assertIn("https://careers.covenanthealth.ca/jobs/search/77/page2", asked)
