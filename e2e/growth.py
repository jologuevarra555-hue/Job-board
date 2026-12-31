"""Will the board stay smooth as it grows? Part of e2e/board_check.py, so it runs by itself after every change to the app.

    rehearse(browser, data, folder, serve, check)    the site as it would be with four times today's jobs, used in Chromium: no
                                                     action may freeze the page for long, or for much longer than it does today
    learns(browser, base, check)                     ui/smooth.js in a real browser: on a computer that one effect slows down, that
                                                     effect goes, the others stay, and the next visit starts without it
    steady(browser, base, check)                     opening and closing Job Lens leaves the page behind it where it is, also where
                                                     scrollbars take up room (`browser`: one that shows them)
    tabs(browser, base, check)                      a slow computer: the tabs on the employers' screen, pressed one after another
    instant(browser, base, check)                   signed in (a stand-in): stars and Tracker steps change at the tap, not after a helper
    moves(browser, base, check)                     a slow computer: dragging and zooming the map never freezes and never shows an empty edge
    mends(browser, base, check)                     files that do not come, faults in a script, damaged settings: the page puts it right
    published_again(browser, base, check)            the site is published again while a page is open: the page notices when it
                                                     needs a file, and changes to the new list by itself

A failure here means a visitor would feel it later, not that the site is slow now: look for something that goes through all of
the jobs at once (ui/board.js explains how it is done instead) or for a file that grows with the board (pipeline/site_data.py).
"""
import json
import time
from pathlib import Path

from pipeline.site_data import publish

TIMES = 4
MOST = 400_000             # about what GitHub Pages has room for (pipeline/site_data.py SITE_LIMIT)
SLOW = 4                   # the browser is slowed down this many times, to about the speed of a cheap phone
FREEZE = 400               # thousandths of a second at that speed, so about 100 on an ordinary computer
GROWS = 150                # how much longer than today's a freeze may be with that many jobs
WATCH = """window.freezes = []; new PerformanceObserver(l => { for (const e of l.getEntries()) freezes.push(e.duration); })
           .observe({type: "longtask", buffered: true});"""


def until(page, expression: str, timeout=30) -> bool:
    """Waits until this is true on the page; False if it never is. (Playwright's wait_for_function needs eval, which the site's
    security rules forbid.)"""
    end = time.monotonic() + timeout
    while not page.evaluate(expression):
        if time.monotonic() > end:
            return False
        page.wait_for_timeout(40)
    return True


def _use(browser, base: str) -> dict:
    """{what was done: the longest time the page was frozen, in thousandths of a second}"""
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.add_init_script(WATCH)
    page.context.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": SLOW})
    errors, found = [], {}
    page.on("pageerror", lambda e: errors.append(str(e)))

    def step(name, act, done, rest=250):
        page.evaluate("freezes.length = 0")
        act()
        if not until(page, done):
            errors.append(f"{name} did not finish")
        page.wait_for_timeout(rest)
        found[name] = round(page.evaluate("Math.max(0, ...freezes)"))
    jobs = "Number(document.getElementById('count').textContent.split(' ')[0])"
    page.goto(base)
    until(page, f"{jobs} > 0 && !document.querySelector('.boot')", 60)
    found["loading"] = round(page.evaluate("Math.max(0, ...freezes)"))
    total = page.evaluate(jobs)
    page.wait_for_timeout(1500)
    step("a freeze made on purpose", lambda: page.evaluate(
        "setTimeout(() => { const until = performance.now() + 200; while (performance.now() < until); }, 0)"), "true")
    if found.pop("a freeze made on purpose") < 190:
        errors.append("freezes are not being measured, so this check says nothing")
    step("searching", lambda: page.fill("#q", "nurse"), f"{jobs} > 0 && {jobs} < {total} && !/checking/.test(document.getElementById('count').textContent)")
    step("clearing the search", lambda: page.fill("#q", ""), f"{jobs} === {total}")
    step("sorting by new posts", lambda: page.select_option("#sort", "new"), "document.querySelectorAll('.row').length > 0", rest=600)
    step("choosing a province", lambda: page.select_option("#region", "ON"), f"{jobs} > 0 && {jobs} < {total}")
    step("opening Job Lens", lambda: page.click("#lens"), "/Show \\d/.test(document.getElementById('apply').textContent)")
    step("choosing employers", lambda: page.click("#choose"), "document.querySelectorAll('#companies .employer').length > 20", rest=600)
    step("looking up an employer", lambda: page.fill("#lookup", "c"),
         "(rows => rows.length > 0 && rows.every(e => /c/i.test(e.textContent.normalize('NFD'))))([...document.querySelectorAll('#companies .employer span')])", rest=600)
    page.click("#pickBack")
    page.click("#cancel")
    page.evaluate("""document.querySelector(".rows").addEventListener("click", () => {
        const at = performance.now(); addEventListener("hashchange", () => { window.waited = performance.now() - at; }, {once: true}); }, {once: true})""")
    page.locator(".row").nth(1).click()
    if not until(page, "window.waited < 150", 5):              # on the slowed-down browser; the fox once made it wait 250 and more
        errors.append(f"a tapped job did not open at once: {page.evaluate('window.waited')} ms")
    page.wait_for_selector(".post .text", timeout=15000)
    page.close()
    return {"freezes": found, "errors": errors, "jobs": total}


def rehearse(browser, data: dict, today: str, folder: Path, serve, check):
    """`today`: the address of the site as it is now; `folder`: where the larger one goes (the page itself is copied from it)."""
    times = max(2, min(TIMES, MOST // max(1, data["count"])))
    # Only the beginning of each posting: it makes the same lists of words and files, in a fraction of the time.
    jobs = [{**j, "key": j["key"] + (f"~{n}" if n else ""), "description": j["description"][:400]} for j in data["jobs"] for n in range(times)]
    folder.mkdir(exist_ok=True)
    publish({**data, "jobs": jobs, "count": len(jobs)}, folder, packed=True)
    httpd, later = serve(folder)
    try:
        for attempt in range(3):                 # a busy test computer gets another chance
            now, then = _use(browser, today), _use(browser, later)
            slow = {name: (now["freezes"][name], ms) for name, ms in then["freezes"].items()
                    if ms > FREEZE or ms > now["freezes"][name] + GROWS}
            if not slow:
                break
        print(f"     longest freezes now {now['freezes']}, with {then['jobs']} jobs {then['freezes']}", flush=True)
        check(f"it stays smooth with {times} times as many jobs", not slow, f"now, then: {slow}")
        check("and works without script errors (with its files packed)", not then["errors"], then["errors"][:2])
    finally:
        httpd.shutdown()


def learns(browser, base: str, check):
    context = browser.new_context(viewport={"width": 1000, "height": 700})
    # a computer that draws the header's live blur slowly: 25 pictures a second with it, as many as it can without
    context.add_init_script("""const draw = window.requestAnimationFrame.bind(window);
        window.requestAnimationFrame = f => document.documentElement?.classList.contains("save-glass") ? draw(f)
            : setTimeout(() => draw(f), 24);""")
    page = context.new_page()
    page.goto(base)
    off = "[...document.documentElement.classList].filter(c => c.startsWith('save-')).join()"
    until(page, "JSON.parse(localStorage.getItem('jf-smooth') || '{}').next > 0", 60)
    check("a slow effect is switched off by itself, and only that one", page.evaluate(off) == "save-glass", page.evaluate(off))
    check("the header is still easy to read then", page.evaluate(
        "getComputedStyle(document.querySelector('.top')).backdropFilter") == "none")
    page.reload()
    page.wait_for_selector(".rows .row", state="attached")
    check("the next visit starts with what was learned", page.evaluate(off) == "save-glass", page.evaluate(off))
    context.close()


def steady(browser, base: str, check):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.goto(base)
    page.wait_for_selector(".sky-air > *", state="attached")
    until(page, "document.querySelector('.rows .row') && !document.querySelector('.boot')")
    page.wait_for_timeout(1500)
    where = "[...document.querySelectorAll('.top, .controls, .rows .row')].slice(0, 3).map(e => Math.round(e.getBoundingClientRect().left * 10))"
    check("this browser shows its scrollbar", page.evaluate("innerWidth > document.documentElement.clientWidth"))
    before = page.evaluate(where)
    page.evaluate("document.querySelector('.sky-air').firstElementChild.id = 'the-same-sky'")
    page.click("#lens")
    page.wait_for_timeout(700)
    check("the page does not jump when Job Lens opens", page.evaluate(where) == before, f"{before}, then {page.evaluate(where)}")
    check("and holds still behind it", page.evaluate(
        "document.getAnimations().filter(a => a.playState === 'running' && a.effect.target?.closest('.sky')).length") == 0)
    page.click("#cancel")
    page.wait_for_timeout(700)
    check("nor when it closes", page.evaluate(where) == before, f"{before}, then {page.evaluate(where)}")
    check("the sky was not drawn anew for it", page.evaluate("!!document.getElementById('the-same-sky')"))
    check("and moves again", page.evaluate(
        "document.getAnimations().some(a => a.playState === 'running' && a.effect.target?.closest('.sky'))"))
    page.close()


def tabs(browser, base: str, check):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.add_init_script(WATCH)
    page.context.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": SLOW})
    page.goto(base)
    until(page, "document.querySelector('.rows .row') && !document.querySelector('.boot')")
    page.click("#lens")
    page.click("#choose")
    page.wait_for_timeout(1500)
    page.evaluate("freezes.length = 0")
    tab = page.locator("#sectorTabs button")
    for n in (1, 2, 0, 1, 2, 3, 0):
        tab.nth(n).click()
    page.wait_for_timeout(500)
    worst = page.evaluate("Math.max(0, ...freezes)")
    check("going from one category of employers to another never freezes the page", worst <= FREEZE / 2, worst)
    rows = "document.querySelectorAll('#companies .employer').length"
    until(page, f"{rows} > 0")
    check("only the employers near the screen are drawn", page.evaluate(rows) <= 200, page.evaluate(rows))
    # to the very end, a screen at a time: every employer comes by once, in order, with none left out
    seen = page.evaluate("""async () => {
        const list = document.getElementById("companies"), seen = [], had = new Set();
        for (;;) {
            for (const row of list.querySelectorAll(".employer")) {
                const key = row.querySelector("input").dataset.employer;
                if (!had.has(key)) { had.add(key); seen.push(key); }
            }
            const before = list.scrollTop;
            list.scrollTop += list.clientHeight;
            await new Promise(done => requestAnimationFrame(() => setTimeout(done, 0)));
            if (list.scrollTop === before) return {seen: seen.length,
                said: +document.getElementById("summary").textContent.replace(/[^0-9]/g, "")};
        }
    }""")
    check("scrolling to the end shows every employer", seen["seen"] == seen["said"] > 0, seen)
    page.close()


SIGNED_IN = """export function connect(config, onStars, onStages) {
  const keys = new Set(), stages = {}, soon = () => new Promise(done => setTimeout(() => done(true), 1500));      // saving takes a while
  const tell = () => { onStars([...keys], true); onStages({...stages}, "ready"); };
  setTimeout(tell, 0);
  return {inDrive: () => false, keepCopies: soon,
    toggle(key, on) { on ? keys.delete(key) : keys.add(key); tell(); return soon(); },
    setStage(key, entry) { if (entry) stages[key] = entry; else delete stages[key]; tell(); return soon(); }};
}"""


def instant(browser, base: str, check):
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page, errors = context.new_page(), []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/account.js*", lambda route: route.fulfill(content_type="text/javascript", body=SIGNED_IN))
    page.add_init_script("""new MutationObserver((_, seen) => { if (document.documentElement) { seen.disconnect();
        document.documentElement.dataset.project = "stand-in"; } }).observe(document, {childList: true});
        window.taps = []; addEventListener("click", () => {
          const at = performance.now(), before = now(); let n = 0;
          const look = () => { if (now() !== before) taps.push(performance.now() - at); else if (n++ < 300) setTimeout(look, 4); };
          setTimeout(look, 0);
        }, true);
        const now = () => document.getElementById("saved").textContent + document.getElementById("trackerBoard").textContent;""")
    page.goto(base)
    until(page, "document.querySelectorAll('.rows .star').length > 3 && document.getElementById('syncStatus').textContent !== 'Connecting…'")
    page.wait_for_timeout(2500)                            # the helpers are awake and could come
    for n in (0, 1, 2):
        page.locator(".rows .star").nth(n).click()
    check("quick stars all count", until(page, "document.getElementById('saved').textContent === '3'", 2), page.inner_text("#saved"))
    page.locator(".rows .star").nth(2).click()
    check("and one tapped again goes", until(page, "document.getElementById('saved').textContent === '2'", 2), page.inner_text("#saved"))
    page.goto(base + "#/tracker")
    until(page, "document.querySelectorAll('.tk-card .go').length === 2")
    check("a Tracker step's card glides to its place, and a tap meanwhile still counts", page.evaluate("""(() => {
        document.querySelector(".tk-card .go").click();
        const r = document.querySelector(".tk-tabs button").getBoundingClientRect();
        return [...document.querySelectorAll(".tk-card")].some(card => card.getAnimations().length)
            && !!document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2).closest(".tk-tabs"); })()"""))
    check("the step moved its card", until(page, "document.querySelectorAll('.tk-card.stage-applied').length === 1", 2))
    page.locator(".tk-card.stage-preparing .go").first.click()
    check("and the next one too", until(page, "document.querySelectorAll('.tk-card.stage-applied').length === 2", 2))
    until(page, "taps.length === 6", 2)
    taps = [round(t) for t in page.evaluate("taps")]
    check("stars and Tracker steps change at the tap", len(taps) == 6 and max(taps) < 150, taps)     # waiting for a helper took 250 and more
    page.wait_for_timeout(1500)                            # the beaver comes after it all
    check("without script errors", not errors, errors[:3])
    context.close()


def many(browser, base: str, check):
    """A Tracker with 300 applications: as quick as a small one, and none of them missing."""
    page, errors = browser.new_page(viewport={"width": 1280, "height": 900}), []
    page.on("pageerror", lambda e: errors.append(str(e)))
    filled = SIGNED_IN.replace("  setTimeout(tell, 0);", """  for (let n = 0; n < 300; n++) stages["gone/" + n] = {stage: ["preparing", "applied", "interview", "accepted", "rejected"][n % 5],
    title: "Job " + n, employer: "Employer " + n % 9, updated: "2026-01-" + (10 + n % 19), applied: n % 5 ? "2026-02-" + (10 + n % 19) : "",
    interviews: n === 297 ? ["2099-01-05"] : []};
  setTimeout(tell, 0);""")
    assert filled != SIGNED_IN
    page.route("**/account.js*", lambda route: route.fulfill(content_type="text/javascript", body=filled))
    page.add_init_script(WATCH + """new MutationObserver((_, seen) => { if (document.documentElement) { seen.disconnect();
        document.documentElement.dataset.project = "stand-in"; } }).observe(document, {childList: true});""")
    page.goto(base + "#/tracker")
    until(page, "document.querySelectorAll('.tk-card').length > 5", 30)
    page.wait_for_timeout(2500)
    slow = page.context.new_cdp_session(page)
    slow.send("Emulation.setCPUThrottlingRate", {"rate": SLOW})
    page.wait_for_timeout(500)
    count = "document.querySelector('.tk-tabs .stage-%s b').textContent"
    page.evaluate("freezes.length = 0")
    page.locator(".tk-card .go").first.click()
    check("a step in a Tracker of 300 counts", until(page, count % "applied" + " === '61'", 3))
    page.wait_for_timeout(700)
    page.locator(".tk-tabs .stage-interview").click()
    page.wait_for_timeout(500)
    page.locator(".tk-tabs .stage-all").click()
    page.wait_for_timeout(700)
    froze = round(page.evaluate("Math.max(0, ...freezes)"))
    check("steps and tabs in it do not freeze the page", froze < 300, f"{froze} ms")       # 600 to 1,300 when each tap made every card again
    slow.send("Emulation.setCPUThrottlingRate", {"rate": 1})
    page.locator(".tk-agenda button", has_text="Job 297").click()       # its card is far below what is made at first
    check("the calendar still finds a card far down", until(page, """[...document.querySelectorAll('.tk-card.flash')].some(card => {
        const r = card.getBoundingClientRect(); return /Job 297$/.test(card.querySelector('.t').textContent) && r.top > 0 && r.bottom < innerHeight; })""", 5))
    check("an interview's label is as wide as its words", page.evaluate("""(() => { const pill = document.querySelector(".tk-card.flash .tk-rounds .pill"), r = pill.getBoundingClientRect();
        return [...pill.querySelectorAll("span, b")].every(part => { const p = part.getBoundingClientRect(); return p.left >= r.left && p.right <= r.right; }); })()"""))
    page.evaluate("scrollTo(0, 0)")
    for _ in range(60):
        page.evaluate("scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(50)
    order = page.evaluate("""[...document.querySelectorAll(".tk-card")].map(card => ["preparing", "applied", "interview", "accepted", "rejected"]
        .findIndex(stage => card.classList.contains("stage-" + stage)))""")
    names = page.evaluate("new Set([...document.querySelectorAll('.tk-card .t')].map(t => t.textContent)).size")
    check("scrolling down shows every application, in order", len(order) == names == 300 and order == sorted(order), f"{len(order)} cards, {names} jobs")
    check("without script errors", not errors, errors[:3])
    page.close()


def moves(browser, base: str, check):
    ready = "!document.getElementById('map').disabled && document.querySelector('.row')"
    page, errors = browser.new_page(viewport={"width": 1280, "height": 900}), []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script(WATCH + """window.seen = [];
        window.look = () => { if (!window.seen) return;
            const map = document.getElementById("mapCanvas").getBoundingClientRect(), drawn = document.getElementById("mapScene").getBoundingClientRect();
            seen.push(Math.max(drawn.left - map.left, map.right - drawn.right, drawn.top - map.top, map.bottom - drawn.bottom) > 1);
            requestAnimationFrame(look); };""")
    page.goto(base)
    until(page, ready)
    page.click("#map")
    if not until(page, "document.querySelector('.map-point')", 30):      # hardly any jobs: nothing to move
        return page.close()
    page.wait_for_timeout(1500)
    page.context.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": SLOW})
    box = page.locator("#mapCanvas").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    def drag():
        for way in (1, -1, 1):
            page.mouse.move(x - way * 230, y - way * 90)
            page.mouse.down()
            for i in range(1, 26):
                page.mouse.move(x - way * 230 + way * 460 * i / 25, y - way * 90 + way * 180 * i / 25)
                page.wait_for_timeout(12)
            page.mouse.up()

    def zoom():
        for way in (-120, 120):
            for _ in range(8):
                page.mouse.wheel(0, way)
                page.wait_for_timeout(50)
        for button in ("#zoomIn", "#zoomOut"):
            page.click(button)
            page.wait_for_timeout(300)

    for name, act, before in (("dragging the map", drag, None), ("zooming it", zoom, None), ("dragging the heat map", drag, "#mapHeat")):
        if before:
            page.click(before)
        page.wait_for_timeout(600)
        page.evaluate("freezes.length = seen.length = 0; look()")
        act()
        page.wait_for_timeout(500)
        froze, empty = page.evaluate("[Math.round(Math.max(0, ...freezes)), seen.filter(Boolean).length / seen.length]")
        page.evaluate("window.seen = null")
        page.wait_for_timeout(60)
        page.evaluate("window.seen = []")
        check(f"{name} does not freeze the page", froze < 120, f"{froze} ms")        # 130 to 350 when the page drew it all itself
        check(f"{name} shows no empty edges", empty < .1, f"{empty:.0%} of the time")
    check("the map moves without script errors", not errors, errors[:3])
    page.close()

    # where the background script cannot run, the page draws the map itself
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.route("**/streets.js*", lambda route: route.abort())
    page.goto(base)
    until(page, ready)
    page.click("#map")
    check("without its background script the map is still drawn", until(page, "document.querySelector('.map-point') && document.getElementById('mapGround').width > 500", 30))
    page.close()


def mends(browser, base: str, check):
    # 1. the connection drops: each file fails before it comes
    page, asked, errors = browser.new_page(viewport={"width": 1280, "height": 900}), {}, []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def dropped(route):
        url = route.request.url
        if url.endswith("/map.js"):              # some browsers never ask again under an address that failed once: as if all did so
            return route.abort()
        url = url.split("?")[0]
        asked[url] = asked.get(url, 0) + 1
        if asked[url] <= (1 if "/board.json" in url or "/map.js" in url else 2):
            return route.abort()
        route.continue_()
    page.route(lambda url: any(part in url for part in ("/board.json", "/board/", "/text/", "/search/", "/map.js")), dropped)
    page.goto(base)
    ready = "/^\\d+ jobs/.test(document.getElementById('count').textContent) && !document.querySelector('.boot')"
    check("the jobs come by themselves after a lost connection", until(page, ready, 40), page.inner_text("#made"))
    page.locator(".row").nth(1).click()
    check("so does a posting", until(page, "document.querySelector('.post .text')", 20))
    page.fill("#q", "nurse")
    check("and what the search needs", until(page, "/matching “nurse”$/.test(document.getElementById('count').textContent)", 20), page.inner_text("#count"))
    until(page, "!document.getElementById('map').disabled")
    page.click("#map")
    check("and the map", until(page, "document.querySelector('.map-point') || /No matching/.test(document.getElementById('mapStatus').textContent)", 20),
          page.inner_text("#mapStatus"))
    check("without script errors", not errors, errors[:2])
    page.close()

    # part of the list stays away longer than the page asks for it at once
    page, away = browser.new_page(viewport={"width": 1280, "height": 900}), [True]
    page.route("**/board/*.json*", lambda route: route.abort() if away[0] else route.continue_())
    page.goto(base)
    if page.evaluate("fetch('board.json').then(r => r.json()).then(b => (b.parts || []).length)"):
        said = "document.getElementById('made').textContent"
        check("with a part of the jobs missing, the others show and it says so",
              until(page, f"/Trying again/.test({said}) && document.querySelector('.rows .row')", 20), page.inner_text("#made"))
        away[0] = False
        page.evaluate("dispatchEvent(new Event('online'))")
        check("and they join by themselves", until(page, f"/^\\d+ open jobs/.test({said})", 20), page.inner_text("#made"))
        page.wait_for_timeout(1000)                        # the count follows a moment after the jobs
        counted = page.inner_text("#count")
        page.reload()                                      # with nothing missing (the total in the header would be wrong here after midnight)
        check("every one of them", until(page, f"/^\\d+ open jobs/.test({said}) && document.getElementById('count').textContent === {json.dumps(counted)}", 20),
              counted + " / " + page.inner_text("#count"))
    page.close()

    # 2. a decoration that keeps failing goes, and the board stays
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    page.route("**/critters.js*", lambda route: route.fulfill(content_type="text/javascript",
               body="addEventListener('click', () => { throw new Error('made on purpose'); }); throw new Error('made on purpose');"))
    page.goto(base)
    until(page, ready)
    page.locator(".row").nth(2).click()
    check("a helper that keeps failing is taken away", until(page, "document.documentElement.classList.contains('gone-helpers')", 5))
    check("and the job opens all the same", until(page, "location.hash.includes('/job/') && document.querySelector('.post h2')", 10))
    page.reload()
    until(page, ready)
    check("the next visit does without it", not page.evaluate("!!document.querySelector('script[src*=\"critters.js\"]')"))
    context.close()

    # 3. a fault in the board itself, and settings that are damaged
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    page.add_init_script("""if (!localStorage.getItem("jf-board"))
        localStorage.setItem("jf-board", '{"filters":{"include":7,"types":null,"keywords":"x","province":{}},"sort":3}');""")
    page.goto(base)
    check("damaged settings do not stop the board", until(page, ready, 30), page.inner_text("#made"))
    page.evaluate("""document.getElementById("rows").replaceChildren();
        window.dispatchEvent(new ErrorEvent("error", {message: "made on purpose", filename: new URL("ui/board.js", location.href).href}))""")
    check("after a fault the list is drawn afresh", until(page, "document.querySelectorAll('.rows .row').length > 0", 5))
    context.close()


def published_again(browser, base: str, check):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.goto(base)
    until(page, "/^\\d+ jobs/.test(document.getElementById('count').textContent)")

    def newer(route):
        body = json.loads(route.fetch().body())
        body["stamp"] = "newer0000000"
        if "sources" in body:
            body["columns"]["title"] = ["Newly published job"] + body["columns"]["title"][1:]
            body["columns"]["closing_date"] = [[None], [0] * len(body["columns"]["title"])]
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
    page.route("**/*.json*", lambda route: newer(route) if any(p in route.request.url for p in ("/board.json", "/board/", "/search/"))
               else route.continue_())
    page.fill("#q", "nurse")
    until(page, "/matching “nurse”$/.test(document.getElementById('count').textContent)")
    page.fill("#q", "newly published")
    found = until(page, "document.querySelector('.row .t')?.textContent === 'Newly published job'", 10)
    check("a page left open changes to the newly published list by itself", found, page.inner_text("#count"))
    page.close()
