"""Quick browser check of the job board, the way it is published (about a minute).

    python e2e/board_check.py              # needs: pip install playwright && python -m playwright install chromium

Builds the site from the saved jobs (scripts/build_site.py, with a test passkey), serves it on this machine, and uses it in
Chromium at desktop and phone sizes: no passkey, the list, search, the employer filter, the hiring map, opening a posting with its text, a
posting without text, the back link and an old list.html#/job/ link. Then it makes sure the board stays smooth as it grows and
on slow computers (e2e/growth.py). Screenshots and a summary go to e2e-output/.
Exits 1 if any check fails."""
import functools
import http.server
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import threading
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from e2e import growth  # noqa: E402

OUT = ROOT / "e2e-output"
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("ok   " if ok else "FAIL ") + name + (f"  ({detail})" if detail and not ok else ""), flush=True)


def build_site(out: Path) -> dict:
    spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build_site.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.build(out)


def serve(folder: Path):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/"


def shows(page, count) -> bool:
    """Whether the list comes to this many jobs. The count follows a moment after the first jobs of an answer."""
    return growth.until(page, f"document.getElementById('count').textContent.split(' ')[0] === '{count}'", 10)


def wait_for_jobs(page):
    page.wait_for_selector(".row", state="attached", timeout=20000)
    check("no passkey is asked for", page.locator("input[type=password]").count() == 0)


def advanced_filter(pg, everything):
    """Keywords joined by AND and OR, in Job Lens. Their counts must add up, and agree with the search bar."""
    def count():
        """The count once it has stood still for a moment: it follows shortly after the jobs."""
        said, same = "", 0
        for _ in range(100):
            pg.wait_for_timeout(100)
            now = pg.inner_text("#count")
            same = same + 1 if now == said and now[:1].isdigit() and "checking" not in now else 0
            said = now
            if same == 10:
                break
        return int(said.split()[0])

    def ask(*keywords):
        pg.click("#lens")
        pg.click("#clear")
        for n, (how, word) in enumerate(keywords):
            if n:
                pg.click("#addOr" if how == "or" else "#addAnd")
            pg.locator("#keywords input").nth(n).fill(word)
        said = pg.inner_text("#keywordsRead")
        pg.click("#apply")
        return count(), said

    def search(text):
        pg.fill("#q", text)
        pg.wait_for_timeout(300)
        found = count()
        pg.fill("#q", "")
        pg.wait_for_timeout(300)
        return found
    nurse, truck, both = search("nurse"), search("truck"), search("nurse truck")
    check("a keyword finds what the search bar finds", 0 < nurse < everything and ask(("", "nurse"))[0] == nurse)
    check("AND needs both keywords", ask(("", "nurse"), ("and", "truck"))[0] == both)
    either = ask(("", "nurse"), ("or", "truck"))[0]
    check("OR needs either keyword", either == nurse + truck - both, f"{either}, {nurse} + {truck} - {both} expected")
    mixed, said = ask(("", "nurse"), ("or", "truck"), ("and", "night"))
    check("AND and OR together", said == "Jobs that mention (nurse or truck) and night." and 0 < mixed < either, f"{said} {mixed} of {either}")
    check("each part shows as a chip", pg.locator("#chips button").all_inner_texts()[:2] == ["nurse or truck", "night"])
    pg.reload()
    wait_for_jobs(pg)
    check("the keywords survive a reload", count() == mixed)
    pg.click("#lens")
    check("and Job Lens shows them again", pg.inner_text("#keywordsRead") == said and pg.locator("#keywords input").count() == 3)
    check("Job Lens counts them too", growth.until(pg, f"document.getElementById('apply').textContent.replace(/[^0-9]/g, '') === '{mixed}'", 15),
          pg.inner_text("#apply"))
    pg.locator(".join").nth(1).get_by_text("OR").click()
    check("AND turns into OR", pg.inner_text("#keywordsRead") == "Jobs that mention nurse or truck or night.")
    pg.locator("#addOr").scroll_into_view_if_needed()
    pg.screenshot(path=str(OUT / "board-advanced.png"))
    pg.click("#clear")
    pg.click("#apply")
    check("clearing them brings every job back", shows(pg, everything), pg.inner_text("#count"))


def hiring_map(pg, shown):
    """The map pins confirmed towns only. The jobs without one are behind the "Unconfirmed location" switch, off until someone asks."""
    number = lambda text: int(re.sub(r"\D", "", text) or 0)
    unsure, off = sum(bool(j["unsure"]) for j in shown), sum(not any(j["regions"].values()) for j in shown)
    switch, groups = pg.locator("#mapUnsure"), pg.locator("#mapList .map-location.unsure")
    pg.click("#map")
    pg.wait_for_selector("#mapList .map-location", timeout=30000)
    check("the map says how many jobs are on it", number(pg.inner_text("#mapSummary").split(" in ")[0]) == len(shown) - off, pg.inner_text("#mapSummary"))
    check("the unconfirmed switch is off at first and shows its count", not switch.is_checked() and number(pg.inner_text("#mapUnsureCount")) == unsure,
          pg.inner_text("#mapUnsureCount"))
    check("a note says how many jobs are not shown", number(pg.inner_text("#mapOmitted")) == off and "not shown" in pg.inner_text("#mapOmitted")
          and not groups.count(), pg.inner_text("#mapOmitted"))
    switch.focus()
    pg.keyboard.press("Space")
    names = groups.locator("span:nth-child(2)").all_inner_texts()
    names = [n.split("\n")[0] for n in names]
    check("the switch lists provinces, then Remote and Canada", switch.is_checked() and names[-2:] == ["Remote", "Canada"] and names[:-2] == sorted(names[:-2]), names)
    check("a province's unconfirmed jobs do not look like a town", growth.until(pg, "document.querySelector('.map-point.unsure')", 5)
          and pg.evaluate("getComputedStyle(document.querySelector('.map-point.unsure span')).borderStyle") == "dashed")
    province = pg.locator(".map-point.unsure").first
    named = province.get_attribute("aria-label").split(" · ")[0]
    province.click()
    check("a province's dashed count opens its jobs", pg.inner_text("#mapTown") == named, named)
    pg.click("#mapBack")
    groups.first.click()
    check("each unconfirmed job says why", pg.locator("#mapList a").count() > 0 and pg.locator("#mapList a").count() == pg.locator("#mapList .map-why").count())
    pg.click("#mapBack")
    pg.click("#mapEmployers")
    check("the switch stays on in the Employers view", switch.is_checked() and groups.count() == len(names))
    pg.click("#mapJobs")
    pg.click("#closeMap")
    pg.reload()
    wait_for_jobs(pg)
    shows(pg, len(shown))
    pg.click("#map")
    pg.wait_for_selector("#mapList .map-location", timeout=30000)
    check("the map remembers the switch", switch.is_checked() and groups.count() == len(names))
    pg.locator("#mapUnsure").uncheck()
    check("off again, the list has towns only", not groups.count())
    pg.click("#closeMap")


def taken_down(browser, base, site, shown, errors):
    """Jobs on the note of the owner's computer leave the list, also on a page that is open, and come back when they are off it."""
    first, second = shown[0], next(j for j in shown if j["source"] != shown[0]["source"])
    others = sum(j["source"] == second["source"] for j in shown)
    note = site / "gone.json"

    def write(gone, silent=()):
        note.write_text(json.dumps({"made": "x", "gone": gone, "silent": list(silent)}), encoding="utf-8")
    write({first["source"]: [first["key"]], "nobody": ["x"], "odd": 5})
    pg = browser.new_page(viewport={"width": 1280, "height": 900})
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.clock.install()
    pg.goto(base + "#/job/" + quote(first["key"], safe=""))
    pg.clock.run_for(3000)
    wait_for_jobs(pg)

    def comes_to(count):
        for _ in range(60):
            pg.clock.run_for(1000)
            if pg.inner_text("#count").split(" ")[0] == str(count):
                return True
            pg.wait_for_timeout(100)
        return False
    check("a job that was taken down is not in the list", comes_to(len(shown) - 1), pg.inner_text("#count"))
    check("and its page says so", "no longer listed" in pg.inner_text("#pane"), pg.inner_text("#pane")[:80])
    many = shown[:len(shown) // 5 + 60]
    write({}, [second["source"]] if others <= len(shown) // 10 else [])
    pg.clock.run_for(6 * 60000)
    check("it is back when it is off the note, and an employer without a signal is hidden",
          comes_to(len(shown) - (others if others <= len(shown) // 10 else 0)), pg.inner_text("#count"))
    write({s: [j["key"] for j in many if j["source"] == s] for s in {j["source"] for j in many}})
    pg.clock.run_for(6 * 60000)
    check("a note that hides far too many jobs hides none", comes_to(len(shown)), pg.inner_text("#count"))
    note.unlink()
    pg.close()


def main():
    from playwright.sync_api import sync_playwright
    OUT.mkdir(exist_ok=True)
    site = Path(tempfile.mkdtemp()) / "site"
    data = build_site(site)
    for name in ("index.html", "list.html"):       # the note of jobs that were taken down comes from this machine, not from the real one
        file = site / name
        file.write_text(file.read_text(encoding="utf-8").replace("https://raw.githubusercontent.com/jologuevarra555-hue/job-inbox/gone/", ""),
                        encoding="utf-8")
    httpd, base = serve(site)
    # the page hides a job once its closing date has passed on the device's own clock, so pick jobs still open here
    today = date.today().isoformat()
    shown = [j for j in data["jobs"] if not j["closing_date"] or j["closing_date"] >= today]
    without = next((j for j in shown if not j["description"]), None)
    # a job, and the word of its title that the fewest postings above it in the list have, in their text too: with a common one ("account",
    # "commercial") the job can stand below the rows that are drawn at first, so then the next job is taken
    for n, with_text in enumerate(shown):
        if len(with_text["description"]) <= 400 or (with_text["closing_date"] or "9") <= today:
            continue
        words = sorted(set(re.findall(r"[^\W\d_]{4,}", with_text["title"].lower())) or {with_text["title"].split()[0].lower()})
        above = Counter(w for j in shown[:n] for w in words if w in f"{j['title']} {j['company']} {j['description']}".lower())
        word = min(words, key=above.__getitem__)
        if above[word] < 15:
            break
    with sync_playwright() as p:
        chrome = {"executable_path": os.environ["CHROME_PATH"]} if os.environ.get("CHROME_PATH") else {}
        browser = p.chromium.launch(**chrome)

        # desktop
        pg = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(base)
        wait_for_jobs(pg)
        rows = pg.locator(".row").count()
        check("the list shows jobs", rows > 0, f"{rows} rows")
        check("the header names every job and employer", f"{data['count']} open jobs from {len(data['sources'])} employers"
              in pg.inner_text("#made"), pg.inner_text("#made"))
        check("desktop preview matches the selected row",
              pg.inner_text(".post h2") in pg.inner_text(".row.sel .t"))
        pg.select_option("#region", "AB")
        check("quick location filter", pg.locator("#chips").is_visible() and pg.input_value("#region") == "AB")
        pg.locator("#chips button").first.click()
        check("removing the province restores all jobs", not pg.input_value("#region") and shows(pg, len(shown)), pg.inner_text("#count"))
        theme = pg.evaluate("getComputedStyle(document.documentElement).colorScheme")
        pg.click("#theme")
        pg.reload()
        wait_for_jobs(pg)
        check("theme choice survives reload", pg.evaluate("getComputedStyle(document.documentElement).colorScheme") != theme)
        pg.click("#theme")
        pg.fill("#q", word)
        pg.wait_for_timeout(400)
        titles = pg.locator(".row .t").all_text_contents()       # inner texts are empty for cards off the screen (glass.css)
        check("search finds the job by a word of its title", any(with_text["title"] in t for t in titles), word)
        pg.fill("#q", "")
        pg.click("#lens")
        chosen = next(s for s in data["sources"] if s["id"] == with_text["source"])
        same = {s["id"] for s in data["sources"] if s["name"] == chosen["name"]}         # an employer may have several feeds
        kind = {s["id"]: s["category"] for s in data["sources"]}
        pg.click("#choose")
        pg.fill("#lookup", chosen["name"])
        employer = pg.locator(".employer", has=pg.get_by_text(chosen["name"], exact=True)).locator("input")
        found = employer.count()
        pg.click(f'#sectorTabs [data-tab="{chosen["category"]}"]')
        own = employer.count()
        pg.click(f'#sectorTabs [data-tab="{"private" if chosen["category"] == "public" else "public"}"]')
        other = employer.count()
        pg.click('#sectorTabs [data-tab=""]')
        check("the employer search covers all categories, or only the one pressed", (found, own, other, employer.count()) == (1, 1, 0, 1),
              f"{found} in all, {own} in its own, {other} in another")
        employer.check()
        pg.click("#applyPicked")
        pg.wait_for_timeout(300)
        n = sum(1 for j in shown if j["source"] in same)
        check("the employer filter shows that employer's jobs", pg.locator(".row").count() == min(n, 60),
              f"{pg.locator('.row').count()} rows, {n} expected")
        pg.click("#lens")
        pg.click("#clear")
        pg.click("#choose")
        pg.click("#pickAll")
        pg.fill("#lookup", chosen["name"])
        employer.uncheck()
        pg.click("#applyPicked")
        check("everyone except one employer", shows(pg, len(shown) - n), pg.inner_text("#count"))
        for category in ("public", "private", "nonprofit"):
            pg.click("#lens")
            pg.click("#clear")
            pg.check(f'#sectors [data-sector="{category}"]')
            pg.click("#apply")
            check(f"the {category} employers' jobs", shows(pg, sum(kind[j["source"]] == category for j in shown)), pg.inner_text("#count"))
        pg.click("#lens")
        pg.click("#clear")
        pg.click("#apply")
        pg.click("#lens")
        pg.select_option("#province", "AB")
        check("province narrows municipalities", not pg.locator('#place option[value="ON|Ottawa"]').count())
        pg.select_option("#place", "AB|Edmonton")
        pg.click("#apply")
        local = sum("Edmonton" in j["regions"].get("AB", []) for j in shown)
        check("town search defaults to confirmed matches", shows(pg, local), pg.inner_text("#count"))
        pg.click("#lens")
        pg.check("#includeUnconfirmed")
        pg.click("#apply")
        expected = sum("Edmonton" in j["regions"].get("AB", []) or bool(j["unsure"]) and "AB" in (j["unsure"].partition(":")[2] or "AB")
                       for j in shown)
        check("optional multi-site jobs count only once", shows(pg, expected), pg.inner_text("#count"))
        pg.click("#lens")
        pg.click("#clear")
        check("clearing filters resets unconfirmed locations", not pg.is_checked("#includeUnconfirmed"))
        pg.click("#apply")
        hiring_map(pg, shown)
        advanced_filter(pg, len(shown))
        # Stars need a Google sign-in. This test site has no sign-in set up, so tapping a star explains that and
        # stars nothing, and stars an older version kept in the browser are cleared on load.
        notices = []
        pg.once("dialog", lambda d: (notices.append(d.message), d.dismiss()))
        pg.locator(".rows .star").first.click()
        pg.wait_for_timeout(300)
        check("a star needs a Google sign-in", bool(notices) and "Google sign-in" in notices[0], notices)
        check("nothing is starred when signed out", pg.inner_text("#saved") == "0")
        pg.evaluate("key => localStorage.setItem('jf-board', JSON.stringify({sort: 'closing', stars: [key]}))", shown[0]["key"])
        pg.click("#library")
        pg.reload()
        pg.wait_for_selector("#calendar")
        check("browser stars are cleared on reload", pg.locator(".rows .star").count() == 0)
        check("old stars are removed from the browser", "stars" not in pg.evaluate("localStorage.getItem('jf-board')"))
        check("the starred page asks for a sign-in", "Sign in with Google" in pg.inner_text("main"))
        pg.click("#explore")
        pg.goto(base + "#/job/" + quote(with_text["key"], safe=""))
        pg.wait_for_selector(".post h2")
        check("a posting opens with its title", pg.inner_text(".post h2") == with_text["title"], pg.inner_text(".post h2"))
        # the posting text is published apart from the list (text/NN.json) and fills in a moment after the posting opens
        pg.wait_for_selector(".post .text, .post .notice", timeout=15000)
        text = pg.inner_text(".post .text") if pg.locator(".post .text").count() else ""
        check("the posting text is shown", len(text) > 300, f"{len(text)} characters")
        check("there is a link to the employer site", pg.locator(".post a.btn.primary").get_attribute("href") == with_text["url"])
        pg.screenshot(path=str(OUT / "board-desktop.png"))
        if without:
            pg.goto(base + "#/job/" + quote(without["key"], safe=""))
            pg.wait_for_selector(".post h2")
            check("a posting without text says so and links out", "can’t be shown here" in pg.inner_text(".post"))
        french = next((j for j in shown if j.get("lang") == "fr" and j["description"]), None)
        if french:
            pg.goto(base + "#/job/" + quote(french["key"], safe=""))
            pg.wait_for_selector(".post .langbar .lang")
            check("a French posting is marked French", pg.inner_text(".post .langbar .lang") == "French")
            pg.wait_for_selector(".post .text", timeout=15000)
            original = pg.inner_text(".post .text")
            pg.click(".post .translate")
            pg.wait_for_selector(".langnote:has-text('Automatic translation')", timeout=90000)
            english = pg.inner_text(".post .text")
            check("a French posting is translated to English", " the " in english and english != original, english[:200])
            pg.screenshot(path=str(OUT / "board-translated.png"))
            pg.click(".post .translate")
            check("and shown in French again", pg.inner_text(".post .text") == original)
            check("an English one is not", all(not j.get("lang") for j in shown if j["key"] == with_text["key"])
                  or with_text.get("lang") == "fr")
        taken_down(browser, base, site, shown, errors)
        check("no script errors", not errors, "; ".join(errors[:3]))

        # phone, and an old list.html link
        ph = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        ph.goto(base + "list.html#/job/" + quote(with_text["key"], safe=""))
        wait_for_jobs(ph)
        ph.wait_for_selector(".post h2")
        check("an old list.html link opens its job on a phone", ph.inner_text(".post h2") == with_text["title"])
        check("on a phone the list is hidden while reading", not ph.locator(".listcol").is_visible())
        wide = ph.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        check("nothing is wider than the phone screen", wide)
        ph.screenshot(path=str(OUT / "board-phone-posting.png"))
        ph.click(".back")
        ph.wait_for_timeout(300)
        check("the back link returns to the list", ph.locator(".listcol").is_visible())
        ph.screenshot(path=str(OUT / "board-phone-list.png"))
        ph.set_viewport_size({"width": 320, "height": 680})
        check("small phone list fits", ph.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
        if ph.locator(".row").count() > 4:
            link = ph.locator(".row").nth(4)
            link.scroll_into_view_if_needed()
            position = ph.evaluate("scrollY")
            link.click()
            ph.click(".back")
            ph.wait_for_selector(".row")
            check("returning to results keeps the reading position", abs(ph.evaluate("scrollY") - position) < 3)
        ph.close()
        pg.close()

        growth.learns(browser, base, check)
        growth.tabs(browser, base, check)
        growth.instant(browser, base, check)
        growth.many(browser, base, check)
        growth.moves(browser, base, check)
        growth.mends(browser, base, check)
        with_scrollbars = p.chromium.launch(ignore_default_args=["--hide-scrollbars"], **chrome)
        growth.steady(with_scrollbars, base, check)
        with_scrollbars.close()
        growth.published_again(browser, base, check)
        larger = site.parent / "larger"
        shutil.copytree(site, larger, ignore=shutil.ignore_patterns("text", "search", "board", "*.json", "translate-*"))
        growth.rehearse(browser, data, base, larger, serve, check)
        browser.close()
    httpd.shutdown()
    shutil.rmtree(site.parent)

    failed = [r for r in results if not r[1]]
    lines = [f"### Job board check: {len(results) - len(failed)} of {len(results)} passed", ""]
    lines += [f"- {'✅' if ok else '❌'} {name}" + (f" ({detail})" if detail and not ok else "") for name, ok, detail in results]
    (OUT / "board-summary.md").write_text("\n".join(lines) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
