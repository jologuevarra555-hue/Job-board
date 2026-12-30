// ui/smooth.js on made-up devices: does it find out what each one needs, remember it, and give effects back?
// Run by tests/test_smooth.py, or: node --test tests/smooth.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const code = readFileSync(new URL("../ui/smooth.js", import.meta.url), "utf8");
const DAY = 864e5;

// A visitor's browser with its own clock. `draw(off, kind, n)`: the time between two pictures, given the effects that are off.
function browser(draw) {
  const kept = new Map();
  let today = Date.UTC(2026, 11, 23);
  return {
    kept,
    days(n) { today += n * DAY; },
    known: () => JSON.parse(kept.get("jf-smooth") || "null"),
    visit({ seconds = 40, scrolls = [], taps = [], still = false, hidden = () => false, storage = true } = {}) {
      let now = 0, drawn = 0, pictures = [], timers = [], ids = 0;
      const classes = new Set(["new-look"]), heard = {}, history = [];
      const scrolling = () => scrolls.some(([from, to]) => now >= from && now <= to);
      const classList = { contains: c => classes.has(c), add: c => classes.add(c), toggle: (c, on) => { on ? classes.add(c) : classes.delete(c); history.push((on ? "-" : "+") + c.slice(5)); } };
      const off = () => [...classes].filter(c => c.startsWith("save-")).map(c => c.slice(5));
      const box = {
        document: { documentElement: { classList }, get hidden() { return hidden(now); }, querySelector: () => null },
        localStorage: { getItem: k => { if (!storage) throw new Error("off"); return kept.get(k) ?? null; }, setItem: (k, v) => { if (!storage) throw new Error("off"); kept.set(k, v); } },
        matchMedia: () => ({ matches: still }), performance: { now: () => now }, Date: { now: () => today + now },
        requestAnimationFrame: f => pictures.push(f), setTimeout: (f, ms) => { timers.push({ id: ++ids, at: now + ms, f }); return ids; },
        clearTimeout: id => { timers = timers.filter(t => t.id !== id); }, addEventListener: (type, f) => { heard[type] = f; },
        MutationObserver: class { observe() {} },
        PerformanceObserver: class { constructor(f) { heard.taps = f; } observe() {} },
      };
      vm.runInNewContext(code, box);
      const start = off();
      const due = taps.map(([at, late], n) => ({ at, entry: { interactionId: n + 1, startTime: at, duration: typeof late === "function" ? late : () => late } }));
      while (now < seconds * 1000) {
        now += draw(off(), scrolling() ? "scroll" : "rest", ++drawn);
        for (const t of timers.filter(t => t.at <= now)) { timers = timers.filter(x => x !== t); t.f(); }
        if (scrolling()) heard.scroll({ target: box.document });
        while (due[0]?.at <= now) { const { entry } = due.shift(); heard.taps({ getEntries: () => [{ ...entry, duration: entry.duration(off()) }] }); }
        const drawing = pictures;
        pictures = [];
        for (const f of drawing) f(now);
      }
      return { start, end: off(), history };
    },
  };
}
const SLOW = 33.4, FAST = 16.7;

test("a device that is smooth keeps every effect", () => {
  const b = browser(() => FAST);
  assert.deepEqual(b.visit({ scrolls: [[9000, 12000]] }), { start: [], end: [], history: [] });
  assert.equal(b.known(), null);
});

test("only the effect that slows the device down goes, and the next visit starts without it", () => {
  for (const [guilty, order] of [["glass", 1], ["sky", 2], ["helpers", 3], ["extras", 4]]) {
    const b = browser(off => off.includes(guilty) ? FAST : SLOW), first = b.visit();
    assert.deepEqual(first.end, [guilty]);
    assert.equal(first.history.filter(h => h.startsWith("-")).length, order);          // one at a time, until it was found
    const second = b.visit();
    assert.deepEqual([second.start, second.end, second.history], [[guilty], [guilty], []]);
  }
});

test("effects that are slow together all go", () => {
  const b = browser(off => 17 + 10 * (4 - off.length));                              // 57, 47, 37, 27, 17
  assert.deepEqual(b.visit().end.sort(), ["extras", "glass", "helpers", "sky"]);
});

test("where nothing helps (a phone saving its battery draws 30 a second) everything stays, and it isn't tried again at once", () => {
  const b = browser(() => SLOW);
  assert.deepEqual(b.visit().end, []);
  assert.deepEqual(b.visit().history, []);
  b.days(2);
  assert.ok(b.visit().history.length > 0);                                             // but it is, another day
});

test("a moment of being busy is not a slow device", () => {
  const b = browser((off, kind, n) => n > 180 && n < 230 ? 60 : FAST);
  assert.deepEqual(b.visit().history, []);
});

test("trouble that shows only while scrolling is found while scrolling", () => {
  const b = browser((off, kind) => kind === "scroll" && !off.includes("glass") ? SLOW : FAST);
  const scrolls = [10, 14, 18, 22, 26].map(s => [s * 1000, s * 1000 + 2500]);
  assert.deepEqual(b.visit({ scrolls }).end, ["glass"]);
  b.days(2);
  assert.deepEqual(b.visit().history, []);                                             // at rest says nothing about it
  assert.deepEqual(b.visit({ scrolls }).end, ["glass"]);
});

test("an effect is given back when the device can take it again", () => {
  let better = false;
  const b = browser(off => better || off.includes("glass") ? FAST : SLOW);
  b.visit();
  better = true;
  assert.deepEqual(b.visit().end, ["glass"]);                                          // not on the same day
  b.days(1.1);
  assert.deepEqual(b.visit().end, []);
  assert.deepEqual(b.visit().start, []);
});

test("and goes again, for longer each time, when it can't", () => {
  const b = browser(off => off.includes("glass") ? FAST : SLOW);
  b.visit();
  for (const wait of [2, 4, 8, 16, 30, 30]) {
    b.days(b.known().wait + .1);
    const v = b.visit();
    assert.deepEqual([v.history, v.end, b.known().wait], [["+glass", "-glass"], ["glass"], wait]);
  }
});

test("reduced motion has no moving sky to stop", () => {
  const b = browser(() => SLOW);
  assert.ok(!b.visit({ still: true }).history.some(h => h.endsWith("sky")));
});

test("a page in the background is not measured, and storage that is off or damaged does no harm", () => {
  assert.deepEqual(browser(() => 1000).visit({ hidden: () => true }).history, []);
  assert.deepEqual(browser(off => off.includes("glass") ? FAST : SLOW).visit({ storage: false }).end, ["glass"]);
  for (const damaged of ["{", "null", "7", '{"off":"x","gain":{"glass":"a"},"wait":"soon","next":1e99}', '{"off":["<b>"]}']) {
    const b = browser(() => FAST);
    b.kept.set("jf-smooth", damaged);
    assert.deepEqual(b.visit().end.filter(s => s !== "glass"), []);
  }
});

const every = (from, to, late) => Array.from({ length: Math.floor((to - from) / 1000) }, (_, n) => [from + n * 1000, late]);

test("taps that keep being answered late switch effects off until they are quick, though the pictures are smooth", () => {
  const b = browser(() => FAST), late = off => off.includes("extras") ? 90 : 320;
  const first = b.visit({ taps: every(6000, 30000, late) });
  assert.deepEqual(first.end.sort(), ["extras", "helpers"]);                           // the helpers' waiting goes first
  assert.deepEqual(b.visit({ taps: every(6000, 20000, late) }).history, []);           // remembered
  b.days(1.1);
  assert.deepEqual(b.visit({ taps: every(6000, 20000, 60) }).end, []);                 // given back, and not needed any more
});

test("one late tap, or those while the page is still loading, change nothing", () => {
  const b = browser(() => FAST);
  assert.deepEqual(b.visit({ taps: [[500, 900], [1000, 900], [2000, 900], [3000, 900], [9000, 500], [12000, 40], [15000, 40]] }).history, []);
});

test("what went because of slow taps goes again, for longer, when they are slow again", () => {
  const b = browser(() => FAST), taps = every(6000, 9000, 400);
  assert.deepEqual(b.visit({ taps }).end, ["helpers"]);
  b.days(1.1);
  assert.deepEqual([b.visit({ taps }).end, b.known().wait], [["helpers"], 2]);
});
