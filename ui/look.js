// Chooses the board's look before the page paints. The new look (glass over a living sky, the labour market panel,
// the loading scene and the animal helpers) is on when NEW_LOOK is true, or for anyone who opens the board once with
// ?look=new (remembered on this device; ?look=classic switches back).
(() => {
  "use strict";
  const NEW_LOOK = false;
  let pick = null;
  try {
    const asked = new URLSearchParams(location.search).get("look");
    if (asked === "new" || asked === "classic") localStorage.setItem("look", asked);
    pick = localStorage.getItem("look");
  } catch (e) { /* storage off: fall back to the default */ }
  if (pick ? pick !== "new" : !NEW_LOOK) return;
  const me = document.currentScript, base = me.src.replace(/look\.js(\?.*)?$/, ""), v = (me.src.match(/\?v=\w+/) || [""])[0];
  document.documentElement.classList.add("new-look", "booting");
  document.write(`<link rel="stylesheet" href="${base}glass.css${v}">`);
  for (const f of ["sky", "labour", "critters"]) document.write(`<script src="${base}${f}.js${v}" defer></script>`);
})();
