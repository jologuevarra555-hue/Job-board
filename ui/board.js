// Job Finder: the job board. Every open job from every employer, with its full posting text. No profile, no matching.
// Data: the published site reads board.json (named on <html data-board>); the Codespace version reads /api/board.
"use strict";
(function () {
  const PAGE = 60;
  const STORE = "jf-board";
  const $ = id => document.getElementById(id);
  const defaults = {include: [], exclude: [], types: [], province: "", place: "", edu: "", period: "year", low: "", high: ""};
  const state = {data: null, q: "", filters: {...defaults}, sort: "closing", shown: PAGE};
  // Stars need a Google sign-in. Signed out, this list stays empty and nothing is kept in the browser.
  const guest = new Set();
  let stars = guest, account = null, accountFailed = false;
  // Application tracker: {jobKey: {stage, title, employer, source, url, closing, updated}} from the signed-in account.
  // A starred job with no entry yet sits in the first stage.
  let stages = null, stageStatus = "ready", trackerTab = "preparing", movedKey = null;
  const STAGES = [
    {id: "preparing", label: "Preparing", empty: "Star a job on Explore and it lands here while you get your application ready."},
    {id: "applied", label: "Applied", empty: "Move a job here once your application is sent."},
    {id: "interview", label: "Interview", empty: "Jobs where you’ve been invited to talk."},
    {id: "accepted", label: "Accepted", empty: "Offers you’ve said yes to."},
    {id: "rejected", label: "Rejected", empty: "Applications that didn’t go ahead."},
  ];
  try {
    const saved = JSON.parse(localStorage.getItem(STORE) || "{}");
    state.filters = {...defaults, place: saved.place || "", include: saved.source ? [saved.source] : [], ...saved.filters};
    if (saved.sort === "new") state.sort = "new";
    // Older versions kept stars in the browser without a sign-in: remove them.
    if ("stars" in saved) { delete saved.stars; localStorage.setItem(STORE, JSON.stringify(saved)); }
  } catch (e) { /* defaults */ }
  function save() {
    try { localStorage.setItem(STORE, JSON.stringify({filters: state.filters, sort: state.sort})); }
    catch (e) { $("storageWarning").hidden = false; }
  }

  // Links from job data are drawn only if they are plain web addresses (pipeline/board.py safe_url does the same).
  const webLink = u => typeof u === "string" && /^https?:\/\/[^\s/?#@]+/i.test(u) && !/[\s<>"'`\\]/.test(u) ? u : null;

  function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") n.className = v; else if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else n.setAttribute(k, v === true ? "" : v);
    }
    for (const k of kids.flat()) if (k !== null && k !== undefined && k !== false) n.append(k);
    return n;
  }

  const paths = {
    star: "M12 3l2.9 5.8 6.4 1-4.6 4.5 1.1 6.4-5.8-3-5.8 3 1.1-6.4-4.6-4.5 6.4-1Z",
    compass: "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0ZM16 8l-2.5 5.5L8 16l2.5-5.5Z",
    search: "M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0Zm-2 5.5 5 5",
    pin: "M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 0 1 16 0Zm-5 0a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
    sliders: "M3 7h4m5 0h9M3 17h10m5 0h3M12 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Zm6 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Z",
    down: "m6 9 6 6 6-6",
    sort: "M8 20V4L4 8m12-4v16l4-4",
    moon: "M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10Z",
    sun: "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5",
    calendar: "M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2ZM3 10h18M8 3v4m8-4v4M8 15h2m4 0h2",
    pay: "M3 5h18v14H3ZM3 9q4 0 4-4m10 14q0-4 4-4m-6-3a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
    job: "M5 7h14q2 0 2 2v9q0 2-2 2H5q-2 0-2-2V9q0-2 2-2Zm3 0V5q0-2 2-2h4q2 0 2 2v2M3 12q9 4 18 0m-9 1v3",
    external: "M6 18 18 6M7 6h11v11",
    link: "m10 14 4-4m-6 1-3 3a4.25 4.25 0 0 0 6 6l3-3m-4-10 3-3a4.25 4.25 0 0 1 6 6l-3 3",
    close: "M6 6l12 12M6 18 18 6",
    back: "M20 12H4m7 7-7-7 7-7",
    clock: "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0ZM12 7v5l3 2",
    building: "M3 21h18M6 21V4h12v17M10 8h.2m3.6 0h.2m-4 4h.2m3.6 0h.2M11 21v-5h2v5",
    mail: "M3 5h18v14H3Zm0 1 9 7 9-7",
    track: "M4 4h4.5v16H4Zm5.75 0h4.5v11h-4.5ZM15.5 4H20v7h-4.5Z",
    grip: "M9 6h.01M9 12h.01M9 18h.01M15 6h.01M15 12h.01M15 18h.01",
  };
  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const path = document.createElementNS(svg.namespaceURI, "path");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("class", "icon");
    path.setAttribute("d", paths[name]);
    svg.append(path);
    return svg;
  }
  document.querySelectorAll("[data-icon]").forEach(n => n.replaceChildren(icon(n.dataset.icon)));
  $("skip").onclick = e => { e.preventDefault(); $("results").focus(); };

  const systemDark = matchMedia("(prefers-color-scheme: dark)");
  let theme;
  try { theme = localStorage.getItem("jf-theme"); } catch (e) { /* use system */ }
  function setTheme() {
    const dark = theme ? theme === "dark" : systemDark.matches;
    document.documentElement.classList.toggle("dark", dark);
    document.documentElement.style.colorScheme = dark ? "dark" : "light";
    $("theme").replaceChildren(icon(dark ? "sun" : "moon"));
    $("theme").title = "Switch to " + (dark ? "light" : "dark") + " mode";
    $("theme").setAttribute("aria-label", $("theme").title);
  }
  $("theme").onclick = () => {
    theme = document.documentElement.style.colorScheme === "dark" ? "light" : "dark";
    setTheme();
    try { localStorage.setItem("jf-theme", theme); } catch (e) { /* session only */ }
  };
  systemDark.addEventListener("change", setTheme);
  setTheme();

  // Dates are calendar days (YYYY-MM-DD); "today" is the day the data was built for, moved on by the device's clock.
  const dayNum = s => { const [y, m, d] = s.split("-").map(Number); return Date.UTC(y, m - 1, d) / 864e5; };
  const todayNum = () => { const t = new Date(); return Math.max(dayNum(state.data.today), Date.UTC(t.getFullYear(), t.getMonth(), t.getDate()) / 864e5); };
  const fmt = s => new Date(dayNum(s) * 864e5).toLocaleDateString(undefined, {month: "short", day: "numeric", timeZone: "UTC"});
  function closes(j) {
    if (!j.closing_date) return {text: j.closing_text || "Open until filled", cls: ""};
    const n = dayNum(j.closing_date) - todayNum();
    if (n < 0) return {text: `Closed ${fmt(j.closing_date)}`, cls: "past"};
    const left = n === 0 ? "today" : n === 1 ? "tomorrow" : `in ${n} days`;
    return {text: `Closes ${fmt(j.closing_date)} · ${left}`, cls: n <= 3 ? "soon" : ""};
  }
  const isNew = j => j.first_seen && todayNum() - dayNum(j.first_seen) <= 2;
  const nameOf = id => ((state.data.sources || []).find(s => s.id === id) || {}).name || id;

  function filtered(f = state.filters) {
    const words = state.q.toLowerCase().split(/\s+/).filter(Boolean);
    const today = todayNum();
    let out = state.data.jobs.filter(j => (!j.closing_date || dayNum(j.closing_date) >= today) &&
      matches(j, f) &&
      words.every(w => j._s.includes(w)));
    const by = {
      closing: (a, b) => (a.closing_date || "9999").localeCompare(b.closing_date || "9999") || a.title.localeCompare(b.title),
      new: (a, b) => (b.first_seen || "").localeCompare(a.first_seen || "") || a.title.localeCompare(b.title),
    }[state.sort] || (() => 0);
    return out.sort((a, b) => Number(!localMatch(a, f)) - Number(!localMatch(b, f)) || by(a, b));
  }

  function fillSelect(sel, first, items, value) {
    sel.replaceChildren(el("option", {value: ""}, first), ...items.map(([v, t]) => el("option", {value: v}, t)));
    sel.value = items.some(([v]) => v === value) ? value : "";
  }

  const education = {
    "No formal education": /no (?:formal education|degree, certificate or diploma|education required)/i,
    "High school": /high school (?:diploma|graduation|completion|certificate)|grade (?:12|xii)\b|secondary school (?:diploma|graduation)/i,
    "Certificate or diploma": /\b(?:college diploma|diploma in|post.secondary (?:certificate|diploma)|trade certificate|journeyperson certificate)/i,
    "Bachelor’s degree": /\b(?:bachelor|undergraduate degree|university degree|degree in)/i,
    "Master’s degree": /\bmaster['’]?s? degree/i,
    "Doctorate": /\b(?:ph\.?d\b|doctorate|doctoral degree)/i,
  };
  const types = {
    Permanent: /\b(?:permanent|regular|continuing)\b/i,
    "Full-time": /\b(?:full[\s-]?time|ft)\b/i,
    "Part-time": /\b(?:part[\s-]?time|pt)\b/i,
    Temporary: /\btemp(?:orary)?\b/i,
    Casual: /\bcasual\b/i,
    Contract: /\bcontract\b/i,
    Seasonal: /\bseasonal\b/i,
    "Fixed-term contract": /\bfixed[\s-]?term\b/i,
    Apprenticeship: /\bapprentice(?:ship)?\b/i,
    Freelance: /\bfreelanc(?:e|er)\b/i,
    "Internship/co-op": /\b(?:intern(?:ship)?|co-?op)\b/i,
  };

  function indexJob(j) {
    j._cities = Object.entries(j.regions).flatMap(([code, towns]) => towns.map(town => code + "|" + town));
    j._where = Object.entries(j.regions).map(([code, towns]) =>
      towns.length ? towns.join(", ") + ", " + code : state.data.provinces[code]).join(" · ");
    j._s = [j._where, j.title, j.company, j.location, j.employment, j.department, j.salary, j.description].join(" ").toLowerCase();
    const description = j.description || "";
    const status = [j.employment, j.title, ...description.match(/^(?:job type|employment (?:type|status)|position type|employee class|status|hours of work|up to \d+ )[\s:–-]*[^\n]{0,90}/gim) || []].join(" ");
    j._types = Object.keys(types).filter(t => types[t].test(status));
    if (!j._types.length) j._types.push("Others");
    const requirements = description.split(/\n|[.!?] +/).filter(line => !/preferred|an asset|desirable/i.test(line)).join("\n")
      .replace(/(master['’]?s?|doctoral) degree in/gi, "$1 degree");
    j._edu = Object.keys(education).find(k => education[k].test(requirements)) || "Not specified";

    // Keep distinct figures for postings quoting several pay periods.
    j._pay = [];
    const pay = (j.salary || "").replace(/,/g, "");
    for (const m of pay.matchAll(/\$\s*(\d+(?:\.\d+)?)(?:\s*(?:[-–—�]|to)\s*\$?\s*(\d+(?:\.\d+)?))?([^$;]*)/gi)) {
      const low = Number(m[1]), high = Number(m[2] || m[1]);
      const unit = m[3].toLowerCase();
      if (/week|month|daily|day\b/.test(unit)) continue;
      if (/hour|\bhrs?\b/.test(unit)) j._pay.push(["hour", low, high]);
      else if (/year|annu|\byr\b/.test(unit) || low >= 10000) j._pay.push(["year", low, high]);
    }
  }

  function localMatch(j, f) {
    if (f.place) return j._cities.includes(f.place);
    return !f.province || Object.hasOwn(j.regions, f.province);
  }

  function cityOptions(code, value) {
    const choices = state.cities.filter(id => !code || id.startsWith(code + "|"));
    // Earlier versions stored just a name. Migrate it only when unambiguous.
    if (value && !value.includes("|")) {
      const matching = choices.filter(id => id.slice(3) === value);
      value = matching.length === 1 ? matching[0] : "";
    }
    fillSelect($("place"), "All cities and towns", choices.map(id =>
      [id, id.slice(3) + (code ? "" : ", " + id.slice(0, 2))]), value);
  }

  function matches(j, f) {
    return (!f.include.length || f.include.includes(j.source)) && !f.exclude.includes(j.source) &&
      (localMatch(j, f) || j.unresolved) && (!f.edu || f.edu === j._edu) &&
      (!f.types.length || f.types.some(t => j._types.includes(t))) &&
      ((!f.low && !f.high) || j._pay.some(([unit, lo, hi]) => unit === f.period && hi >= Number(f.low) && (!f.high || lo <= Number(f.high))));
  }

  const fields = ["province", "place", "edu", "period", "low", "high"];
  function draft() {
    const f = Object.fromEntries(fields.map(id => [id, $(id).value]));
    f.types = Array.from($("types").querySelectorAll(":checked"), n => n.value);
    f.include = [];
    f.exclude = [];
    for (const sel of $("companies").querySelectorAll("select")) {
      if (sel.value) f[sel.value].push(sel.dataset.id);
    }
    return f;
  }

  function preview() {
    const f = draft();
    $("summary").textContent = f.include.length || f.exclude.length ?
      "· " + f.include.length + " included, " + f.exclude.length + " excluded" : "· All";
    const invalid = f.high && Number(f.high) < Number(f.low);
    $("high").setCustomValidity(invalid ? "Maximum must be at least the minimum." : "");
    const n = filtered(f).length;
    $("apply").textContent = "Show " + n + (n === 1 ? " job" : " jobs");
  }

  function populate(f) {
    cityOptions(f.province, f.place);
    for (const id of fields) $(id).value = f[id];
    $("lookup").value = "";
    $("companies").replaceChildren(...state.data.sources.map(s => {
      const select = el("select", {"data-id": s.id});
      fillSelect(select, "Any", [["include", "Include"], ["exclude", "Exclude"]],
        f.include.includes(s.id) ? "include" : f.exclude.includes(s.id) ? "exclude" : "");
      return el("label", {class: "spread"}, s.name + " (" + s.count + ")", select);
    }));
    $("types").replaceChildren(...[...Object.keys(types), "Others"].map(t =>
      el("label", null, el("input", {type: "checkbox", checked: f.types.includes(t), value: t}), t)));
    preview();
  }

  $("lens").onclick = () => {
    populate(state.filters);
    $("employers").open = false;
    $("filters").showModal();
    document.querySelector(".fields").scrollTop = 0;
  };
  $("cancel").onclick = () => $("filters").close();
  $("clear").onclick = () => populate(defaults);
  $("criteria").oninput = e => {
    if (e.target === $("province")) cityOptions(e.target.value, $("place").value);
    if (e.target !== $("lookup")) return preview();
    const q = e.target.value.trim().toLowerCase();
    for (const label of $("companies").children) label.hidden = !label.firstChild.textContent.toLowerCase().includes(q);
  };
  $("criteria").onsubmit = e => {
    e.preventDefault();
    $("filters").close();
    applyFilters(draft());
  };

  const starred = () => location.hash === "#/starred" || location.hash.startsWith("#/starred/job/");
  const tracking = () => location.hash === "#/tracker";
  const base = () => starred() ? "#/starred" : "#";
  let month, selected = "";
  const iso = date => date.toISOString().slice(0, 10);

  function star(j) {
    const on = stars.has(j.key);
    return el("button", {class: "star", "aria-pressed": String(on), "data-key": j.key,
      "aria-label": "Star " + j.title, onclick: () => {
        if (stars !== guest) {
          account.toggle(j.key, on);
          if (on && stages && stages[j.key]) account.setStage(j.key, null);
        }
        else if (account) account.signInAndStar(j.key);
        else alert("Starring jobs needs a Google sign-in, which isn't available right now. Please try again later.");
      }}, icon("star"));
  }

  function updateLibrary() {
    $("saved").textContent = stars.size;
    const view = tracking() ? "trackerLink" : starred() ? "library" : "explore";
    for (const id of ["library", "explore", "trackerLink"]) {
      if (id === view) $(id).setAttribute("aria-current", "page");
      else $(id).removeAttribute("aria-current");
    }
    document.body.classList.toggle("savedView", starred());
    document.body.classList.toggle("trackerView", tracking());
    $("tracker").hidden = !tracking();
  }

  function calendar(jobs) {
    const counts = new Map();
    for (const j of jobs) {
      const date = j.closing_date || "unknown";
      counts.set(date, (counts.get(date) || 0) + 1);
    }
    if (!counts.has(selected)) selected = "";
    const today = iso(new Date(todayNum() * 864e5));
    if (!month) month = (jobs.find(j => j.closing_date)?.closing_date || today).slice(0, 7);
    const first = new Date(month + "-01T00:00:00Z");
    const label = first.toLocaleDateString(undefined, {month: "long", year: "numeric", timeZone: "UTC"});
    const arrow = step => el("button", {"aria-label": step < 0 ? "Previous month" : "Next month", onclick: () => {
      first.setUTCMonth(first.getUTCMonth() + step);
      month = iso(first).slice(0, 7);
      selected = "";
      draw();
    }}, step < 0 ? "‹" : "›");
    const choose = (key, ...children) => el("button", {"aria-pressed": String(selected === key),
      "aria-label": key === "unknown" ? "No deadline" : key + ", " + counts.get(key) + " closing",
      onclick: () => { selected = selected === key ? "" : key; draw(); }}, ...children);
    const grid = el("div", {class: "days"}, ..."SMTWTFS".split("").map(d => el("strong", null, d)));
    for (let i = 0; i < first.getUTCDay(); i++) grid.append(el("i"));
    for (let d = 1; d <= 31; d++) {
      const date = new Date(first);
      date.setUTCDate(d);
      const key = iso(date);
      if (!key.startsWith(month)) break;
      const cell = counts.has(key) ? choose(key, String(d), el("b", null, String(counts.get(key)))) : el("span", null, String(d));
      if (key === today) cell.setAttribute("aria-current", "date");
      grid.append(cell);
    }
    $("calendar").replaceChildren(el("h2", null, "Starred jobs"),
      el("small", null, "Select a highlighted day to see which jobs close. " +
        (stars === guest ? "Sign in with Google to star jobs." : "Only open starred jobs appear here.")),
      el("div", {class: "spread"}, arrow(-1), el("strong", {"aria-live": "polite"}, label), arrow(1)), grid,
      el("div", {class: "spread"}, el("button", {onclick: () => { selected = ""; draw(); }}, "All dates (" + jobs.length + ")"),
        counts.has("unknown") ? choose("unknown", "No deadline (" + counts.get("unknown") + ")") : null));
  }

  function monogram(j, name = nameOf(j.source)) {
    const words = name.split(/\s+/).filter(w => !/^(of|the|and|de|du|&)$/i.test(w));
    const initials = words.length === 1 ? words[0].slice(0, 2) : words.slice(0, 3).map(w => w[0]).join("");
    const hue = [...j.source].reduce((sum, ch) => sum + ch.charCodeAt(0), 0) % 6;
    return el("span", {class: "mark tone" + hue, "aria-hidden": "true"}, initials.toUpperCase());
  }

  function row(j, active) {
    const c = closes(j);
    const uncertain = !starred() && !localMatch(j, state.filters);
    const where = j._cities.length > 3 ? j._cities.length + " municipalities" : j._where || j.location;
    const a = el("a", {href: base() + "/job/" + encodeURIComponent(j.key), class: active ? "row sel" : "row",
      "aria-current": active ? "true" : null},
      el("span", {class: "org"}, monogram(j), nameOf(j.source),
        isNew(j) ? el("span", {class: "new"}, "New") : null),
      el("span", {class: "t"}, j.title),
      el("span", {class: "meta"},
        where ? el("span", null, icon("pin"), where) : null,
        j.employment && j.employment.length < 45 ? el("span", null, icon("job"), j.employment) : null),
      uncertain ? el("span", {class: "uncertain"}, "Multiple locations · selected area unconfirmed") : null,
      j.salary && j.salary.length < 65 ? el("span", {class: "pay"}, icon("pay"), j.salary) : null,
      el("span", {class: "cl " + c.cls}, icon("clock"), c.text),
      j.description ? null : el("span", {class: "notext"}, "Posting text on employer site"));
    return el("li", null, a, star(j));
  }

  function applyFilters(f) {
    state.filters = f;
    state.shown = PAGE;
    save();
    draw();
  }

  $("region").onchange = () => applyFilters({...state.filters, province: $("region").value, place: ""});

  function showFilters(f) {
    const chips = [];
    function add(label, reset) {
      if (!label) return;
      chips.push(el("button", {"aria-label": "Remove " + label, onclick: () => {
        applyFilters({...state.filters, ...reset});
        $("lens").focus({preventScroll: true});
      }}, label, icon("close")));
    }
    add(f.province && state.data.provinces[f.province], {province: "", place: ""});
    add(f.place && f.place.slice(3), {place: ""});
    add(f.edu, {edu: ""});
    if (f.low || f.high) add((f.low ? "$" + f.low : "$0") + (f.high ? "–$" + f.high : "+") +
      (f.period === "hour" ? "/hr" : "/yr"), {low: "", high: ""});
    for (const k of ["include", "exclude", "types"]) {
      for (const id of f[k]) add(k === "types" ? id : (k === "exclude" ? "Except " : "") + nameOf(id),
        {[k]: f[k].filter(item => item !== id)});
    }
    $("chips").hidden = !chips.length || starred();
    $("chips").replaceChildren(...chips, el("button", {class: "reset", onclick: () => {
      applyFilters({...defaults});
      $("lens").focus({preventScroll: true});
    }}, "Clear filters"));
  }

  const desktop = matchMedia("(min-width: 860px)");
  desktop.addEventListener("change", () => draw());

  function draw(navigating = false) {
    if (!state.data) return;
    updateLibrary();
    if (tracking()) {
      document.title = "Tracker · Job Finder";
      return drawTracker();
    }
    document.querySelector(".controls").hidden = starred();
    $("calendar").hidden = !starred();
    const f = state.filters;
    const n = [f.include.length || f.exclude.length, f.province || f.place, f.edu, f.low || f.high, f.types.length].filter(Boolean).length;
    $("region").value = f.province;
    showFilters(f);
    $("lensLabel").textContent = n ? "Job Lens (" + n + ")" : "Job Lens";
    document.querySelector(".sort").hidden = starred();
    let list;
    if (starred()) {
      list = state.data.jobs.filter(j => stars.has(j.key)).sort((a, b) => (a.closing_date || "9999").localeCompare(b.closing_date || "9999"));
      calendar(list);
      if (selected) list = list.filter(j => (j.closing_date || "unknown") === selected);
    } else list = filtered();
    $("count").textContent = (list.length === 1 ? "1 job" : `${list.length} jobs`) + (!starred() && state.q ? ` matching “${state.q}”` : "");
    if (!starred() && (f.province || f.place)) {
      const uncertain = list.filter(j => !localMatch(j, f)).length;
      if (uncertain) $("count").textContent += " · " + (list.length - uncertain) + " local, " + uncertain + " unconfirmed";
    }
    const key = current();
    const linked = key && state.data.jobs.find(j => j.key === key);
    // Opening a deep link must work even when saved filters exclude that job.
    if (linked && !navigating && !list.includes(linked)) {
      history.replaceState(null, "", starred() ? "#/starred" : "#/");
    }
    const visible = list.slice(0, starred() ? list.length : state.shown);
    const previewJob = desktop.matches && (visible.find(j => j.description &&
      !/this position has been filled/i.test(j.description)) || list[0]);
    const job = current() ? linked : previewJob;
    $("rows").replaceChildren(...visible.map(j => row(j, job === j)));
    const empty = starred() ? (stars === guest ? "Sign in with Google, then tap the star beside a job to save it here." :
      "Tap the star beside a job to save it here.") : "No jobs match. Clear your search or adjust Job Lens.";
    if (!list.length) $("rows").append(el("li", {class: "none muted"}, empty));
    $("more").hidden = starred() || list.length <= state.shown;
    $("more").textContent = `Show more (${list.length - state.shown} left)`;
    document.body.classList.toggle("reading", !!current() && !!linked);
    if (!job || $("pane").dataset.key !== job.key || navigating) {
      $("pane").dataset.key = job ? job.key : "";
      $("pane").replaceChildren(job ? detail(job) :
        el("div", {class: "empty muted"}, icon(starred() ? "star" : "search"),
          current() ? "That job has closed or is no longer listed." : empty));
      $("pane").scrollTop = 0;
    }
    document.title = current() && linked ? `${linked.title} · Job Finder` : starred() ? "Starred · Job Finder" : "Job Finder";
    if (navigating && linked) {
      if (!desktop.matches) window.scrollTo(0, 0);
      $("pane").focus({preventScroll: true});
    }
  }

  // Application tracker. Starred jobs still on the board use their live details; jobs that have left the board
  // (closed, taken down) keep the snapshot saved with their stage, so an interview after the closing date isn't lost.
  const todayIso = () => iso(new Date(todayNum() * 864e5));
  function trackedJobs() {
    const live = new Map(state.data.jobs.map(j => [j.key, j]));
    const keys = new Set([...stars, ...Object.keys(stages || {})]);
    return [...keys].map(key => {
      const saved = (stages || {})[key];
      const job = live.get(key);
      if (!job && !saved) return null;
      const stage = STAGES.some(s => s.id === saved?.stage) ? saved.stage : "preparing";
      return {key, job, saved, stage,
        title: job ? job.title : saved.title || "Untitled job",
        employer: job ? nameOf(job.source) : saved.employer || saved.source || "Employer",
        source: job ? job.source : saved.source || "",
        url: job ? null : webLink(saved.url),
        closing: job ? job.closing_date : saved.closing || "",
        updated: saved?.updated || ""};
    }).filter(Boolean).sort((a, b) => (b.updated || "").localeCompare(a.updated || "") ||
      (a.closing || "9999").localeCompare(b.closing || "9999") || a.title.localeCompare(b.title));
  }

  async function moveTo(item, stage) {
    if (item.stage === stage && item.saved) return;
    const j = item.job;
    const entry = {stage, title: item.title.slice(0, 200), employer: item.employer.slice(0, 120),
      source: item.source.slice(0, 80), url: (j ? webLink(j.url) || webLink(j.apply_url) : item.url) || "",
      closing: item.closing || "", updated: todayIso()};
    movedKey = item.key;
    const ok = await account.setStage(item.key, entry);
    if (!ok) {
      movedKey = null;
      $("trackerStatus").textContent = "Couldn’t save that move. Check your connection and try again.";
    }
  }

  async function untrack(item) {
    const ok = await account.setStage(item.key, null);
    if (ok && stars.has(item.key)) account.toggle(item.key, true);
    if (!ok) $("trackerStatus").textContent = "Couldn’t remove that job. Check your connection and try again.";
  }

  const viewNames = new Map();
  function trackerCard(item, editable) {
    const stage = STAGES.find(s => s.id === item.stage);
    const href = item.job ? (stars.has(item.key) ? "#/starred" : "#") + "/job/" + encodeURIComponent(item.key) : item.url;
    const title = href ? el("a", {class: "t", href, target: item.job ? null : "_blank",
      rel: item.job ? null : "noopener noreferrer"}, item.title) : el("span", {class: "t"}, item.title);
    let when;
    if (!item.job) when = el("span", {class: "cl past-post"}, icon("clock"), "No longer on the board");
    else {
      const c = closes(item.job);
      when = el("span", {class: "cl " + c.cls}, icon("clock"), c.text);
    }
    const select = el("select", {"aria-label": "Stage for " + item.title, disabled: !editable,
      onchange: e => moveTo(item, e.target.value)}, ...STAGES.map(s => el("option", {value: s.id}, s.label)));
    select.value = item.stage;
    if (!viewNames.has(item.key)) viewNames.set(item.key, "tk" + viewNames.size);
    const card = el("li", {class: "tk-card", "data-key": item.key, draggable: editable ? "true" : null},
      el("div", {class: "org"}, monogram({source: item.source || item.employer}, item.employer),
        el("span", {class: "who"}, item.employer),
        editable ? el("button", {class: "tk-remove", title: "Remove from tracker",
          "aria-label": "Remove " + item.title + " from tracker", onclick: () => untrack(item)}, icon("close")) : null),
      title, when,
      el("div", {class: "tk-foot"},
        el("label", {class: "tk-stage stage-" + stage.id}, el("span", {class: "dot", "aria-hidden": "true"}), select,
          el("span", {"data-icon": "down"}, icon("down"))),
        item.updated ? el("small", null, "Moved " + fmt(item.updated)) : null));
    card.style.viewTransitionName = viewNames.get(item.key);
    card.addEventListener("dragstart", e => {
      e.dataTransfer.setData("text/plain", item.key);
      e.dataTransfer.effectAllowed = "move";
      requestAnimationFrame(() => card.classList.add("lifted"));
    });
    card.addEventListener("dragend", () => card.classList.remove("lifted"));
    return card;
  }

  function drawTracker() {
    const signedIn = stars !== guest && stages !== null;
    const editable = signedIn && stageStatus === "ready";
    const items = signedIn ? trackedJobs() : [];
    const by = Object.fromEntries(STAGES.map(s => [s.id, items.filter(i => i.stage === s.id)]));
    const n = id => by[id].length;
    // One line that reads like a person counting, not a dashboard.
    const parts = [n("applied") && n("applied") + " applied", n("interview") && n("interview") + (n("interview") === 1 ? " interview" : " interviews"),
      n("accepted") && n("accepted") + " accepted"].filter(Boolean);
    $("trackerSummary").textContent = !signedIn ? "Follow every starred job from first look to final answer." :
      !items.length ? "Nothing tracked yet." :
      (items.length === 1 ? "1 job" : items.length + " jobs") + " tracked" + (parts.length ? " · " + parts.join(", ") : "");
    $("trackerStatus").textContent = !account ? (document.documentElement.dataset.project && !accountFailed ?
      "Connecting…" : "Sign-in isn’t available right now, so stages can’t be saved.") :
      !signedIn ? "" : stageStatus === "error" ? "Stages can’t be loaded right now. Your stars are safe; reload to try again." :
      stageStatus === "loading" ? "Loading your stages…" : "";
    $("trackerFlow").replaceChildren(...(items.length ? STAGES.filter(s => n(s.id)).map(s =>
      el("span", {class: "stage-" + s.id, style: "flex-grow:" + n(s.id)})) : []));
    $("trackerFlow").hidden = !items.length;
    if (!signedIn) {
      $("trackerTabs").replaceChildren();
      $("trackerBoard").replaceChildren(el("div", {class: "tk-welcome"},
        el("div", {class: "tk-preview", "aria-hidden": "true"}, ...STAGES.map(s =>
          el("span", {class: "stage-" + s.id}, el("i"), s.label))),
        el("h2", null, "Sign in to track your applications"),
        el("p", null, "Every job you star gets a stage, from preparing to a final answer. Your stages follow you to any device."),
        account ? el("button", {class: "btn primary", onclick: () => account.signIn()}, "Sign in with Google") : null));
      return;
    }
    $("trackerTabs").replaceChildren(...STAGES.map(s => el("button", {class: "stage-" + s.id,
      "aria-pressed": String(trackerTab === s.id), onclick: () => { trackerTab = s.id; draw(); }},
      el("span", {class: "dot", "aria-hidden": "true"}), s.label, el("b", null, String(n(s.id))))));
    $("trackerBoard").replaceChildren(...STAGES.map(s => {
      const list = el("ol", {class: "tk-list"}, ...by[s.id].map(item => trackerCard(item, editable)));
      if (!by[s.id].length) list.append(el("li", {class: "tk-empty"}, s.empty));
      const col = el("section", {class: "tk-col stage-" + s.id + (trackerTab === s.id ? " current" : ""),
        "aria-labelledby": "col-" + s.id},
        el("h2", {id: "col-" + s.id}, el("span", {class: "dot", "aria-hidden": "true"}), s.label,
          el("b", {"aria-label": n(s.id) + (n(s.id) === 1 ? " job" : " jobs")}, String(n(s.id)))), list);
      if (editable) {
        col.addEventListener("dragover", e => { e.preventDefault(); e.dataTransfer.dropEffect = "move"; col.classList.add("over"); });
        col.addEventListener("dragleave", e => { if (!col.contains(e.relatedTarget)) col.classList.remove("over"); });
        col.addEventListener("drop", e => {
          e.preventDefault();
          col.classList.remove("over");
          const item = items.find(i => i.key === e.dataTransfer.getData("text/plain"));
          if (item) moveTo(item, s.id);
        });
      }
      return col;
    }));
  }

  // A moved card glides to its new column (where the browser supports view transitions and motion is welcome).
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  function redraw() {
    const glide = movedKey && tracking() && document.startViewTransition && !calm.matches;
    movedKey = null;
    if (glide) document.startViewTransition(() => draw());
    else draw();
  }

  // Posting text: one line per paragraph as saved; short lines without a full stop read as headings, "•"/"-" as bullets.
  function body(text) {
    const out = [];
    let ul = null;
    for (const raw of text.split(/\n+/)) {
      const line = raw.trim();
      if (!line) continue;
      const bullet = line.match(/^[•\-–*·▪●]\s*(.+)$/);
      if (bullet) { if (!ul) out.push(ul = el("ul")); ul.append(el("li", null, bullet[1])); continue; }
      ul = null;
      const heading = line.length <= 70 && !/[.,;!?]$/.test(line) && !/:./.test(line) && /^[A-Z0-9]/.test(line) && line.split(" ").length <= 9;
      const lv = !heading && line.match(/^([A-Z][^:]{1,40}):\s+(.+)$/);
      out.push(heading ? el("h3", null, line.replace(/:$/, "")) : lv ? el("p", null, el("strong", null, lv[1] + ": "), lv[2]) : el("p", null, line));
    }
    return out;
  }

  function fact(symbol, label, value) {
    return value ? el("div", {class: "fact"}, el("dt", null, icon(symbol), label), el("dd", null, value)) : null;
  }

  function copyLink(j) {
    const button = el("button", {class: "copy", title: "Copy link", "aria-label": "Copy job link"}, icon("link"));
    const status = el("span", {class: "feedback", role: "status"});
    let timer;
    button.onclick = async () => {
      const link = new URL("#/job/" + encodeURIComponent(j.key), location.href).href;
      try {
        await navigator.clipboard.writeText(link);
        status.textContent = "Link copied";
      } catch (e) {
        window.prompt("Copy this job link", link);
      }
      clearTimeout(timer);
      timer = setTimeout(() => { status.textContent = ""; }, 2000);
    };
    return el("div", {class: "share"}, button, status);
  }

  const reports = document.documentElement.dataset.reports;
  $("settings").onclick = () => $("preferences").showModal();
  $("closePrefs").onclick = () => $("preferences").close();
  if (reports) {
    $("siteIssue").hidden = false;
    $("siteIssue").onclick = () => { $("preferences").close(); report(); };
    document.addEventListener("keydown", e => {
      if (e.defaultPrevented || e.isComposing || e.target.isContentEditable ||
          e.target.closest?.('input, textarea, select, [role="textbox"], [role="searchbox"]')) return;
      if (e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (!e.repeat) window.open(document.documentElement.dataset.inbox, "_blank", "noopener,noreferrer");
      }
    });
  }

  async function report(job) {
    const kind = job ? "job" : "site";
    const context = job ? {job: job.key, title: job.title, employer: nameOf(job.source)} : {};
    const modal = $("issue"), send = $("sendIssue"), reason = $("reason"), details = $("details");
    $("issueForm").reset();
    $("issueTitle").textContent = job ? "Report this job" : "Report a website issue";
    $("subject").textContent = job ? context.title + " · " + context.employer : "Job Finder";
    $("receipt").textContent = "";
    $("leave").textContent = "Cancel";
    $("leave").onclick = () => modal.close();
    send.hidden = false;
    send.disabled = true;
    reason.disabled = details.disabled = false;
    reason.replaceChildren(new Option("Choose a reason", ""));
    reason.onchange = () => {
      details.required = reason.value === "Other";
      $("optional").hidden = details.required;
      details.setCustomValidity("");
    };
    details.oninput = () => details.setCustomValidity("");
    reason.onchange();
    modal.showModal();
    try {
      const {reasons} = await import("./reasons.js");
      for (const label of reasons[kind]) reason.add(new Option(label, label));
      send.disabled = false;
    } catch {
      $("receipt").textContent = "Couldn’t load reasons. Refresh the page and try again.";
      return;
    }
    modal.oncancel = e => { if ($("leave").disabled) e.preventDefault(); };
    let requestId, previous;
    $("issueForm").onsubmit = async e => {
      e.preventDefault();
      if (send.disabled || send.hidden) return;
      if (details.required && !details.value.trim()) {
        details.setCustomValidity("Please describe the issue.");
        return details.reportValidity();
      }
      $("receipt").textContent = "Sending…";
      send.disabled = $("leave").disabled = reason.disabled = details.disabled = true;
      try {
        const data = {...context, kind, reason:reason.value, details:details.value.trim()};
        const content = JSON.stringify(data);
        if (content !== previous) requestId = crypto.randomUUID();
        previous = content;
        const res = await fetch(reports, {method:"POST", credentials:"omit", referrerPolicy:"no-referrer",
          headers:{"Content-Type":"text/plain;charset=UTF-8"}, signal:AbortSignal.timeout(30000),
          body:JSON.stringify({...data,requestId})});
        if (res.status === 429) throw new Error("limit");
        const receipt = await res.json();
        if (receipt.limited) throw new Error("limit");
        if (!res.ok || receipt.received !== true) throw new Error();
        $("receipt").textContent = "Thanks! Your report was sent.";
        send.hidden = true;
        $("leave").textContent = "Done";
      } catch (err) {
        $("receipt").textContent = err.message === "limit" ? "Please wait a minute before sending again." :
          "Couldn’t confirm delivery. Check your connection and try again.";
        send.disabled = reason.disabled = details.disabled = false;
      } finally {
        $("leave").disabled = false;
      }
    };
  }

  function detail(j) {
    const c = closes(j);
    const url = webLink(j.url), applyUrl = webLink(j.apply_url);
    const action = (label, href, primary) => el("a", {class: primary ? "btn primary" : "btn",
      href, target: "_blank", rel: "noopener noreferrer"}, label, icon("external"));
    const locationText = j._where || j.location;
    return el("article", {class: "post"},
      el("a", {class: "back", href: starred() ? "#/starred" : "#/"}, icon("back"), starred() ? "Starred jobs" : "All jobs"),
      el("div", {class: "postbar"},
        el("div", {class: "org"}, monogram(j),
          el("div", null, el("strong", null, nameOf(j.source)),
            j.first_seen ? el("small", null, "First seen " + fmt(j.first_seen)) : null)),
        copyLink(j), star(j)),
      el("h2", null, j.title),
      el("div", {class: "meta"},
        locationText ? el("span", null, icon("pin"), locationText) : null,
        el("span", {class: "cl " + c.cls}, icon("calendar"), c.text)),
      el("dl", {class: "facts"},
        fact("pay", "Salary", j.salary), fact("job", "Job type", j.employment),
        fact("building", "Department", j.department),
        j.location && j.location !== locationText ? fact("pin", "Posting location", j.location) : null,
        fact("mail", "Apply by email", j.email)),
      j.check ? el("div", {class: "notice check"}, el("p", null, "Check before applying: " + j.check.join("; ") + "."),
        el("p", null, "Never pay, buy gift cards or share banking details to get a job.")) : null,
      el("div", {class: "actions"},
        url ? action("Open on employer site", url, true) : null,
        applyUrl && applyUrl !== url ? action("Apply", applyUrl, !url) : null,
        reports ? el("button", {class:"flag", onclick:() => report(j)}, "⚑ Report job") : null),
      el("h3", {class: "sectionTitle"}, "Job description"),
      j.description
        ? el("div", {class: "text"}, body(j.description))
        : el("div", {class: "notice"}, el("p", null, "This employer’s posting text can’t be shown here yet."),
            el("p", null, "Open it on the employer site to read the full posting.")));
  }

  const current = () => { const m = location.hash.match(/^#(?:\/starred)?\/job\/(.+)$/); return m ? decodeURIComponent(m[1]) : null; };
  // Keep the list position when a phone user returns from a posting.
  let listPosition = null;
  $("rows").addEventListener("click", e => {
    const link = e.target.closest(".row");
    if (!desktop.matches && link && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
      listPosition = {y: window.scrollY, hash: link.hash, library: starred()};
    }
  });

  let lastView = "";
  function route() {
    if (!state.data) return;
    const view = tracking() ? "tracker" : starred() ? "starred" : "explore";
    const entered = view !== lastView;
    lastView = view;
    if (tracking()) {
      draw(true);
      if (entered) { window.scrollTo(0, 0); $("trackerTitle").focus({preventScroll: true}); }
      return;
    }
    if ($("calendar").hidden === starred()) {
      selected = "";
      month = null;
      window.scrollTo(0, 0);
    }
    draw(true);
    if (!current() && listPosition) {
      if (!desktop.matches && listPosition.library === starred()) {
        const link = Array.from($("rows").querySelectorAll(".row")).find(a => a.hash === listPosition.hash);
        if (link) {
          window.scrollTo(0, listPosition.y);
          link.focus({preventScroll: true});
        }
      }
      listPosition = null;
    }
  }

  async function load() {
    let data;
    try {
      const published = document.documentElement.dataset.board;
      const r = await fetch(published || "/api/board", {cache: "no-store"});
      if (!r.ok && published) throw new Error("The jobs aren’t published yet. Run the Publish site workflow on GitHub.");
      data = await r.json(); if (!r.ok) throw new Error(data.error || "Couldn’t load jobs.");
    } catch (e) { $("made").textContent = e.message || "Couldn’t load jobs."; return; }
    // A static deployment may outlive a browser check. Keep ordinary board entries untouched.
    const browserNow = Date.now();
    const browserDay = new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/Vancouver", year: "numeric", month: "2-digit", day: "2-digit"
    }).format(browserNow);
    data.jobs = data.jobs.filter(j => {
      if (!j.browser_checked) return true;
      const age = browserNow - Date.parse(j.browser_checked);
      return age >= 0 && age < 86400000 && j.closing_date > browserDay;
    });
    data.count = data.jobs.length;
    for (const source of data.sources) source.count = data.jobs.filter(j => j.source === source.id).length;
    state.data = data;
    data.jobs.forEach(indexJob);
    const available = new Set(data.jobs.map(j => j.key));
    for (const key of stars) if (!available.has(key)) stars.delete(key);
    const when = data.made.replace(/^(\d{4})-(\d\d)-(\d\d) /, (_, y, m, d) => fmt(`${y}-${m}-${d}`) + ", ");
    $("made").textContent = `${data.count} open jobs from ${data.sources.length} employers`;
    $("updated").textContent = "Updated " + when + " MT";
    $("updated").title = "Edmonton time";
    const f = state.filters;
    const active = id => data.sources.some(s => s.id === id);
    f.include = f.include.filter(active);
    f.exclude = f.exclude.filter(active);
    state.cities = [...new Set(data.jobs.flatMap(j => j._cities))].sort((a, b) =>
      a.slice(3).localeCompare(b.slice(3), "en-CA") || a.localeCompare(b));
    fillSelect($("province"), "All provinces and territories", Object.entries(data.provinces), f.province);
    f.province = $("province").value;
    fillSelect($("region"), "All locations", Object.entries(data.provinces), f.province);
    $("region").disabled = false;
    cityOptions(f.province, f.place);
    f.place = $("place").value;
    fillSelect($("edu"), "Any education", [...Object.keys(education), "Not specified"].map(k => [k, k]), f.edu);
    $("sort").value = state.sort;
    $("lens").disabled = false;
    const config = document.documentElement.dataset;
    if (config.project) {
      $("account").hidden = false;
      $("syncStatus").textContent = "Connecting…";
      import("./account.js").then(module => module.connect(config, keys => {
        stars = keys ? new Set(keys.filter(key => available.has(key))) : guest;
        draw();
      }, (entries, status) => {
        stages = entries;
        stageStatus = status;
        redraw();
      })).then(client => { account = client; draw(); }).catch(() => {
        accountFailed = true;
        draw();
        $("syncStatus").textContent = "Sign-in unavailable right now, so jobs can't be starred. Reload to try again.";
      });
    }
    route();
  }

  let typing;
  $("q").addEventListener("input", e => { clearTimeout(typing); typing = setTimeout(() => { state.q = e.target.value.trim(); state.shown = PAGE; draw(); }, 120); });
  $("sort").addEventListener("change", e => { state.sort = e.target.value; save(); draw(); });
  $("more").addEventListener("click", () => { state.shown += PAGE; draw(); });
  window.addEventListener("hashchange", route);
  load();
})();
