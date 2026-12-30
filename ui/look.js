// Chooses the board's look before the page paints. The new look (glass over a living sky, the labour market panel,
// the loading scene and the animal helpers) is on when NEW_LOOK is true, or for anyone who opens the board once with
// ?look=new (remembered on this device; ?look=classic switches back).
(() => {
  "use strict";
  // Never inside another site's page: it could lay its own buttons over ours, so that a visitor's click deletes stars or signs them
  // in without their knowing. GitHub Pages cannot send the header that forbids it, so the page hides itself.
  if (window.top !== window.self) {
    document.documentElement.style.setProperty("display", "none", "important");
    return;
  }
  // Whatever goes wrong from here on is noted, for ui/care.js to put right.
  window.faults = [];
  for (const type of ["error", "unhandledrejection"]) window.addEventListener(type, e => window.faults.push(e), true);
  // Start downloading the jobs now, while the rest of the page is still loading; board.js picks the download up.
  const board = document.documentElement.dataset.board;
  if (board) {
    window.jobsDownload = fetch(board, { cache: "no-cache" });
    window.jobsDownload.catch(() => { /* board.js, which may not be here yet, asks again */ });
  }
  const NEW_LOOK = true;
  let pick = null;
  try {
    const asked = new URLSearchParams(location.search).get("look");
    if (asked === "new" || asked === "classic") localStorage.setItem("look", asked);
    pick = localStorage.getItem("look");
  } catch (e) { /* storage off: fall back to the default */ }
  if (pick ? pick !== "new" : !NEW_LOOK) return;
  const me = document.currentScript, base = me.src.replace(/look\.js(\?.*)?$/, ""), v = (me.src.match(/\?v=\w+/) || [""])[0];
  const root = document.documentElement, head = document.head;
  // An extra that kept failing here is left out for a day (care.js).
  let gone = {};
  try { gone = JSON.parse(localStorage.getItem("jf-care")) || {}; } catch (e) { /* none */ }
  const wanted = part => !(gone[part] > Date.now());
  root.classList.add("new-look");
  if (wanted("helpers")) root.classList.add("booting");
  // Hide the page until the new stylesheet is in, so the old look never flashes (never for more than 4 seconds)
  root.style.visibility = "hidden";
  const show = () => root.style.removeProperty("visibility");
  setTimeout(show, 4000);
  const css = document.createElement("link");
  css.rel = "stylesheet";
  css.href = base + "glass.css" + v;
  css.onload = show;
  css.onerror = () => { show(); setTimeout(() => { const next = css.cloneNode(); next.onload = () => css.remove(); head.append(next); }, 1500); };
  head.append(css);
  const files = ["care", "smooth", wanted("sky") && "sky", wanted("card") && "labour", wanted("helpers") && "critters"].filter(Boolean)
    .map(f => base + f + ".js" + v);
  for (const src of files) {                   // start downloading now...
    const pre = document.createElement("link");
    pre.rel = "preload"; pre.as = "script"; pre.href = src;
    head.append(pre);
  }
  const run = () => {                          // ...and run them, in order, once the page is read (like defer)
    const add = (src, again) => {
      const js = document.createElement("script");
      js.src = src; js.async = false;
      js.onerror = () => {                     // it did not arrive: the board shows without it, and it is asked for once more
        if (src.includes("critters.js")) root.classList.remove("booting");
        if (again) setTimeout(add, 2000, src, false);
      };
      document.body.append(js);
    };
    for (const src of files) add(src, true);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run, { once: true });
  else run();
})();
