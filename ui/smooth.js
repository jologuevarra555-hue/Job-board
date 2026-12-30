// Keeps the page smooth on the device it is on, by itself, and learns what that device needs.
//
// Every computer and phone is slow at something else. So nothing is guessed: while the page is used, this measures the time
// between the pictures it draws (at rest, and whenever it is scrolled). When that is too long twice in a row, one costly
// effect is switched off, the same thing is measured again, and how much it helped is remembered. That goes on until the
// page is smooth or nothing is left to try; whatever turned out not to help is switched back on. The next visit starts with
// what was learned. Since devices, browsers and this site change, an effect is given back now and then to see whether the
// page stays smooth with it: after a day, and later the more often it had to go again.
// The same goes for taps: when the page keeps being slow to answer them, an effect goes at once, whatever the pictures say.
// (What goes wrong instead of slowly is put right by ui/care.js.)
//
// An effect that is off is a class on <html> ("save-glass" ...) that the files drawing it look for:
//     glass     the header's live blur (glass.css: denser glass instead)
//     sky       the sky's motion and the aurora (glass.css, sky.js: the same sky, standing still)
//     helpers   stars and Tracker steps waiting for the beaver, and the helpers' fidgeting (critters.js: they come after the tap instead)
//     extras    the large soft shadows, and cards and buttons gliding when touched (glass.css: flat, and at once)
// To add one, give it a class like these and put it in SAVERS. All of this stays in the visitor's browser (localStorage).
(() => {
  "use strict";
  const SAVERS = ["glass", "sky", "helpers", "extras"];   // in the order they are tried where nothing is known yet
  const FOR_TAPS = ["helpers", "extras", "glass", "sky"]; // and where it is the taps that are slow
  const LATE = 200, TAPS = 6;                             // a tap answered later than this is slow; three of the last six are too many
  const SMOOTH = 21, ROUGH = 25;                          // thousandths of a second from one picture to the next: about 48 and 40 a second
  const HELPS = .06;                                      // an effect that makes less difference than this may stay
  const PICTURES = 50, DAY = 864e5, KEY = "jf-smooth";
  const root = document.documentElement, still = matchMedia("(prefers-reduced-motion: reduce)");

  // ---------- while a dialog is open ----------
  // The page behind it holds still, on every device: the class "covered" on <html> stops the sky (glass.css) and the helpers
  // (critters.js), which would otherwise be drawn anew behind it all the time and slow the dialog down.
  const cover = () => root.classList.toggle("covered", !!document.querySelector("dialog[open]"));
  new MutationObserver(cover).observe(root, { subtree: true, attributes: true, attributeFilter: ["open"] });

  // ---------- what is known about this device ----------
  // {off: the effects switched off, gain: {effect: how much smoother it is without}, kind: {effect: how that was measured},
  //  wait: days until the next try, next: when}
  const known = { off: [], gain: {}, kind: {}, wait: 1, next: 0 };
  try {
    const saved = JSON.parse(localStorage.getItem(KEY)) || {};
    known.off = SAVERS.filter(s => saved.off?.includes(s));
    for (const s of SAVERS) if (Number.isFinite(saved.gain?.[s])) { known.gain[s] = saved.gain[s]; known.kind[s] = ["scroll", "inside", "tap"].includes(saved.kind?.[s]) ? saved.kind[s] : "rest"; }
    known.wait = Math.min(Math.max(1, +saved.wait || 1), 30);
    known.next = Math.min(+saved.next || 0, Date.now() + 30 * DAY);
  } catch (e) { /* nothing known yet, or storage is off: learned again each visit */ }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(known)); } catch (e) { /* this visit only */ } };
  const later = () => { known.next = Date.now() + known.wait * DAY; };
  const isOff = s => known.off.includes(s);
  function turn(saver, off) {
    known.off = SAVERS.filter(s => s === saver ? off : isOff(s));
    root.classList.toggle("save-" + saver, off);
  }
  // What went because of slow taps cannot be measured without any: when its time has come it is given back now, and goes again
  // when they are slow again.
  const again = new Set(Date.now() >= known.next ? known.off.filter(s => known.kind[s] === "tap") : []);
  known.off = known.off.filter(s => !again.has(s));
  for (const s of again) delete known.gain[s];
  for (const s of known.off) root.classList.add("save-" + s);
  if (Date.now() >= known.next) for (const s of SAVERS) if (!isOff(s)) delete known.gain[s];     // it may help by now

  // ---------- learning ----------
  let trial = null;                                       // what was just switched, waiting for the next measurement of the same kind
  let rough = 0, finished = false;
  const tried = new Set();
  // The effect that promises most, among those that are on and not known to make no difference here.
  const promise = s => known.gain[s] ?? .15;
  const nextToTry = (from = SAVERS) => from.filter(s => !isOff(s) && !tried.has(s) && promise(s) >= HELPS && !(s === "sky" && still.matches))
    .sort((a, b) => promise(b) - promise(a))[0];

  // `kind`: "rest", "scroll" (the page) or "inside" (a list in it or in a dialog); only like is compared with like. `gap`: the usual time between two pictures.
  // Returns whether another measurement of this kind is wanted.
  function judge(kind, gap) {
    if (trial && trial.kind !== kind) return false;
    if (trial?.givenBack) {
      const { saver, before } = trial;
      trial = null;
      finished = true;                                    // one try a visit
      if (gap > ROUGH) { turn(saver, true); known.gain[saver] = 1 - before / gap; known.wait = Math.min(known.wait * 2, 30); }
      else { delete known.gain[saver]; known.wait = 1; }
      later();
      save();
      return false;
    }
    if (trial) {
      const gain = 1 - gap / trial.before, was = known.gain[trial.saver];
      known.gain[trial.saver] = was === undefined ? gain : (was + gain) / 2;
      known.kind[trial.saver] = kind;
      trial = null;
      save();
    }
    if (finished) return false;
    if (gap <= ROUGH) {
      if (rough > 1) { settle(); return false; }          // it has just become smooth
      rough = 0;
      // time to give something back? The one that made the least difference, tried out the way it was found
      const saver = known.off.filter(s => (known.kind[s] || kind) === kind).sort((a, b) => promise(a) - promise(b))[0];
      if (saver && gap <= SMOOTH && Date.now() >= known.next) {
        turn(saver, false);
        trial = { saver, kind, before: gap, givenBack: true };
        return true;
      }
      return false;
    }
    if (++rough < 2) return true;                         // once may be chance: something else kept the device busy
    const saver = nextToTry();
    if (!saver) { settle(); return false; }
    tried.add(saver);
    turn(saver, true);
    trial = { saver, kind, before: gap };
    return true;
  }
  // The trying is over for this visit: what made no difference comes back.
  function settle() {
    finished = true;
    for (const s of tried) if (known.gain[s] < HELPS) turn(s, false);
    later();
    save();
  }

  // ---------- taps ----------
  // From the tap, click or key to the picture that answers it, as the browser itself measures it (where it does).
  const taps = new Map();
  function tapped(id, late) {
    taps.set(id, Math.max(late, taps.get(id) || 0));
    if (taps.size > TAPS) taps.delete(taps.keys().next().value);
    if (trial || [...taps.values()].filter(ms => ms > LATE).length < TAPS / 2) return;
    taps.clear();
    const saver = nextToTry(FOR_TAPS);
    if (!saver) return;
    if (again.has(saver)) known.wait = Math.min(known.wait * 2, 30);
    tried.add(saver);
    turn(saver, true);
    known.gain[saver] ??= .15;                            // not measured: enough to keep it off until it is given back
    known.kind[saver] = "tap";
    later();
    save();
  }
  try {
    new PerformanceObserver(list => {
      for (const e of list.getEntries()) if (e.interactionId && e.startTime > 4000 && !document.hidden) tapped(e.interactionId, e.duration);
    }).observe({ type: "event", durationThreshold: 16 });
  } catch (e) { /* this browser does not say */ }

  // ---------- measuring ----------
  // The average time between pictures. A single long stop (another program, a file being read) counts for at most a tenth
  // of a second, so it cannot pass for a slow device.
  function measure(done, going = () => true) {
    const gaps = [];
    let last = 0;
    const picture = t => {
      if (document.hidden) return done(0);
      if (last) gaps.push(Math.min(t - last, 100));
      last = t;
      if (gaps.length < PICTURES && going()) requestAnimationFrame(picture);
      else done(gaps.length < PICTURES / 2 ? 0 : gaps.reduce((a, b) => a + b, 0) / gaps.length);
    };
    requestAnimationFrame(picture);
  }
  let resting = 0, busy = false, scrolled = 0;
  function rest(wait) {
    clearTimeout(resting);
    resting = setTimeout(() => {
      if (busy || document.hidden || document.querySelector(".boot, dialog[open]")) return rest(2000);
      busy = true;
      measure(gap => {
        busy = false;
        if (!gap || performance.now() - scrolled < 900) return rest(2000);
        if (judge("rest", gap)) rest(1000);
      });
    }, wait);
  }
  addEventListener("scroll", e => {
    scrolled = performance.now();
    if (busy || root.classList.contains("booting") || document.querySelector(".boot")) return;
    busy = true;
    const kind = !e.target || e.target === document ? "scroll" : "inside";
    measure(gap => { busy = false; if (gap) judge(kind, gap); }, () => performance.now() - scrolled < 200);
  }, { passive: true, capture: true });
  let dark = root.classList.contains("dark");
  new MutationObserver(() => {                            // day and night have a different sky, so look again
    if (dark === root.classList.contains("dark")) return;
    dark = !dark;
    if (!finished) rest(2500);
  }).observe(root, { attributes: true, attributeFilter: ["class"] });
  rest(3000);
})();
