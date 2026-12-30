"use strict";
{
  const $ = id => document.getElementById(id), stage = $("stage"), full = $("full");
  const open = on => {
    stage.classList.toggle("open", on);
    document.documentElement.classList.toggle("covered", on);
    full.textContent = on ? "Close example" : "Open full screen";
    full.focus({preventScroll: true});
  };
  full.onclick = () => open(!stage.classList.contains("open"));
  $("try").onclick = () => open(true);

  // The map in the page: the example's own, alone in a second frame (map-only.js). It is loaded when the reader comes near it.
  const box = $("mapBox"), map = $("mapFrame");
  new IntersectionObserver((seen, watch) => {
    if (!seen.some(s => s.isIntersecting)) return;
    watch.disconnect();
    map.src = map.dataset.src;
  }, {rootMargin: "300px"}).observe(box);
  addEventListener("message", e => {
    if (e.origin !== location.origin || e.source !== map.contentWindow) return;
    if ("mapFull" in e.data) {
      box.classList.toggle("open", e.data.mapFull);
      document.documentElement.classList.toggle("covered", e.data.mapFull);
    }
    if (/^#\/job\/sample-\d+$/.test(e.data.job)) {
      open(true);
      $("example").contentWindow.location.hash = e.data.job;
    }
  });
  addEventListener("pointerdown", () => map.contentWindow.postMessage("rest", location.origin));       // a tap beside the map lets go of it
  addEventListener("keydown", e => {
    if (e.key !== "Escape") return;
    if (stage.classList.contains("open")) open(false);
    if (box.classList.contains("open")) map.contentDocument.getElementById("mapExpand").click();
  });

  // On a phone the small example is a picture: only the full-screen one takes taps, so it never catches the page's own scrolling.
  const small = matchMedia("(max-width: 760px)");
  const reach = () => { $("example").inert = small.matches && !stage.classList.contains("open"); };
  small.addEventListener("change", reach);
  new MutationObserver(reach).observe(stage, {attributes: true, attributeFilter: ["class"]});
  reach();

  $("copy").onclick = async () => {
    try {
      await navigator.clipboard.writeText($("answer").textContent);
      $("copied").textContent = "Copied";
    } catch {
      getSelection().selectAllChildren($("answer"));
      $("copied").textContent = "Selected. Press Ctrl+C or Cmd+C to copy.";
    }
  };
}
