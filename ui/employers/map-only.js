// The hiring map alone, for the letter to employers: example/index.html?map shows the example's own map and nothing else of the board.
// It is the same map as on the job board (ui/map.js). Only its surroundings differ: the window is always open and fills the frame, and
// the page around it can still be scrolled past it: the map takes the wheel and one-finger drags only after a click or tap on it.
"use strict";
if (new URLSearchParams(location.search).has("map")) {
  const root = document.documentElement, tell = message => parent.postMessage(message, location.origin);
  root.classList.add("new-look", "map-only", "resting");
  for (const href of ["ui/glass.css", "map-only.css"]) document.head.append(Object.assign(document.createElement("link"), {rel: "stylesheet", href}));

  document.addEventListener("DOMContentLoaded", () => {
    const modal = document.getElementById("jobMap"), open = document.getElementById("map"), expand = document.getElementById("mapExpand");
    const hint = Object.assign(document.createElement("p"), {id: "mapHint", textContent: "Tap to use the map"});
    modal.querySelector(".map-area").append(hint);
    modal.showModal = () => { modal.open = true; };                    // without moving the visitor's focus into the frame
    const start = () => { if (!open.disabled) { ready.disconnect(); open.click(); } };
    const ready = new MutationObserver(start);
    ready.observe(open, {attributes: true, attributeFilter: ["disabled"]});
    start();

    const full = () => modal.classList.contains("map-full");
    const rest = on => root.classList.toggle("resting", on && !full());
    const resting = () => root.classList.contains("resting");
    new MutationObserver(() => { rest(true); tell({mapFull: full()}); }).observe(modal, {attributes: true, attributeFilter: ["class"]});
    addEventListener("keydown", e => { if (e.key === "Escape" && full()) expand.click(); });
    addEventListener("message", e => { if (e.origin === location.origin && e.data === "rest") rest(true); });
    addEventListener("blur", () => rest(true));
    root.addEventListener("mouseleave", () => rest(true));
    addEventListener("wheel", e => { if (resting() && !e.ctrlKey) e.stopImmediatePropagation(); }, {capture: true, passive: true});
    addEventListener("pointerdown", e => {
      if (e.pointerType !== "touch") rest(false);
      else if (resting() && e.target.closest("#mapCanvas")) e.stopImmediatePropagation();      // this drag scrolls the page
    }, true);
    addEventListener("click", e => {
      if (!e.isTrusted) return;                                        // the map opening by itself
      rest(false);
      const job = e.target.closest('a[href^="#/job/"]');
      if (!job) return;
      e.preventDefault();                                              // the job opens in the example above the map
      e.stopImmediatePropagation();
      if (full()) expand.click();
      tell({job: job.getAttribute("href")});
    }, true);
  });
}
