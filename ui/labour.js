// The "Canada at work" card in the hero (new look only): Statistics Canada's unemployment rate, employment rate and
// average weekly pay, saved by pipeline/labour.py with every job collection (refreshed when the saved copy is over
// 12 hours old). Canada is shown first; the menu picks a province or territory. Clicking a figure shows what it means
// and its history over 1, 5 or 10 years. Everything is built with DOM calls and textContent.
(() => {
  "use strict";
  const intro = document.querySelector(".hero .intro");
  if (!intro) return;
  const published = document.documentElement.dataset.board;
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const NS = "http://www.w3.org/2000/svg";

  const MEASURES = [
    { key: "unemployment_rate", label: "Unemployment rate", good: "low",
      what: "Out of every 100 people who have a job or are looking for one, how many are still looking. Lower is better." },
    { key: "employment_rate", label: "Employment rate", good: "high",
      what: "Out of every 100 people aged 15 and older, how many have a job. Higher is better." },
    { key: "weekly_earnings", label: "Average pay", good: "high",
      what: "What employees earn in a typical week before taxes, overtime included, averaged across all jobs. " +
            "Times 52 weeks gives a rough yearly salary." },
  ];
  const RANGES = [["1Y", 13], ["5Y", 61], ["10Y", 121]];   // months shown, counting the latest

  const h = (tag, attrs = {}, ...kids) => {
    const e = tag.startsWith("svg:") ? document.createElementNS(NS, tag.slice(4)) : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "text") e.textContent = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v);
    }
    e.append(...kids);
    return e;
  };
  const monthName = (ref, long) => new Date(ref + "-15T12:00").toLocaleDateString("en-CA",
    { month: long ? "long" : "short", year: "numeric" });
  const money = (v, cents) => "$" + v.toLocaleString("en-CA", { minimumFractionDigits: cents ? 2 : 0, maximumFractionDigits: cents ? 2 : 0 });
  const fmt = (v, unit) => unit === "%" ? v.toFixed(1) + "%" : money(v);
  const change = (d, unit) => unit === "%" ? `${Math.abs(d).toFixed(1)} pts` : money(Math.abs(d));
  const ease = t => 1 - Math.pow(1 - t, 4);

  let data, area = "CA", measure = MEASURES[0], range = 13, shown = null;

  fetch(published ? "labour.json" : "/api/labour", { cache: "no-store" })
    .then(r => r.ok ? r.json() : Promise.reject(new Error(r.status)))
    .then(d => { if (d && d.figures && d.figures.CA) { data = d; build(); } })
    .catch(() => {});

  const series = (code, key = measure.key) => ((data.figures[code] || {})[key] || {}).history || [];
  const unitOf = key => ((data.figures.CA || {})[key] || {}).unit || "%";

  // ---------- building ----------
  // On the page: just the three figures. Clicking one opens a pop-up with what it means, any province or territory,
  // and its history.
  const el = {};
  function build() {
    const areas = data.areas.filter(a => data.figures[a.code]);
    const latest = data.tables.map(t => t.released).filter(Boolean).sort().at(-1);
    const card = (m, where) => h("button", { type: "button", class: "pulse-card", "data-key": m.key,
        ...(where === "pop" ? { role: "tab", "aria-controls": "pulseDetail", onkeydown: arrows } : { "aria-haspopup": "dialog" }),
        onclick: () => where === "pop" ? pick(m) : open(m) },
      h("span", { class: "pc-k", text: m.label }), h("b", { class: "pc-v" }),
      h("span", { class: "pc-d" }, h("span", { class: "pc-c" }), h("span", { class: "pc-m" })));

    // the face
    el.title = h("h2", { id: "pulseTitle" });
    el.face = h("div", { class: "pulse-cards" }, ...MEASURES.map(m => card(m, "face")));
    const panel = h("section", { class: "pulse", "aria-labelledby": "pulseTitle" },
      h("header", { class: "pulse-head" }, el.title,
        h("p", { class: "pulse-sub" }, h("span", { class: "pulse-dot", "aria-hidden": "true" }), "Statistics Canada")),
      el.face);

    // the pop-up
    el.select = h("select", { id: "pulseArea", onchange: e => choose(e.target.value) },
      ...areas.map(a => h("option", { value: a.code, text: a.code === "CA" ? "Canada" : a.name })));
    el.select.value = "CA";
    el.cards = h("div", { class: "pulse-cards", role: "tablist", "aria-label": "Figures" }, ...MEASURES.map(m => card(m, "pop")));
    el.what = h("p", { class: "pulse-what" });
    el.ranges = h("div", { class: "pulse-ranges", role: "group", "aria-label": "How far back" },
      ...RANGES.map(([label, n]) => h("button", { type: "button", "data-n": n, "aria-pressed": String(n === range),
        onclick: () => { range = n; for (const b of el.ranges.children) b.setAttribute("aria-pressed", String(+b.dataset.n === n)); draw(); } },
        label)));
    el.chart = h("svg:svg", { class: "pulse-chart", viewBox: "0 0 400 100", preserveAspectRatio: "none", tabindex: "0", role: "img" });
    el.tip = h("div", { class: "pulse-tip", hidden: "" });
    el.then = h("p", { class: "pulse-then" });
    el.live = h("p", { class: "sr", "aria-live": "polite" });
    el.dialog = h("dialog", { class: "pulse-pop", "aria-labelledby": "pulsePopTitle" },
      h("header", { class: "pulse-pophead" },
        h("div", {},
          el.popTitle = h("h2", { id: "pulsePopTitle" }),
          h("p", { class: "pulse-sub" }, h("span", { class: "pulse-dot", "aria-hidden": "true" }),
            "Statistics Canada" + (latest ? " · updated " + new Date(latest + "T12:00").toLocaleDateString("en-CA",
              { month: "short", day: "numeric", year: "numeric" }) : ""))),
        h("button", { type: "button", class: "pulse-close", "aria-label": "Close", text: "×", onclick: () => el.dialog.close() })),
      h("label", { class: "pulse-area" }, h("span", { class: "sr", text: "Province or territory" }), el.select),
      el.cards,
      h("div", { class: "pulse-detail", id: "pulseDetail", role: "tabpanel" },
        el.what,
        h("div", { class: "pulse-histhead" }, h("span", { class: "pulse-histlabel", text: "Past figures" }), el.ranges),
        h("figure", { class: "pulse-fig" }, el.chart, el.tip),
        el.then),
      h("footer", { class: "pulse-foot" },
        h("a", { href: "https://www.statcan.gc.ca/en/subjects-start/labour_", target: "_blank", rel: "noopener noreferrer",
          text: `Source: Statistics Canada, tables ${data.tables.map(t => t.id).join(", ")}` })),
      el.live);
    el.dialog.addEventListener("click", e => { if (e.target === el.dialog) el.dialog.close(); });   // a click outside

    el.chart.addEventListener("pointermove", e => scrub(e));
    el.chart.addEventListener("pointerleave", () => scrub(null));
    el.chart.addEventListener("keydown", e => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      const n = shown ? shown.s.length : 0;
      scrub.at = Math.max(0, Math.min(n - 1, (scrub.at ?? n - 1) + (e.key === "ArrowLeft" ? -1 : 1)));
      scrub(scrub.at);
    });
    el.chart.addEventListener("blur", () => { scrub.at = null; scrub(null); });

    intro.classList.add("with-pulse");
    intro.append(panel);
    document.body.append(el.dialog);
    requestAnimationFrame(() => panel.classList.add("in"));
    paintFace(true);
  }

  function open(m) {
    el.popTitle.textContent = el.title.textContent;
    pick(m, true);
    el.dialog.showModal();
    render(true);
  }

  function arrows(e) {      // left and right move between the three figures, as tabs do
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    const i = MEASURES.indexOf(measure), j = (i + (e.key === "ArrowRight" ? 1 : MEASURES.length - 1)) % MEASURES.length;
    pick(MEASURES[j]);
    el.cards.children[j].focus();
  }

  // ---------- state ----------
  function choose(code) {
    if (!data.figures[code]) return;
    area = code;
    el.select.value = code;
    paintFace();
    render();
    el.live.textContent = `${place()} selected`;
    document.dispatchEvent(new CustomEvent("pulse:area", { detail: { code, tile: null } }));
  }
  function pick(m, quiet) {
    measure = m;
    for (const b of el.cards.children) {
      const on = b.dataset.key === m.key;
      b.setAttribute("aria-selected", String(on));
      b.tabIndex = on ? 0 : -1;
    }
    if (quiet) return;
    el.what.classList.remove("show");
    void el.what.offsetWidth;                // restart the fade so the new definition is noticed
    render();
  }
  function paintFace(first) {
    el.title.textContent = `${place()} at work`;
    if (el.popTitle) el.popTitle.textContent = el.title.textContent;
    for (const b of el.face.children) paintCard(b, first);
  }

  // ---------- drawing ----------
  function render(first) {
    if (!el.dialog.open) return;
    for (const b of el.cards.children) paintCard(b, first);
    const m = measure, s = series(area), u = unitOf(m.key), last = s.at(-1);
    el.what.replaceChildren(h("b", { text: m.label + ": " }), m.what);
    if (m.key === "weekly_earnings" && last) el.what.append(` For ${place()} that is about ${money(Math.round(last[1] * 52 / 100) * 100)} a year.`);
    const avg = ((data.figures[area] || {})[m.key] || {}).average;
    if (avg) el.what.append(` For ${place()}, Statistics Canada publishes it as a ${avg}.`);
    el.what.classList.add("show");
    const ago = n => s.length > n ? s.at(-1 - n) : null, y1 = ago(12), y5 = ago(60), y10 = ago(120);
    el.then.textContent = !last ? `Statistics Canada does not publish this figure for ${place()}.`
      : [y1 && `a year ago ${fmt(y1[1], u)}`, y5 && `5 years ago ${fmt(y5[1], u)}`, y10 && `10 years ago ${fmt(y10[1], u)}`]
          .filter(Boolean).join(" · ").replace(/^a/, "A") || "";
    draw(first);
  }
  const place = () => area === "CA" ? "Canada" : (data.areas.find(a => a.code === area) || {}).name || area;

  function paintCard(b, first) {
    const m = MEASURES.find(x => x.key === b.dataset.key), s = series(area, m.key), u = unitOf(m.key);
    const last = s.at(-1), prev = s.at(-2), v = b.querySelector(".pc-v"), d = b.querySelector(".pc-d");
    const [c, mo] = d.children;
    if (!last) { v.textContent = "–"; c.textContent = "Not published"; mo.textContent = ""; d.className = "pc-d"; b.dataset.v = ""; return; }
    const from = first || b.dataset.v === "" ? 0 : +b.dataset.v;
    b.dataset.v = last[1];
    tween(b, from, last[1], x => { v.textContent = fmt(x, u) + (u === "$/wk" ? "/wk" : ""); });
    const diff = prev ? last[1] - prev[1] : 0, better = m.good === "low" ? diff < 0 : diff > 0;
    c.textContent = !prev ? "" : diff === 0 ? "No change" : `${diff > 0 ? "▲" : "▼"} ${change(diff, u)}`;
    mo.textContent = (prev ? " · " : "") + monthName(last[0]);
    d.className = "pc-d " + (diff === 0 ? "" : better ? "better" : "worse");
    b.setAttribute("aria-label", `${m.label}, ${place()}: ${fmt(last[1], u)}${u === "$/wk" ? " a week" : ""} in ${monthName(last[0], true)}`);
  }

  function tween(key, from, to, set) {
    if (still.matches) return set(to);
    const t0 = performance.now(), dur = 800;
    cancelAnimationFrame(key.raf);
    const step = now => {
      const p = Math.min(1, (now - t0) / dur);
      set(from + (to - from) * ease(p));
      if (p < 1) key.raf = requestAnimationFrame(step);
    };
    key.raf = requestAnimationFrame(step);
  }

  const X = 400, TOP = 8, BOTTOM = 92;
  function points(s, lo, hi) {
    const n = Math.max(1, s.length - 1), span = hi - lo || 1;
    return s.map(([, v], i) => [i / n * X, BOTTOM - (v - lo) / span * (BOTTOM - TOP)]);
  }
  const path = pts => pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join("");

  function draw(first) {
    const svg = el.chart, s = series(area).slice(-range), u = unitOf(measure.key);
    if (!s.length) { svg.replaceChildren(); shown = null; svg.setAttribute("aria-label", "No figures"); return; }
    const vals = s.map(p => p[1]), lo = Math.min(...vals), hi = Math.max(...vals), pad = (hi - lo) * .12 || 1;
    const target = points(s, lo - pad, hi + pad);
    if (!svg.firstChild) {
      svg.append(
        h("svg:defs", {}, h("svg:linearGradient", { id: "pulseFill", x1: "0", x2: "0", y1: "0", y2: "1" },
          h("svg:stop", { offset: "0", class: "pf-a" }), h("svg:stop", { offset: "1", class: "pf-b" }))),
        h("svg:g", { class: "pc-years" }),
        h("svg:path", { class: "pc-area", fill: "url(#pulseFill)" }), h("svg:path", { class: "pc-line" }),
        h("svg:line", { class: "pc-scrub", y1: "0", y2: "100" }), h("svg:circle", { class: "pc-dot", r: "3.5" }),
        h("svg:circle", { class: "pc-end", r: "4" }));
    }
    const [, years, fill, line, , , end] = svg.children;
    // a faint mark at every January, so years can be counted
    years.replaceChildren(...s.flatMap(([ref], i) => ref.endsWith("-01") && i > 0
      ? [h("svg:line", { x1: target[i][0], x2: target[i][0], y1: 0, y2: 100 })] : []));
    const set = pts => {
      const d = path(pts);
      line.setAttribute("d", d);
      fill.setAttribute("d", d + `L${X} 100L0 100Z`);
      end.setAttribute("cx", pts.at(-1)[0]); end.setAttribute("cy", pts.at(-1)[1]);
    };
    const before = shown && shown.pts.length === target.length ? shown.pts : null;
    shown = { s, pts: target, lo: lo - pad, hi: hi + pad };
    svg.setAttribute("aria-label", `${measure.label}, ${place()}, ${monthName(s[0][0], true)} to ${monthName(s.at(-1)[0], true)}: ` +
      `from ${fmt(s[0][1], u)} to ${fmt(s.at(-1)[1], u)}`);
    if (still.matches) return set(target);
    if (!before || first) {   // a new line draws itself in from the left
      set(target);
      const len = line.getTotalLength();
      line.animate([{ strokeDasharray: len, strokeDashoffset: len }, { strokeDasharray: len, strokeDashoffset: 0 }],
        { duration: first ? 1300 : 800, easing: "cubic-bezier(.2,.8,.2,1)" });
      fill.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 900, easing: "ease-out" });
      return;
    }
    const t0 = performance.now();          // the same span for another place or figure: the line morphs
    cancelAnimationFrame(draw.raf);
    const step = now => {
      const p = ease(Math.min(1, (now - t0) / 650));
      set(target.map(([x, y], i) => [x, before[i][1] + (y - before[i][1]) * p]));
      if (p < 1) draw.raf = requestAnimationFrame(step);
    };
    draw.raf = requestAnimationFrame(step);
  }

  function scrub(e) {
    const kids = el.chart.children, sl = kids[4], dot = kids[5];
    if (!shown || e === null) { el.tip.hidden = true; sl && sl.classList.remove("on"); dot && dot.classList.remove("on"); return; }
    const n = shown.s.length;
    let i;
    if (typeof e === "number") i = e;
    else { const r = el.chart.getBoundingClientRect(); i = Math.round((e.clientX - r.left) / r.width * (n - 1)); }
    i = Math.max(0, Math.min(n - 1, i));
    const [x, y] = shown.pts[i], u = unitOf(measure.key);
    sl.setAttribute("x1", x); sl.setAttribute("x2", x); sl.classList.add("on");
    dot.setAttribute("cx", x); dot.setAttribute("cy", y); dot.classList.add("on");
    el.tip.hidden = false;
    el.tip.textContent = `${monthName(shown.s[i][0])} · ${fmt(shown.s[i][1], u)}${u === "$/wk" ? "/wk" : ""}`;
    el.tip.style.left = `${Math.max(12, Math.min(88, x / X * 100))}%`;
  }
})();
