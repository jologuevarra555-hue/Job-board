// Puts right what goes wrong on a visitor's page, by itself, so that one fault never costs them the board.
//
// look.js notes every error from the first moment on (window.faults); this file, which runs once the page is there, deals with
// them. Files that do not arrive are asked for again by whoever needs them (insist, in board.js). What is left is a fault in the
// site's own code:
//     in a decoration      the sky, the helpers and the "Canada at work" card are extras. One that fails twice is taken away for
//                          this visit and left out for a day (remembered in this browser); the board goes on without it.
//     in the board         what is on screen is drawn afresh from what is known. (board.js, "repair")
//     before any job shows the page is loaded once more, without the saved filters if they may be the reason. Stars and the
//                          Tracker are not touched: they are not kept here.
// Each of these is tried a few times at most, so a fault that stays can never make the page reload or redraw for ever.
// Nothing is sent anywhere. Slowness is dealt with in ui/smooth.js.
(() => {
  "use strict";
  const root = document.documentElement, KEY = "jf-care", DAY = 864e5;
  const PARTS = { "sky.js": "sky", "critters.js": "helpers", "labour.js": "card" };
  const REPAIRS = 3, APART = 5000;                        // at most so many on one page, and so many ms between them
  const failures = {};
  let repairs = 0, repaired = -APART;

  const fileOf = address => (String(address || "").match(/\/ui\/([\w-]+\.(?:js|css))\b/) || [])[1];
  const store = (where, key, value) => {                  // reads, or with a value writes; null where storage is off
    try { return value === undefined ? where().getItem(key) : where().setItem(key, value); } catch (e) { return null; }
  };
  const local = () => localStorage, session = () => sessionStorage;
  const jobsShown = () => !!document.querySelector("#rows > li") || /\d/.test(document.getElementById("made")?.textContent || "");

  function drop(part) {
    let gone = {};
    try { gone = JSON.parse(store(local, KEY)) || {}; } catch (e) { /* damaged: begun again */ }
    store(local, KEY, JSON.stringify({ ...gone, [part]: Date.now() + DAY }));
    root.classList.add("gone-" + part);                   // glass.css hides it; critters.js stops answering taps
    if (part === "helpers") uncover();
  }
  // The loading scene belongs to the helpers' file: it must not stay in front of the board when that fails.
  function uncover() {
    root.classList.remove("booting", "revealing");
    document.querySelector(".boot")?.remove();
  }

  function startAgain(file) {
    if (jobsShown() || store(session, KEY)) return false;  // once a visit; not where that cannot be remembered
    store(session, KEY, "1");
    if (store(session, KEY) !== "1") return false;
    if (file === "code") store(local, "jf-board", "{}");
    setTimeout(() => location.reload(), file === "code" ? 0 : 2000);
    return true;
  }
  function boardFailed() {
    if (startAgain("code")) return;
    const now = performance.now();
    if (repairs >= REPAIRS || now - repaired < APART) return;
    repairs++;
    repaired = now;
    setTimeout(() => document.dispatchEvent(new CustomEvent("repair")), 0);
  }

  function deal(e) {
    const missing = e.target && e.target !== window && (e.target.src || e.target.href);
    if (missing) {                                        // a file of the page itself did not arrive (look.js asks for the others)
      if (fileOf(missing) === "board.js") startAgain("file");
      return;
    }
    if (e.reason?.name === "AbortError" || /fetch|load failed|network/i.test(e.reason?.message || "")) return;   // stopped, or the connection
    const file = fileOf(e.filename) || fileOf(e.reason?.stack), part = PARTS[file];
    if (part) {
      failures[part] = (failures[part] || 0) + 1;
      if (part === "helpers" && document.querySelector(".boot")) uncover();
      if (failures[part] === 2) drop(part);
    } else if (file === "board.js") boardFailed();
  }

  const waiting = window.faults || [];
  window.faults = { push: deal };
  waiting.forEach(deal);
})();
