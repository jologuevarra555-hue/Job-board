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
  $("mapOpen").onclick = () => {                                        // the example's own map, as soon as its jobs are there
    open(true);
    const map = () => $("example").contentDocument?.getElementById("map");
    let tries = 0;
    const wait = setInterval(() => {
      const button = map();
      if (button && !button.disabled) button.click();
      else if (++tries < 100 && stage.classList.contains("open")) return;
      clearInterval(wait);
    }, 100);
  };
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
