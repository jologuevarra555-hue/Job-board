// The job market panel in the hero (new look only): Statistics Canada's latest figures by province, saved by
// pipeline/labour.py with every job collection. Pick a province on the tile map or the menu, switch the measure, scrub
// the two-year trend; "Show jobs in ..." filters the board to that province. Everything is built with textContent.
(() => {
  "use strict";
  const intro = document.querySelector(".hero .intro");
  if (!intro) return;
  const published = document.documentElement.dataset.board;
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const NS = "http://www.w3.org/2000/svg";

  const MEASURES = [
    { key: "unemployment_rate", label: "Unemployment", long: "Unemployment rate", good: "low",
      note: "Share of people in the labour force who are looking for work." },
    { key: "employment_rate", label: "Employment", long: "Employment rate", good: "high",
      note: "Share of people 15 and older who have a job." },
    { key: "vacancy_rate", label: "Job openings", long: "Job vacancy rate", good: "high",
      note: "Open positions as a share of all jobs. Higher means more openings per worker." },
    { key: "offered_wage", label: "Offered pay", long: "Average offered hourly wage", good: "high",
      note: "The average hourly wage employers offer for their vacant positions." },
  ];
  // a tile map: each province and territory in roughly its place
  const TILES = { YT: [0, 0], NT: [1, 0], NU: [2, 0], BC: [0, 1], AB: [1, 1], SK: [2, 1], MB: [3, 1], ON: [4, 1],
                  QC: [5, 1], NL: [6, 1], NB: [5, 2], PE: [6, 2], NS: [7, 2] };
  const SHORT = { CA: "Canada", NL: "N.L.", PE: "P.E.I.", NS: "N.S.", NB: "N.B.", QC: "Que.", ON: "Ont.", MB: "Man.",
                  SK: "Sask.", AB: "Alta.", BC: "B.C.", YT: "Y.T.", NT: "N.W.T.", NU: "Nvt." };

  const h = (tag, attrs = {}, ...kids) => {
    const e = tag.startsWith("svg:") ? document.createElementNS(NS, tag.slice(4)) : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "text") e.textContent = v;
      else if (k === "style") e.style.cssText = v;      // CSSOM: allowed under the page's style-src 'self'
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v);
    }
    e.append(...kids);
    return e;
  };
  // A quarterly figure is dated by its first month: 2026-07 is shown as "Q3 2026"
  const monthName = (ref, long, every) => every === "quarter" ? `Q${Math.ceil(+ref.slice(5, 7) / 3)} ${ref.slice(0, 4)}`
    : new Date(ref + "-15").toLocaleDateString("en-CA", { month: long ? "long" : "short", year: "numeric" });
  const fmt = (v, unit) => unit === "%" ? v.toFixed(1) + "%" : unit === "$/h" ? "$" + v.toFixed(2)
    : Intl.NumberFormat("en-CA", { notation: "compact", maximumFractionDigits: 1 }).format(v);
  const ease = t => 1 - Math.pow(1 - t, 4);

  let data, area = "CA", measure = MEASURES[0], shown = { value: 0, line: null };

  fetch(published ? "labour.json" : "/api/labour", { cache: "no-store" })
    .then(r => r.ok ? r.json() : Promise.reject(new Error(r.status)))
    .then(d => { if (d && d.figures && d.figures.CA) { data = d; build(); } })
    .catch(() => {});

  // ---------- building ----------
  let el = {};
  function build() {
    const areas = data.areas.filter(a => data.figures[a.code]);
    const lfs = data.tables[0] || {};
    el.select = h("select", { id: "pulseArea", onchange: e => choose(e.target.value) },
      ...areas.map(a => h("option", { value: a.code, text: a.code === "CA" ? "All of Canada" : a.name })));
    el.tabs = h("div", { class: "pulse-tabs", role: "tablist", "aria-label": "Measure" },
      ...MEASURES.map((m, i) => h("button", { type: "button", role: "tab", "data-key": m.key,
        "aria-selected": String(i === 0), onclick: () => pickMeasure(m) }, m.label)));
    el.value = h("span", { class: "pulse-num" });
    el.label = h("p", { class: "pulse-label" });
    el.change = h("p", { class: "pulse-change" });
    el.note = h("p", { class: "pulse-note" });
    el.chart = h("svg:svg", { class: "pulse-chart", viewBox: "0 0 400 120", preserveAspectRatio: "none",
      tabindex: "0", role: "img" });
    el.tip = h("div", { class: "pulse-tip", hidden: "" });
    el.map = h("div", { class: "pulse-map", role: "group", "aria-label": "Pick a province or territory" });
    el.stats = h("dl", { class: "pulse-stats" });
    el.go = h("button", { type: "button", class: "pulse-go", onclick: showJobs });
    el.live = h("p", { class: "sr", "aria-live": "polite" });
    const released = lfs.released ? new Date(lfs.released + "T12:00").toLocaleDateString("en-CA",
      { month: "short", day: "numeric", year: "numeric" }) : "";

    const panel = h("section", { class: "pulse", "aria-labelledby": "pulseTitle" },
      h("header", { class: "pulse-head" },
        h("div", {},
          h("h2", { id: "pulseTitle", text: "Job market pulse" }),
          h("p", { class: "pulse-sub" }, h("span", { class: "pulse-dot", "aria-hidden": "true" }),
            `Statistics Canada${released ? " · released " + released : ""}`)),
        h("label", { class: "pulse-area" }, h("span", { class: "sr", text: "Province or territory" }), el.select)),
      el.tabs,
      h("div", { class: "pulse-main" },
        h("div", { class: "pulse-big" }, el.label, h("p", { class: "pulse-value" }, el.value), el.change, el.note),
        h("figure", { class: "pulse-fig" }, el.chart, el.tip)),
      el.map, el.stats,
      h("footer", { class: "pulse-foot" }, el.go,
        h("a", { href: lfs.url || "https://www.statcan.gc.ca/en/subjects-start/labour_", target: "_blank",
          rel: "noopener noreferrer", text: `Source: Statistics Canada, ${data.tables.map(t => t.id).join(", ")}` })),
      el.live);

    for (const [code, [c, r]] of Object.entries(TILES)) {
      const name = (data.areas.find(a => a.code === code) || {}).name || code;
      const b = h("button", { type: "button", class: "tile", "data-code": code, style: `--c:${c};--r:${r}`,
        onclick: () => choose(code) }, h("b", { text: code }), h("span", { class: "tile-v" }));
      b.dataset.name = name;
      el.map.append(b);
    }
    el.map.append(h("button", { type: "button", class: "tile tile-ca", "data-code": "CA", style: "--c:4;--r:0",
      onclick: () => choose("CA") }, h("b", { text: "CA" }), h("span", { class: "tile-v" })));

    el.chart.addEventListener("pointermove", e => scrub(e));
    el.chart.addEventListener("pointerleave", () => scrub(null));
    el.chart.addEventListener("keydown", e => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      const n = series(area).length;
      scrub.at = Math.max(0, Math.min(n - 1, (scrub.at ?? n - 1) + (e.key === "ArrowLeft" ? -1 : 1)));
      scrub(scrub.at);
    });
    el.chart.addEventListener("blur", () => { scrub.at = null; scrub(null); });

    intro.classList.add("with-pulse");
    intro.append(panel);
    requestAnimationFrame(() => panel.classList.add("in"));

    const region = document.getElementById("region");   // the board's location filter and the panel follow each other
    if (region) region.addEventListener("change", () => { if (data.figures[region.value]) choose(region.value, true); });
    render(true);
  }

  // ---------- state ----------
  const series = code => ((data.figures[code] || {})[measure.key] || {}).history || [];
  const unit = () => (data.figures.CA[measure.key] || {}).unit || "%";

  function choose(code, quiet) {
    if (!data.figures[code]) return;
    area = code;
    el.select.value = code;
    render();
    const name = el.select.selectedOptions[0]?.textContent || code;
    if (!quiet) el.live.textContent = `${name} selected`;
    document.dispatchEvent(new CustomEvent("pulse:area", { detail: { code, tile: el.map.querySelector(`[data-code="${code}"]`) } }));
  }
  function pickMeasure(m) {
    measure = m;
    for (const b of el.tabs.children) b.setAttribute("aria-selected", String(b.dataset.key === m.key));
    render();
  }
  function showJobs() {
    const region = document.getElementById("region");
    if (!region) return;
    region.value = area === "CA" ? "" : area;
    region.dispatchEvent(new Event("change", { bubbles: true }));
    document.getElementById("results")?.scrollIntoView({ behavior: still.matches ? "auto" : "smooth", block: "start" });
  }

  // ---------- drawing ----------
  const every = () => (data.figures[area]?.[measure.key] || data.figures.CA?.[measure.key])?.every;
  function render(first) {
    const s = series(area), u = unit(), name = el.select.selectedOptions[0]?.textContent || "Canada";
    const last = s.at(-1), prev = s.at(-2);
    el.label.textContent = `${measure.long} · ${area === "CA" ? "Canada" : name}${last ? " · " + monthName(last[0], false, every()) : ""}`;
    el.note.textContent = measure.note;
    if (!last) {
      tween(shown.value, 0, v => { el.value.textContent = "—"; });
      el.change.textContent = "Not published for this area";
      el.change.className = "pulse-change";
    } else {
      tween(first ? 0 : shown.value, last[1], v => { el.value.textContent = fmt(v, u); });
      shown.value = last[1];
      const d = prev ? last[1] - prev[1] : 0;
      const better = measure.good === "low" ? d < 0 : d > 0;
      const amount = u === "%" ? `${Math.abs(d).toFixed(1)} pts` : u === "$/h" ? `$${Math.abs(d).toFixed(2)}` : fmt(Math.abs(d), u);
      el.change.textContent = !prev ? "" : d === 0 ? `No change since ${monthName(prev[0], false, every())}`
        : `${d > 0 ? "▲" : "▼"} ${amount} since ${monthName(prev[0], false, every())}`;
      el.change.className = "pulse-change " + (d === 0 ? "" : better ? "better" : "worse");
    }
    el.go.textContent = area === "CA" ? "Show jobs everywhere →" : `Show jobs in ${name} →`;
    drawChart(s, first);
    paintMap();
    paintStats();
    for (const t of el.map.children) t.classList.toggle("on", t.dataset.code === area);
    el.chart.setAttribute("aria-label", s.length ? `${measure.long}, ${name}, ${monthName(s[0][0], false, every())} to ${monthName(last[0], false, every())}: from ${fmt(s[0][1], u)} to ${fmt(last[1], u)}` : "No figures");
  }

  function tween(from, to, set) {
    if (still.matches) return set(to);
    const t0 = performance.now(), dur = 900;
    cancelAnimationFrame(tween[set.name || "x"]);
    const step = now => {
      const p = Math.min(1, (now - t0) / dur);
      set(from + (to - from) * ease(p));
      if (p < 1) tween[set.name || "x"] = requestAnimationFrame(step);
    };
    tween[set.name || "x"] = requestAnimationFrame(step);
  }

  function points(s, lo, hi) {
    const n = Math.max(1, s.length - 1), span = hi - lo || 1;
    return s.map(([, v], i) => [i / n * 400, 108 - (v - lo) / span * 92]);
  }
  function path(pts) { return pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(""); }

  function drawChart(s, first) {
    const svg = el.chart, base = area === "CA" ? [] : series("CA");
    const all = [...s, ...base].map(p => p[1]);
    if (!s.length) { svg.replaceChildren(); return; }
    const lo = Math.min(...all), hi = Math.max(...all), pad = (hi - lo) * .15 || 1;
    const target = points(s, lo - pad, hi + pad);
    chartScale = { lo: lo - pad, hi: hi + pad, s };
    if (!svg.firstChild) {
      svg.append(
        h("svg:defs", {}, h("svg:linearGradient", { id: "pulseFill", x1: "0", x2: "0", y1: "0", y2: "1" },
          h("svg:stop", { offset: "0", class: "pf-a" }), h("svg:stop", { offset: "1", class: "pf-b" }))),
        h("svg:path", { class: "pc-base" }), h("svg:path", { class: "pc-area", fill: "url(#pulseFill)" }),
        h("svg:path", { class: "pc-line" }), h("svg:line", { class: "pc-scrub", y1: "0", y2: "120" }),
        h("svg:circle", { class: "pc-dot", r: "4" }), h("svg:circle", { class: "pc-end", r: "4.5" }));
    }
    const [basePath, area_, line, , , end] = svg.children.length === 7 ? [...svg.children].slice(1) : [];
    basePath.setAttribute("d", base.length ? path(points(base, lo - pad, hi + pad)) : "");
    const from = shown.line && shown.line.length === target.length ? shown.line
      : target.map(([x]) => [x, 108]);
    const set = pts => {
      const d = path(pts);
      line.setAttribute("d", d);
      area_.setAttribute("d", d + `L400 120L0 120Z`);
      const [ex, ey] = pts.at(-1);
      end.setAttribute("cx", ex); end.setAttribute("cy", ey);
    };
    shown.line = target;
    if (still.matches) return set(target);
    if (first) {   // the line draws itself in
      set(target);
      const len = line.getTotalLength();
      line.animate([{ strokeDasharray: len, strokeDashoffset: len }, { strokeDasharray: len, strokeDashoffset: 0 }],
        { duration: 1400, easing: "cubic-bezier(.2,.8,.2,1)" });
      area_.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 1400, easing: "ease-out" });
      return;
    }
    const t0 = performance.now();
    cancelAnimationFrame(drawChart.raf);
    const step = now => {
      const p = ease(Math.min(1, (now - t0) / 700));
      set(target.map(([x, y], i) => [x, from[i][1] + (y - from[i][1]) * p]));
      if (p < 1) drawChart.raf = requestAnimationFrame(step);
    };
    drawChart.raf = requestAnimationFrame(step);
  }
  let chartScale = null;

  function scrub(e) {
    const svg = el.chart, [, , , sl, dot] = [...svg.children].slice(1);
    if (!chartScale || !chartScale.s.length || e === null) { el.tip.hidden = true; sl && sl.classList.remove("on"); dot && dot.classList.remove("on"); return; }
    const s = chartScale.s, n = s.length;
    let i;
    if (typeof e === "number") i = e;
    else { const r = svg.getBoundingClientRect(); i = Math.round((e.clientX - r.left) / r.width * (n - 1)); }
    i = Math.max(0, Math.min(n - 1, i));
    const [x, y] = points(s, chartScale.lo, chartScale.hi)[i];
    sl.setAttribute("x1", x); sl.setAttribute("x2", x); sl.classList.add("on");
    dot.setAttribute("cx", x); dot.setAttribute("cy", y); dot.classList.add("on");
    el.tip.hidden = false;
    el.tip.textContent = `${monthName(s[i][0], false, every())} · ${fmt(s[i][1], unit())}`;
    el.tip.style.left = `${x / 4}%`;
  }

  function paintMap() {
    const vals = Object.keys(TILES).map(c => series(c).at(-1)?.[1]).filter(v => v != null);
    const lo = Math.min(...vals), hi = Math.max(...vals), u = unit();
    for (const t of el.map.children) {
      const v = series(t.dataset.code).at(-1)?.[1];
      const k = v == null || hi === lo ? .5 : (v - lo) / (hi - lo);
      t.style.setProperty("--k", (measure.good === "low" ? k : 1 - k).toFixed(3));   // 0 best, 1 worst
      t.classList.toggle("none", v == null);
      t.querySelector(".tile-v").textContent = v == null ? "–" : fmt(v, u);
      t.setAttribute("aria-label", `${t.dataset.code === "CA" ? "Canada" : t.dataset.name}: ${v == null ? "not published" : fmt(v, u)}`);
      t.setAttribute("aria-pressed", String(t.dataset.code === area));
    }
  }

  function paintStats() {
    const f = data.figures[area] || {};
    const rows = [["unemployment_rate", "Unemployment"], ["employment_rate", "Employment rate"],
                  ["participation_rate", "Participation"], ["vacancies", "Job vacancies"], ["offered_wage", "Offered pay"]];
    el.stats.replaceChildren(...rows.filter(([k]) => k !== measure.key).map(([k, label]) => {
      const last = f[k]?.history?.at(-1);
      return h("div", { class: "pulse-stat" }, h("dt", { text: label }),
        h("dd", { text: last ? fmt(last[1], f[k].unit) : "–" }), h("span", { text: last ? monthName(last[0], false, f[k].every) : "Not published" }));
    }));
  }
})();
