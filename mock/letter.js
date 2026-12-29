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
  addEventListener("keydown", e => { if (e.key === "Escape" && stage.classList.contains("open")) open(false); });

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
