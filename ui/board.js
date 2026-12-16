// Job Finder: the job board. Every open job from every employer, with its full posting text. No profile, no matching.
// Data: the published site reads board.json (named on <html data-board>); the Codespace version reads /api/board.
"use strict";
(function () {
  const PAGE = 60;
  const STORE = "jf-board";
  const $ = id => document.getElementById(id);
  const state = {data: null, q: "", source: "", place: "", sort: "closing", shown: PAGE};
  try { Object.assign(state, JSON.parse(localStorage.getItem(STORE) || "{}"), {shown: PAGE}); } catch (e) { /* defaults */ }
  const save = () => { try { localStorage.setItem(STORE, JSON.stringify({source: state.source, place: state.place, sort: state.sort})); } catch (e) { /* private window */ } };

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

  function filtered() {
    const words = state.q.toLowerCase().split(/\s+/).filter(Boolean);
    const today = todayNum();
    let out = state.data.jobs.filter(j => (!j.closing_date || dayNum(j.closing_date) >= today) &&
      (!state.source || j.source === state.source) && (!state.place || (j.places || []).includes(state.place)) &&
      words.every(w => j._s.includes(w)));
    const by = {
      closing: (a, b) => (a.closing_date || "9999").localeCompare(b.closing_date || "9999") || a.title.localeCompare(b.title),
      new: (a, b) => (b.first_seen || "").localeCompare(a.first_seen || "") || a.title.localeCompare(b.title),
      title: (a, b) => a.title.localeCompare(b.title),
      employer: (a, b) => nameOf(a.source).localeCompare(nameOf(b.source)) || a.title.localeCompare(b.title),
    }[state.sort] || (() => 0);
    return out.sort(by);
  }

  function fillSelect(sel, first, items, value) {
    sel.replaceChildren(el("option", {value: ""}, first), ...items.map(([v, t]) => el("option", {value: v}, t)));
    sel.value = items.some(([v]) => v === value) ? value : "";
  }

  function drawChips() {
    const all = [{id: "", name: "All employers", count: state.data.count}, ...state.data.sources];
    $("chips").replaceChildren(...all.map(s => el("button", {
      type: "button", class: "chip" + (state.source === s.id ? " on" : ""), "aria-pressed": String(state.source === s.id),
      onclick: () => { state.source = s.id; $("source").value = s.id; state.shown = PAGE; save(); draw(); },
    }, s.name, el("span", {class: "n"}, String(s.count)))));
  }

  function row(j) {
    const c = closes(j);
    const a = el("a", {href: "#/job/" + encodeURIComponent(j.key), class: "row" + (j.key === current() ? " sel" : "")},
      el("span", {class: "t"}, j.title, isNew(j) ? el("span", {class: "new"}, "New") : null),
      el("span", {class: "who"}, [nameOf(j.source), j.location].filter(Boolean).join(" · ")),
      el("span", {class: "meta"}, el("span", {class: "cl " + c.cls}, c.text), j.employment ? el("span", null, j.employment) : null,
        j.description ? null : el("span", {class: "notext"}, "Posting text on employer site")));
    return el("li", null, a);
  }

  function draw() {
    const list = filtered();
    drawChips();
    $("count").textContent = (list.length === 1 ? "1 job" : `${list.length} jobs`) + (state.q ? ` matching “${state.q}”` : "");
    $("rows").replaceChildren(...list.slice(0, state.shown).map(row));
    if (!list.length) $("rows").append(el("li", {class: "none muted"}, "No jobs match. Clear the search or choose All employers."));
    $("more").hidden = list.length <= state.shown;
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
      el("a", {class: "back", href: "#/"}, "‹ All jobs"),
      el("p", {class: "emp"}, nameOf(j.source)),
      el("h2", null, j.title),
      el("p", {class: "cl " + c.cls}, c.text),
      j.check ? el("div", {class: "notice check"}, el("p", null, "Check before applying: " + j.check.join("; ") + "."),
        el("p", null, "Never pay, buy gift cards or share banking details to get a job.")) : null,
      el("div", {class: "actions"},
        url ? el("a", {class: "btn primary", href: url, target: "_blank", rel: "noopener noreferrer"}, "Open on employer site") : null, apply),
      el("dl", {class: "facts"}, fact("Location", j.location), fact("Job type", j.employment), fact("Salary", j.salary),
        fact("Department", j.department), fact("Apply by email", j.email), fact("First seen", j.first_seen ? fmt(j.first_seen) : "")),
      j.description
        ? el("div", {class: "text"}, body(j.description))
        : el("div", {class: "notice"}, el("p", null, "This employer’s posting text can’t be shown here yet."),
            el("p", null, "Open it on the employer site to read the full posting.")));
  }

  const current = () => { const m = location.hash.match(/^#\/job\/(.+)$/); return m ? decodeURIComponent(m[1]) : null; };
  function route() {
    if (!state.data) return;
    const key = current(), j = key && state.data.jobs.find(x => x.key === key);
    document.body.classList.toggle("reading", !!j);
    $("pane").replaceChildren(j ? detail(j) : el("div", {class: "empty muted"}, key ? "That job has closed or is no longer listed." : "Choose a job to read the posting."));
    for (const a of document.querySelectorAll(".row")) a.classList.toggle("sel", a.getAttribute("href") === "#/job/" + encodeURIComponent(key || ""));
    if (j) { $("pane").scrollTop = 0; if (!matchMedia("(min-width: 860px)").matches) window.scrollTo(0, 0); $("pane").focus({preventScroll: true}); }
    document.title = j ? `${j.title} · Job Finder` : "Job Finder";
  }

  async function load() {
    let data;
    try {
      const published = document.documentElement.dataset.board;
      const r = await fetch(published || "/api/board", {cache: "no-store"});
      if (!r.ok && published) throw new Error("The jobs aren’t published yet. Run the Publish site workflow on GitHub.");
      data = await r.json(); if (!r.ok) throw new Error(data.error || "Couldn’t load jobs.");
    } catch (e) { $("made").textContent = e.message || "Couldn’t load jobs."; return; }
    for (const j of data.jobs) j._s = [j.title, j.company, j.location, j.employment, j.department, j.salary, j.description].join(" ").toLowerCase();
    state.data = data;
    const when = data.made.replace(/^(\d{4})-(\d\d)-(\d\d) /, (_, y, m, d) => fmt(`${y}-${m}-${d}`) + ", ");
    $("made").textContent = `${data.count} open jobs from ${data.sources.length} employers · updated ${when} (Edmonton time)`;
    fillSelect($("source"), "All employers", data.sources.map(s => [s.id, `${s.name} (${s.count})`]), state.source);
    fillSelect($("place"), "All locations", data.locations.map(p => [p, p]), state.place);
    state.source = $("source").value; state.place = $("place").value;
    $("sort").value = state.sort in {closing: 1, new: 1, title: 1, employer: 1} ? state.sort : "closing";
    draw(); route();
  }

  let typing;
  $("q").addEventListener("input", e => { clearTimeout(typing); typing = setTimeout(() => { state.q = e.target.value.trim(); state.shown = PAGE; draw(); }, 120); });
  $("source").addEventListener("change", e => { state.source = e.target.value; state.shown = PAGE; save(); draw(); });
  $("place").addEventListener("change", e => { state.place = e.target.value; state.shown = PAGE; save(); draw(); });
  $("sort").addEventListener("change", e => { state.sort = e.target.value; save(); draw(); });
  $("more").addEventListener("click", () => { state.shown += PAGE; draw(); });
  window.addEventListener("hashchange", route);
  load();
})();
