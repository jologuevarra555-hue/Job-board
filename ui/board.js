// Job Finder: the job board. Every open job from every employer, with its full posting text. No profile, no matching.
// Data: the published site reads board.json (named on <html data-board>); the Codespace version reads /api/board.
"use strict";
(function () {
  const PAGE = 60;
  const STORE = "jf-board";
  const $ = id => document.getElementById(id);
  const defaults = {include: [], exclude: [], types: [], province: "", place: "", edu: "", period: "year", low: "", high: ""};
  const state = {data: null, q: "", filters: {...defaults}, sort: "closing", shown: PAGE};
  const stars = new Set();
  try {
    const saved = JSON.parse(localStorage.getItem(STORE) || "{}");
    state.filters = {...defaults, place: saved.place || "", include: saved.source ? [saved.source] : [], ...saved.filters};
    if (saved.sort === "new") state.sort = "new";
    for (const key of saved.stars || []) stars.add(key);
  } catch (e) { /* defaults */ }
  function save() {
    try { localStorage.setItem(STORE, JSON.stringify({filters: state.filters, sort: state.sort, stars: [...stars]})); }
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
    state.filters = draft();
    state.shown = PAGE;
    $("filters").close();
    save();
    draw();
  };

  const starred = () => location.hash === "#/starred" || location.hash.startsWith("#/starred/job/");
  const base = () => starred() ? "#/starred" : "#";
  let month, selected = "";
  const iso = date => date.toISOString().slice(0, 10);

  function star(j) {
    const on = stars.has(j.key);
    return el("button", {class: "star", "aria-pressed": String(on), "data-key": j.key,
      "aria-label": "Star " + j.title, onclick: () => {
        if (on) stars.delete(j.key); else stars.add(j.key);
        save();
        if (starred()) {
          if (current() === j.key) location.hash = "#/starred";
          draw();
        } else {
          for (const button of document.querySelectorAll(".star")) {
            if (button.dataset.key !== j.key) continue;
            const next = star(j), focused = button === document.activeElement;
            button.replaceWith(next);
            if (focused) next.focus({preventScroll: true});
          }
          updateLibrary();
        }
      }}, on ? "★" : "☆");
  }

  function updateLibrary() {
    $("library").href = starred() ? "#/" : "#/starred";
    $("library").textContent = starred() ? "‹ All jobs" : "☆ Starred (" + stars.size + ")";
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
      el("small", null, "Select a highlighted day to see which jobs close. Stars are saved in this browser."),
      el("div", {class: "spread"}, arrow(-1), el("strong", {"aria-live": "polite"}, label), arrow(1)), grid,
      el("div", {class: "spread"}, el("button", {onclick: () => { selected = ""; draw(); }}, "All dates (" + jobs.length + ")"),
        counts.has("unknown") ? choose("unknown", "No deadline (" + counts.get("unknown") + ")") : null));
  }

  function row(j) {
    const c = closes(j);
    const uncertain = !starred() && !localMatch(j, state.filters);
    const where = j._cities.length > 3 ? j._cities.length + " municipalities" : j._where || j.location;
    const a = el("a", {href: base() + "/job/" + encodeURIComponent(j.key), class: "row" + (j.key === current() ? " sel" : "")},
      el("span", {class: "t"}, j.title, isNew(j) ? el("span", {class: "new"}, "New") : null),
      el("span", {class: "who"}, [nameOf(j.source), where].filter(Boolean).join(" · ")),
      uncertain ? el("span", {class: "uncertain"}, "Multiple locations · selected area unconfirmed") : null,
      el("span", {class: "meta"}, el("span", {class: "cl " + c.cls}, c.text), j.employment ? el("span", null, j.employment) : null,
        j.description ? null : el("span", {class: "notext"}, "Posting text on employer site")));
    return el("li", null, a, star(j));
  }

  function draw() {
    if (!state.data) return;
    updateLibrary();
    document.querySelector(".controls").hidden = starred();
    $("calendar").hidden = !starred();
    const f = state.filters;
    const n = [f.include.length || f.exclude.length, f.province || f.place, f.edu, f.low || f.high, f.types.length].filter(Boolean).length;
    $("lens").textContent = n ? "Job Lens (" + n + ")" : "Job Lens";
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
    $("rows").replaceChildren(...list.slice(0, starred() ? list.length : state.shown).map(row));
    if (!list.length) $("rows").append(el("li", {class: "none muted"}, starred() ? "Tap the star beside a job to save it here." : "No jobs match. Clear your search or adjust Job Lens."));
    $("more").hidden = starred() || list.length <= state.shown;
    $("more").textContent = `Show more (${list.length - state.shown} left)`;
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

  function fact(label, value) { return value ? el("div", {class: "fact"}, el("dt", null, label), el("dd", null, value)) : null; }

  function detail(j) {
    const c = closes(j);
    const url = webLink(j.url), applyUrl = webLink(j.apply_url);
    const apply = applyUrl && applyUrl !== url ? el("a", {class: "btn", href: applyUrl, target: "_blank", rel: "noopener noreferrer"}, "Apply") : null;
    return el("article", {class: "post"},
      el("a", {class: "back", href: starred() ? "#/starred" : "#/"}, starred() ? "‹ Starred jobs" : "‹ All jobs"),
      star(j),
      el("p", {class: "emp"}, nameOf(j.source)),
      el("h2", null, j.title),
      el("p", {class: "cl " + c.cls}, c.text),
      j.check ? el("div", {class: "notice check"}, el("p", null, "Check before applying: " + j.check.join("; ") + "."),
        el("p", null, "Never pay, buy gift cards or share banking details to get a job.")) : null,
      el("div", {class: "actions"},
        url ? el("a", {class: "btn primary", href: url, target: "_blank", rel: "noopener noreferrer"}, "Open on employer site") : null, apply),
      el("dl", {class: "facts"}, fact("Location", j.location), fact("Municipalities / provinces", j._where), fact("Job type", j.employment), fact("Salary", j.salary),
        fact("Department", j.department), fact("Apply by email", j.email), fact("First seen", j.first_seen ? fmt(j.first_seen) : "")),
      j.description
        ? el("div", {class: "text"}, body(j.description))
        : el("div", {class: "notice"}, el("p", null, "This employer’s posting text can’t be shown here yet."),
            el("p", null, "Open it on the employer site to read the full posting.")));
  }

  const current = () => { const m = location.hash.match(/^#(?:\/starred)?\/job\/(.+)$/); return m ? decodeURIComponent(m[1]) : null; };
  function route() {
    if (!state.data) return;
    if ($("calendar").hidden === starred()) {
      selected = "";
      month = null;
      window.scrollTo(0, 0);
    }
    draw();
    const key = current(), j = key && state.data.jobs.find(x => x.key === key);
    document.body.classList.toggle("reading", !!j);
    $("pane").replaceChildren(j ? detail(j) : el("div", {class: "empty muted"}, key ? "That job has closed or is no longer listed." : "Choose a job to read the posting."));
    if (j) { $("pane").scrollTop = 0; if (!matchMedia("(min-width: 860px)").matches) window.scrollTo(0, 0); $("pane").focus({preventScroll: true}); }
    document.title = j ? `${j.title} · Job Finder` : starred() ? "Starred · Job Finder" : "Job Finder";
  }

  async function load() {
    let data;
    try {
      const published = document.documentElement.dataset.board;
      const r = await fetch(published || "/api/board", {cache: "no-store"});
      if (!r.ok && published) throw new Error("The jobs aren’t published yet. Run the Publish site workflow on GitHub.");
      data = await r.json(); if (!r.ok) throw new Error(data.error || "Couldn’t load jobs.");
    } catch (e) { $("made").textContent = e.message || "Couldn’t load jobs."; return; }
    state.data = data;
    data.jobs.forEach(indexJob);
    const available = new Set(data.jobs.map(j => j.key));
    for (const key of stars) if (!available.has(key)) stars.delete(key);
    const when = data.made.replace(/^(\d{4})-(\d\d)-(\d\d) /, (_, y, m, d) => fmt(`${y}-${m}-${d}`) + ", ");
    $("made").textContent = `${data.count} open jobs from ${data.sources.length} employers · updated ${when} (Edmonton time)`;
    const f = state.filters;
    const active = id => data.sources.some(s => s.id === id);
    f.include = f.include.filter(active);
    f.exclude = f.exclude.filter(active);
    state.cities = [...new Set(data.jobs.flatMap(j => j._cities))].sort((a, b) =>
      a.slice(3).localeCompare(b.slice(3), "en-CA") || a.localeCompare(b));
    fillSelect($("province"), "All provinces and territories", Object.entries(data.provinces), f.province);
    f.province = $("province").value;
    cityOptions(f.province, f.place);
    f.place = $("place").value;
    fillSelect($("edu"), "Any education", [...Object.keys(education), "Not specified"].map(k => [k, k]), f.edu);
    $("sort").value = state.sort;
    $("lens").disabled = false;
    route();
  }

  let typing;
  $("q").addEventListener("input", e => { clearTimeout(typing); typing = setTimeout(() => { state.q = e.target.value.trim(); state.shown = PAGE; draw(); }, 120); });
  $("sort").addEventListener("change", e => { state.sort = e.target.value; save(); draw(); });
  $("more").addEventListener("click", () => { state.shown += PAGE; draw(); });
  window.addEventListener("hashchange", route);
  load();
})();
