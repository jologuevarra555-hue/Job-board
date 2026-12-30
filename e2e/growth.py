"""Will the board stay smooth as it grows? Part of e2e/board_check.py, so it runs by itself after every change to the app.

    rehearse(browser, data, folder, serve, check)    the site as it would be with four times today's jobs, used in Chromium: no
                                                     action may freeze the page for long, or for much longer than it does today
    learns(browser, base, check)                     ui/smooth.js in a real browser: on a computer that one effect slows down, that
                                                     effect goes, the others stay, and the next visit starts without it
    steady(browser, base, check)                     opening and closing Job Lens leaves the page behind it where it is, also where
                                                     scrollbars take up room (`browser`: one that shows them)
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
    step("looking up an employer", lambda: page.fill("#lookup", "c"), "!!document.querySelector('#companies h3')", rest=600)
    page.click("#pickBack")
    page.click("#cancel")
    page.locator(".row").nth(1).click()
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
