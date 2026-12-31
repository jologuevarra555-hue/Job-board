// Job Finder: the job board. Every open job from every employer, with its full posting text. No profile, no matching.
// Data: the published site reads board.json (named on <html data-board>); the Codespace version reads /api/board.
// It has to stay quick however many jobs there are, so whatever needs their full text or a sorting of them all is worked
// out when the site is built (pipeline/site_data.py), and whatever goes through all of them here does so in slices of a few
// thousandths of a second (soon, SLICE), between which the page draws and answers taps. More jobs, or a slower computer,
// then make more slices, never a longer wait.
"use strict";
(function () {
  const PAGE = 60;
  const STORE = "jf-board";
  const $ = id => document.getElementById(id);
  // Employers: `sectors` are whole categories, `include` single employers besides them, `exclude` those left out.
  // `keywords` is the Advanced filter, [["mechanic", "millwright"], ["apprentice"]]: a job needs one of each list.
  const defaults = {sectors: [], include: [], exclude: [], types: [], province: "", place: "", edu: "", period: "year", low: "", high: "", keywords: []};
  // The jobs come in parts (load, below). `at`: all of them by their number in the published list; `whole`: they are all here.
  const state = {data: null, names: new Map(), byKey: new Map(), at: [], whole: false, q: "", filters: {...defaults}, sort: "closing", shown: PAGE};
  const SLICE = 8;                             // thousandths of a second
  const gaps = new MessageChannel(), next = [];
  gaps.port1.onmessage = () => next.shift()();
  function soon(f) { next.push(f); gaps.port2.postMessage(0); }     // after anything that is waiting, such as a tap
  // Stars need a Google sign-in. Signed out, this list stays empty and nothing is kept in the browser.
  const guest = new Set();
  let stars = guest, account = null, accountFailed = false;
  // Application tracker: {jobKey: {stage, title, employer, source, url, closing, updated, applied, interviews: [dates],
  // accepted, rejected, posting: {text, where, salary, ...}}} from the signed-in account. "posting" is the full copy of
  // a starred job (keepCopies below), so it can still be read on Starred and the Tracker after the job closes.
  // A starred job with no entry yet sits in the first stage.
  let stages = null, stageStatus = "ready", trackerTab = "all", movedKey = null;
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
    // Something damaged among them must not stop the page: that one starts afresh.
    for (const [name, usual] of Object.entries(defaults)) {
      const kept = state.filters[name], whole = Array.isArray(usual) ? Array.isArray(kept) : typeof kept === "string";
      if (!whole) state.filters[name] = usual;
    }
    if (saved.sort === "new") state.sort = "new";
    // Older versions kept stars in the browser without a sign-in: remove them.
    if ("stars" in saved) { delete saved.stars; localStorage.setItem(STORE, JSON.stringify(saved)); }
  } catch (e) { /* defaults */ }
  function save() {
    try { localStorage.setItem(STORE, JSON.stringify({filters: {...state.filters, nearby: undefined}, sort: state.sort})); }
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
    next: "m9 6 6 6-6 6",
    public: "M3 21h18M12 3 3.5 8v2h17V8ZM6.5 10v8m5.5-8v8m5.5-8v8M4.5 18h15",
    nonprofit: "M12 20.5S3.5 15.5 3.5 9.3A4.6 4.6 0 0 1 12 6.8a4.6 4.6 0 0 1 8.5 2.5c0 6.2-8.5 11.2-8.5 11.2Z",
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
    help: "M8.5 9a3.5 3.5 0 1 1 5.2 3.1c-1.2.7-1.7 1.3-1.7 2.6M12 18.4v.2",
    track: "M4 4h4.5v16H4Zm5.75 0h4.5v11h-4.5ZM15.5 4H20v7h-4.5Z",
    arrow: "M5 12h14m-6-6 6 6-6 6",
    plus: "M12 5v14M5 12h14",
    minus: "M5 12h14",
    map: "M3 5l6-2 6 2 6-2v16l-6 2-6-2-6 2ZM9 3v16m6-14v16",
    fit: "M4 9V4h5m6 0h5v5m0 6v5h-5M9 20H4v-5",
    expand: "M9 3H3v6m12-6h6v6m0 6v6h-6M9 21H3v-6M3 3l6 6m6 6 6 6",
    shrink: "M3 9h6V3m12 6h-6V3m0 18v-6h6M3 15h6v6M3 3l6 6m6 6 6 6",
    pencil: "M4 20h4L19 9l-4-4L4 16v4Zm9-13 4 4",
    lily: "M12 2q3 3.5 3 6.5 0 3-2 6h-2q-2-3-2-6Q9 5.5 12 2ZM9 14.5Q8.5 8.5 5.5 8.5A3 3 0 0 0 5 14.4M15 14.5q.5-6 3.5-6a3 3 0 0 1 .5 5.9M7 17h10m-5 0v5m-2-5q0 2.5-2 4m6-4q0 2.5 2 4",
  };
  const icons = {};
  function icon(name) { return (icons[name] ??= drawIcon(name)).cloneNode(true); }
  function drawIcon(name) {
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
  const todayNum = () => {                     // asked for every card, so looked up at most once a second
    const now = Date.now();
    if (now - today.at > 1000 || today.for !== state.data.today) {
      const t = new Date(now);
      Object.assign(today, {at: now, for: state.data.today,
        num: Math.max(dayNum(state.data.today), Date.UTC(t.getFullYear(), t.getMonth(), t.getDate()) / 864e5)});
    }
    return today.num;
  };
  const today = {at: 0, for: null, num: 0};
  const shortDay = new Intl.DateTimeFormat(undefined, {month: "short", day: "numeric", timeZone: "UTC"});
  const fmt = s => shortDay.format(dayNum(s) * 864e5);
  // The owner can hide every job from the private dashboard: the site is then published without any (scripts/build_site.py). Saved
  // copies stay in people's accounts, and are not called closed.
  const HIDDEN = "Job postings are hidden for now. Please check back later.";
  const over = j => !!j.saved && !state.data.paused || !!j.closing_date && dayNum(j.closing_date) < todayNum();
  function closes(j) {
    if (j.saved && !state.data.paused && !(j.closing_date && dayNum(j.closing_date) < todayNum())) return {text: "No longer listed", cls: ""};
    if (!j.closing_date) return {text: j.closing_text || "Open until filled", cls: ""};
    const n = dayNum(j.closing_date) - todayNum();
    if (n < 0) return {text: `Closed ${fmt(j.closing_date)}`, cls: "past"};
    const left = n === 0 ? "today" : n === 1 ? "tomorrow" : `in ${n} days`;
    return {text: `Closes ${fmt(j.closing_date)} · ${left}`, cls: n <= 3 ? "soon" : ""};
  }
  const isNew = j => j.first_seen && todayNum() - dayNum(j.first_seen) <= 2;
  // The owner's three categories of employers (pipeline/categories.py), in the order Job Lens shows them.
  const SECTORS = [{id: "public", name: "Public", icon: "public"}, {id: "private", name: "Private", icon: "job"},
    {id: "nonprofit", name: "Non-profit", icon: "nonprofit"}];
  const nameOf = id => state.names.get(id) || id;
  const employerOf = j => j.employer || nameOf(j.source);

  // The saved copy of a job that has left the board, shaped like a job on the board; null if there is none.
  const copies = {from: null, jobs: new Map()};
  function copyOf(key) {
    if (!state.whole || state.byKey.has(key)) return null;         // until every job is here, it may still come
    if (copies.from !== stages) { copies.from = stages; copies.jobs.clear(); }
    if (copies.jobs.has(key)) return copies.jobs.get(key);
    const e = stages?.[key];
    if (!e) return null;
    const p = e.posting || {};
    const j = {key, saved: true, savedOn: validDay(p.saved), title: e.title || "Untitled job", employer: e.employer || e.source || "Employer",
      source: e.source || "", company: "", regions: {}, location: p.where || "", employment: p.employment || "", salary: p.salary || "",
      department: p.department || "", email: p.email || "", closing_date: validDay(p.closing || e.closing), closing_text: "",
      first_seen: validDay(p.first_seen), url: e.url || "", apply_url: p.apply_url || "", description: p.text || "",
      check: p.check ? [p.check] : null, lang: p.lang === "fr" ? "fr" : undefined};
    place(j);
    copies.jobs.set(key, j);
    return j;
  }
  const onHand = key => state.byKey.has(key) || !!copyOf(key);

  // Every starred job gets a full copy of its posting in the visitor's account, next to its Tracker stage. It is brought up
  // to date while the job is on the board and removed only when the job is unstarred. Each job is written at most once per
  // visit. A Firestore document holds 1 MiB: past TEXT_ROOM a job keeps only its details, and past
  // COPY_ROOM nothing is added, which leaves room for stages and dates.
  // A visitor's own Google Drive has no such limit.
  const TEXT_ROOM = 800000, COPY_ROOM = 950000;
  const copied = new Set();
  let starsSettled = false, copyNote = "";
  const bytes = value => new TextEncoder().encode(JSON.stringify(value)).length;
  // Once the page is at rest, and one time for all that came meanwhile: with many stars it goes through a good deal of text.
  function keepCopies() {
    if (keepCopies.asked) return;
    keepCopies.asked = true;
    whenIdle(() => { keepCopies.asked = false; copyStarred(); });
  }
  function copyStarred() {
    if (!account || !stages || stars === guest || !starsSettled || stageStatus !== "ready") return;
    const roomy = account.inDrive?.();
    let used = null, coming = 0;
    const entries = {};
    for (const key of stars) {
      const j = state.byKey.get(key);
      if (!j || copied.has(key)) continue;
      if (textComing(j)) {                       // fetched a few at a time; this runs again as each one arrives
        if (coming++ < 3) loadText(j, "low");
        continue;
      }
      const old = stages[key]?.posting;
      const posting = {text: j.description || "", where: j._where || j.location || "", salary: j.salary || "",
        employment: j.employment || "", department: j.department || "", email: j.email || "", closing: j.closing_date || "",
        first_seen: j.first_seen || "", apply_url: webLink(j.apply_url) || "", check: (j.check || []).join("; "),
        saved: old?.saved || todayIso(), ...(j.lang ? {lang: j.lang} : {})};
      if (old?.text && (!posting.text || j.filled)) posting.text = old.text;          // never swap the text for less
      copied.add(key);
      const entry = {title: j.title.slice(0, 200), employer: nameOf(j.source).slice(0, 120), source: j.source.slice(0, 80),
        url: webLink(j.url) || webLink(j.apply_url) || "", closing: j.closing_date || "", posting};
      used ??= roomy ? 0 : bytes(stages);
      const before = old && !roomy ? bytes(old) : 0;
      if (!roomy && used - before + bytes(entry) > TEXT_ROOM) {
        copyNote = "Your saved postings are full, so new ones can’t keep their full text. Unstar jobs you no longer need to make room.";
        posting.text = old?.text || "";
      }
      const same = old && Object.keys(posting).every(k => posting[k] === old[k]) &&
        ["title", "employer", "url", "closing"].every(k => entry[k] === stages[key][k]);
      if (same || !roomy && used - before + bytes(entry) > COPY_ROOM) continue;
      if (!roomy) used += bytes(entry) - before;
      entries[key] = entry;
    }
    if (!Object.keys(entries).length) return;
    account.keepCopies(entries).then(ok => {
      if (ok !== false) return;
      copyNote = "Some postings couldn’t be saved. Reload to try again.";
      draw();
    });
  }
  const sureToDelete = title => confirm(`“${title}” is no longer on the board. Removing it deletes your saved copy for good. Remove it?`);

  // The jobs a visitor asked for, in order. The jobs arrive sorted (by closing date and title; newest.json has the order of
  // "New posts"), so nothing is sorted here, and the last answer is kept: opening a job or starring one does not work it out
  // again. The search goes through the jobs in slices: the first one now, which is nearly always enough for the
  // first screen, and the rest in the gaps, after which the count is filled in.
  let search = {};
  function filtered() {
    const f = state.filters, asked = JSON.stringify([f, state.q, state.sort, todayNum(), hits.version, state.data.stamp]);
    if (search.asked !== asked) {
      hits.waiting = false;
      search = {asked, f, fits: test(f), i: 0, local: [], unsure: [], open: [], done: false};
      lookOn(search);
    }
    if (!search.done) goOn();
    return search;
  }
  // Whether what is to be shown now is certain. Jobs whose place is unclear come after all of the others.
  const settled = s => s.done || s.local.length >= state.shown;
  const listOf = s => s.list ??= s.done && s.unsure.length ? s.local.concat(s.unsure) : s.local;
  function lookOn(s) {
    const from = state.sort === "new" ? newest() : state.data.jobs, until = performance.now() + SLICE;
    if (!from) return;                         // the order is on its way
    while (s.i < from.length && performance.now() < until) {
      for (const end = Math.min(s.i + 100, from.length); s.i < end; s.i++) {
        const j = from[s.i];
        if (!j) continue;
        const here = localMatch(j, s.f), open = openMatch(j, s.f);
        if (!(here || open) || !s.fits.wanted(j)) continue;
        if (here) s.local.push(j); else if (s.f.includeUnconfirmed) s.unsure.push(j);
        if (open) s.open.push(j);              // the map lists these, whether or not the list shows them
      }
    }
    s.done = allIn() && s.i >= from.length;
    s.list = null;
  }
  function goOn() {
    if (goOn.waits) return;
    goOn.waits = true;
    soon(() => {
      goOn.waits = false;
      const s = search;
      if (!s.asked || s.done) return;          // nothing is asked of the list yet (Starred, Tracker), or it is all here
      const before = s.i, was = settled(s);
      lookOn(s);
      if (s.done || settled(s) !== was) draw();
      if (!s.done && s.i > before) goOn();     // otherwise the next part of the list is awaited (add)
    });
  }
  // The employers asked for, by id; null for all of them.
  function wantedEmployers(f) {
    const {sectors, include, exclude} = f, some = sectors.length || include.length;
    if (!some && !exclude.length) return null;
    return new Set(state.data.sources.filter(s =>
      !exclude.includes(s.id) && (!some || sectors.includes(s.category)) || include.includes(s.id)).map(s => s.id));
  }
  // A quick yes or no for one job after another. `wanted` is the same without looking at the place.
  function test(f) {
    const day = todayIso(), wanted = wantedEmployers(f);
    const low = Number(f.low), high = Number(f.high), pay = !!(f.low || f.high);
    const asked = mentions(state.q), keywords = f.keywords.map(some => some.map(mentions));
    const rest = j => (!j.closing_date || j.closing_date >= day) &&
      (!wanted || wanted.has(j.source)) && (!f.edu || f.edu === j.edu) &&
      (!f.types.length || f.types.some(t => j.types.includes(t))) &&
      (!pay || payOf(j.salary).some(([unit, lo, hi]) => unit === f.period && hi >= low && (!f.high || lo <= high))) &&
      asked(j) && keywords.every(some => some.some(mentioned => mentioned(j)));
    return Object.assign(j => (localMatch(j, f) || (f.includeUnconfirmed && openMatch(j, f))) && rest(j), {wanted: rest});
  }
  // Whether a job has every word of a text, in its posting or in what the list says about it.
  function mentions(text) {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean).map(word => ({word, inText: wordInText(word)}));
    return j => words.every(({word, inText}) => wordsOf(j).includes(word) || inText(j));
  }
  // The jobs by the day they were first seen, then title; null until that order is here (newest.json, fetched when asked for).
  function newest() {
    if (state.newest) return state.newest;
    if (!allIn()) return null;
    if (!state.data.newest || load.failed) return sortNewest();
    if (!newest.coming) {
      const board = state.data;
      newest.coming = getJson(`newest.json?v=${board.newest}`).then(got => {
        if (got.stamp !== board.stamp) throw NEWER;
        const order = atob(got.order), jobs = new Array(order.length / 3);
        for (let i = 0, k = 0; k < order.length; i++, k += 3) {
          jobs[i] = state.at[order.charCodeAt(k) << 16 | order.charCodeAt(k + 1) << 8 | order.charCodeAt(k + 2)];
        }
        if (state.data === board) state.newest = jobs;
      }).catch(() => { if (state.data === board) sortNewest(); }).finally(() => { newest.coming = null; goOn(); });
    }
    return null;
  }
  function sortNewest() {                      // the local server, or the file could not be fetched
    const days = new Map();
    for (const j of state.data.jobs) {
      const day = days.get(j.first_seen);
      if (day) day.push([j.title.toLowerCase(), j]); else days.set(j.first_seen, [[j.title.toLowerCase(), j]]);
    }
    return state.newest = [...days.keys()].sort().reverse().flatMap(day =>
      days.get(day).sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0).map(([, j]) => j));
  }
  // What search looks through besides the posting text. Made while the page is idle (warmUp), or when first needed.
  const wordsOf = j => j._s ??= [j._where, j.title, j.company, j.location, j.employment, j.department, j.salary,
    state.data.search ? "" : j.description].join(" ").toLowerCase();

  // Searching the posting text. The published site has a file for each group of words (search/NNN.json, pipeline/site_data.py)
  // that says which jobs' text has them; the ones for the words being typed are fetched then. A word finds the words that
  // start with it ("nurs": nurse, nursing); one or two letters find just that word ("hr", "rn"). A group is the words that
  // share their first three letters, or more where so many words do ("pro") that the group was split up (search.deep).
  // Until a file is here, search covers the rest of each job, and the count says so. (The local server's jobs carry their
  // text: wordsOf has it.)
  const hits = {files: new Map(), words: new Map(), version: 0, waiting: false};
  function wordInText(word) {
    const found = state.data.search ? (word.match(/[0-9a-zà-öø-ÿœ]+/g) || []).map(jobsWith) : [];
    return found.length && found.every(Boolean) ? j => found.every(jobs => jobs[j._n]) : () => false;
  }
  function jobsWith(word) {
    if (hits.words.has(word)) return hits.words.get(word);
    const board = state.data, {parts, version, deep = []} = board.search;
    let letters = 3;
    while (letters < word.length && deep.includes(word.slice(0, letters))) letters++;
    const n = partOf(word.slice(0, letters), parts), file = hits.files.get(n);
    if (!file) {
      hits.waiting = true;
      if (file === undefined) {
        hits.files.set(n, null);                 // on its way
        insist(() => getJson(`search/${fileName(n)}?v=${version}`), [500, 2000, 5000]).catch(() => {
          later(20000).then(() => {              // without it for now; asked for again when it is next needed
            if (state.data !== board) return;
            hits.files.delete(n);
            hits.words.clear();
            hits.version++;
            if (state.q || state.filters.keywords.length) draw();
          });
          return {stamp: board.stamp, words: [], jobs: []};
        }).then(got => {
          if (state.data !== board) return;
          if (got.stamp !== board.stamp) {       // its numbers are for a newer list than this one
            if (renew()) return;
            got = {words: [], jobs: []};
          }
          hits.files.set(n, got);
          hits.version++;
          if (state.q || state.filters.keywords.length) draw();
          if ($("filters").open) preview();
        });
      }
      return null;
    }
    const jobs = new Uint8Array(state.data.count);
    file.words.forEach((w, i) => {
      if (w !== word && (word.length < 3 || !w.startsWith(word))) return;
      const steps = atob(file.jobs[i]);          // the steps from one job's number to the next, 7 bits to a byte
      for (let k = 0, at = -1, step = 0, shift = 0; k < steps.length; k++) {
        const byte = steps.charCodeAt(k);
        step |= (byte & 127) << shift;
        if (byte & 128) shift += 7; else { jobs[at += step] = 1; step = shift = 0; }
      }
    });
    if (hits.words.size > 40) hits.words.clear();
    hits.words.set(word, jobs);
    return jobs;
  }
  // The numbered file something is in, as pipeline/site_data.py part_of picks it (a CRC-32 checksum).
  function partOf(name, parts) {
    let c = -1;
    for (const byte of new TextEncoder().encode(name)) {
      c ^= byte;
      for (let k = 0; k < 8; k++) c = c >>> 1 ^ (c & 1 ? 0xEDB88320 : 0);
    }
    return ((c ^ -1) >>> 0) % parts;
  }
  const fileName = n => n.toString(16).padStart(3, "0") + ".json";
  // One of the published data files. They are packed once the site is large, to save room (board.json says so).
  const getJson = (url, options, packed = state.data.packed) => fetch(url, options).then(r => {
    if (!r.ok) throw new Error(r.status);
    return packed ? new Response(r.body.pipeThrough(new DecompressionStream("gzip"))).json() : r.json();
  });

  function fillSelect(sel, first, items, value) {
    sel.replaceChildren(el("option", {value: ""}, first), ...items.map(([v, t]) => el("option", {value: v}, t)));
    sel.value = items.some(([v]) => v === value) ? value : "";
  }

  // A job's towns ("AB|Calgary") and how its places read on a card. Jobs in the same places share them.
  const spots = new WeakMap();
  function place(j) {
    let spot = spots.get(j.regions);
    if (!spot) {
      const regions = Object.entries(j.regions);
      spots.set(j.regions, spot = {cities: regions.flatMap(([code, towns]) => towns.map(town => code + "|" + town)),
        where: regions.map(([code, towns]) => towns.length ? towns.join(", ") + ", " + code : state.data.provinces[code]).join(" · ")});
    }
    j._cities = spot.cities;
    j._where = spot.where;
  }

  // The figures in a salary: [["hour" or "year", low, high], ...]. Keeps distinct ones for postings quoting several pay periods.
  const pays = new Map();
  function payOf(salary) {
    if (pays.has(salary)) return pays.get(salary);
    const found = [];
    for (const m of (salary || "").replace(/,/g, "").matchAll(/\$\s*(\d+(?:\.\d+)?)(?:\s*(?:[-–—�]|to)\s*\$?\s*(\d+(?:\.\d+)?))?([^$;]*)/gi)) {
      const low = Number(m[1]), high = Number(m[2] || m[1]);
      const unit = m[3].toLowerCase();
      if (/week|month|daily|day\b/.test(unit)) continue;
      if (/hour|\bhrs?\b/.test(unit)) found.push(["hour", low, high]);
      else if (/year|annu|\byr\b/.test(unit) || low >= 10000) found.push(["year", low, high]);
    }
    pays.set(salary, found);
    return found;
  }

  // Keep only town distances in memory. The search cache uses the request number
  // because JSON.stringify skips Map entries, even after a new location fix.
  let nearby = null, request = 0, centres;
  // Every town the board can name has its centre here: both come from scripts/build_places.py.
  const townCentres = async () => centres ??= await getJson("/ui/towns.gz", {}, true);
  function distances({latitude, longitude}, towns) {
    const rad = Math.PI / 180, map = new Map();
    for (const [town, [lat, lon]] of Object.entries(towns)) {
      const a = Math.sin((lat - latitude) * rad / 2) ** 2 +
        Math.cos(latitude * rad) * Math.cos(lat * rad) * Math.sin((lon - longitude) * rad / 2) ** 2;
      map.set(town, 12742 * Math.asin(Math.sqrt(Math.min(1, a))));
    }
    return map;
  }
  function setNearby(value, message = "") {
    request++;
    nearby = value;
    $("locate").textContent = value ? "Stop using location" : "Use my location";
    $("nearStatus").textContent = message || (value ? "Using your location instead of the town and province." : "");
    $("apply").disabled = $("applyPicked").disabled = false;
  }
  $("filters").addEventListener("close", () => setNearby(null));
  $("locate").onclick = async () => {
    if (nearby || $("apply").disabled) {
      setNearby(null);
      preview();
      return;
    }
    const fallback = "Choose a town or province instead.";
    if (!navigator.geolocation) return setNearby(null, "Location unavailable. " + fallback);
    const id = ++request;
    $("locate").textContent = "Cancel location";
    $("nearStatus").textContent = "Finding your location…";
    $("apply").disabled = $("applyPicked").disabled = true;
    try {
      const position = await new Promise((ok, fail) => navigator.geolocation.getCurrentPosition(ok, fail, {timeout: 12000}));
      if (id !== request) return;
      await townCentres();
      if (id !== request) return;
      $("province").value = "";
      cityOptions("", "");
      setNearby({id, km: Number($("radius").value), map: distances(position.coords, centres)});
      preview();
    } catch (error) {
      if (id === request) setNearby(null, (error.code === 1 ? "Location access denied. " : "Couldn’t find nearby jobs. ") + fallback);
    }
  };

  function localMatch(j, f) {
    if (f.nearby) return j._cities.some(town => f.nearby.map.get(town) <= f.nearby.km);
    // "Toronto" finds the jobs in Scarborough too
    if (f.place) return j._cities.some(town => town === f.place || state.data.within?.[town] === f.place);
    return !f.province || Object.hasOwn(j.regions, f.province);
  }
  // Whether a job with an unconfirmed location may be in the chosen area. "Include unconfirmed locations" and the map's
  // "Unconfirmed location" both ask this, so they always mean the same jobs. j.unsure: see REASONS in map.js.
  function openMatch(j, f) {
    if (!j.unsure) return false;
    const code = f.nearby ? "" : f.province || f.place.slice(0, 2), within = j.unsure.split(":")[1];
    return !code || !within || within.split(",").includes(code);
  }

  // Every town with a job, by name: only Job Lens needs them.
  const cities = () => state.cities ??= [...new Set(state.data.towns || state.data.jobs.flatMap(j => j._cities))].sort((a, b) =>
    byName.compare(a.slice(3), b.slice(3)) || (a < b ? -1 : 1));
  const byName = new Intl.Collator("en-CA");
  // The menu of towns. Thousands of choices would be laid out again each time Job Lens opens or closes, so a long list
  // goes into the menu only when someone turns to it (pointer or keyboard); until then it holds the town that is chosen.
  const FEW_TOWNS = 700;
  let towns = {of: null, fill: null};          // the province whose towns the menu lists; and how to list them, if that waits
  function cityOptions(code, value) {
    const choices = cities().filter(id => !code || id.startsWith(code + "|"));
    // Earlier versions stored just a name. Migrate it only when unambiguous.
    if (value && !value.includes("|")) {
      const matching = choices.filter(id => id.slice(3) === value);
      value = matching.length === 1 ? matching[0] : "";
    }
    if (!choices.includes(value)) value = "";
    const list = (ids, picked) => fillSelect($("place"), "Any town", ids.map(id =>
      [id, id.slice(3) + (code ? "" : ", " + id.slice(0, 2))]), picked);
    if (towns.of === code && !towns.fill) $("place").value = value;
    else if (choices.length <= FEW_TOWNS) { towns = {of: code, fill: null}; list(choices, value); }
    else {
      towns = {of: code, fill: () => { towns.fill = null; list(choices, $("place").value); }};
      list(value ? [value] : [], value);
    }
  }
  for (const turned of ["pointerdown", "focus", "keydown"]) $("place").addEventListener(turned, () => towns.fill?.());

  const fields = ["province", "place", "edu", "low", "high"];
  function draft() {
    const f = Object.fromEntries(fields.map(id => [id, $(id).value]));
    if (nearby) f.nearby = {...nearby, km: Number($("radius").value)};
    f.includeUnconfirmed = $("includeUnconfirmed").checked;
    f.period = document.querySelector("#period :checked").value;
    f.types = Array.from($("types").querySelectorAll(":checked"), n => n.value);
    const all = picked.sectors.size === SECTORS.length && !picked.exclude.size;          // every employer: nothing to filter by
    for (const k of ["sectors", "include", "exclude"]) f[k] = all ? [] : [...picked[k]];
    f.keywords = keywordLists();
    return f;
  }

  // The Advanced filter: keywords one under another, each joined to the one above it by AND or OR. Those joined by OR stand
  // together in one box and AND starts a new box, so a mix of the two can be read only one way.
  let keywords = [{text: ""}];                 // {text, or: joined to the one above by OR}
  function keywordLists() {
    const lists = [];
    keywords.forEach((k, n) => { if (n && k.or) lists.at(-1).push(k.text.trim()); else lists.push([k.text.trim()]); });
    return lists.map(some => some.filter(Boolean)).filter(some => some.length);
  }
  const keywordInput = n => $("keywords").querySelectorAll("input")[n];
  function showKeywords() {
    let box;
    $("keywords").replaceChildren();
    keywords.forEach((k, n) => {
      const join = n ? el("div", {class: "seg join", role: "group", "aria-label": "How this joins the keyword above"}, [false, true].map(or =>
        el("button", {type: "button", "aria-pressed": String(!!k.or === or), onclick: () => {
          k.or = or;
          showKeywords();
          $("keywords").querySelectorAll(".join")[n - 1].children[Number(or)].focus({preventScroll: true});
          preview();
        }}, or ? "OR" : "AND"))) : null;
      if (join && !k.or) $("keywords").append(join);
      if (!n || !k.or) $("keywords").append(box = el("div", {class: "keywords"}));
      else box.append(join);
      box.append(el("div", {class: "keyword"},
        el("input", {type: "text", "data-keyword": n, value: k.text, placeholder: "Keyword", "aria-label": "Keyword " + (n + 1), maxlength: 60,
          autocomplete: "off", enterkeyhint: "done"}),
        keywords.length > 1 || k.text ? el("button", {type: "button", "aria-label": "Remove keyword " + (n + 1), onclick: () => {
          keywords.splice(n, 1);
          if (!keywords.length) keywords = [{text: ""}];
          showKeywords();
          keywordInput(Math.max(0, n - 1)).focus({preventScroll: true});
          preview();
        }}, icon("close")) : null));
    });
    readKeywords();
  }
  // The keywords as a sentence
  function readKeywords() {
    const lists = keywordLists(), said = lists.flatMap((some, n) => {
      const words = some.flatMap((word, i) => [i ? " or " : null, el("b", null, word)]);
      return [n ? " and " : null, ...(some.length > 1 && lists.length > 1 ? ["(", ...words, ")"] : words)];
    });
    $("keywordsRead").replaceChildren(...(said.length ? ["Jobs that mention ", ...said, "."] : []).filter(Boolean));
  }
  for (const [id, or] of [["addAnd", false], ["addOr", true]]) $(id).onclick = () => {
    let n = keywords.findIndex(k => !k.text.trim());          // one still empty is used first
    if (n < 0) n = keywords.push({text: ""}) - 1;
    if (n) keywords[n].or = or;
    showKeywords();
    keywordInput(n).focus();
  };

  // Employers in Job Lens. A category that is chosen counts for all its employers, also those added later, except the ones
  // unticked; an employer can be ticked on its own as well. Nothing chosen means everyone. One employer can have several feeds
  // (ids) and is shown once. They are listed by name.
  const picked = {sectors: new Set(), include: new Set(), exclude: new Set()};
  let employers = null, sectorTab = "";          // the category looked at on the employers' own screen; "" is all three
  function employerList() {
    if (employers) return employers;
    const byEmployer = new Map();
    for (const s of state.data.sources) {
      const e = byEmployer.get(s.name);
      if (e) { e.ids.push(s.id); e.count += s.count; }
      else byEmployer.set(s.name, {name: s.name, plain: plain(s.name), sector: s.category, ids: [s.id], count: s.count});
    }
    return employers = [...byEmployer.values()].filter(e => e.count || e.ids.some(id => state.filters.include.includes(id))).sort((a, b) => byName.compare(a.name, b.name));
  }
  const plain = text => text.normalize("NFD").replace(/[\u0300-\u036f'’]/g, "").toLowerCase();
  const inSector = id => employerList().filter(e => e.sector === id);
  const isPicked = e => picked.sectors.has(e.sector) ? !e.ids.every(id => picked.exclude.has(id)) : e.ids.some(id => picked.include.has(id));
  const chosen = kind => employerList().filter(e => e.ids.some(id => picked[kind].has(id)));
  // The category's tick: "all", "some" or "none" of its employers
  function sectorState(id) {
    const some = chosen(picked.sectors.has(id) ? "exclude" : "include").some(e => e.sector === id);
    return some ? "some" : picked.sectors.has(id) ? "all" : "none";
  }
  function pickSector(id, on) {
    for (const s of state.data.sources) if (s.category === id) { picked.include.delete(s.id); picked.exclude.delete(s.id); }
    if (on) picked.sectors.add(id); else picked.sectors.delete(id);
  }
  function pickEmployer(e) {
    const whole = picked.sectors.has(e.sector), set = whole ? picked.exclude : picked.include, on = e.ids.some(id => set.has(id));
    for (const id of e.ids) if (on) set.delete(id); else set.add(id);
    if (whole && !inSector(e.sector).some(isPicked)) pickSector(e.sector, false);          // the last one was unticked
  }
  function pickedText() {
    const {sectors} = picked, plus = chosen("include"), except = chosen("exclude");
    if (!sectors.size && !plus.length || sectors.size === SECTORS.length && !except.length) return `All ${number(employerList().length)} employers`;
    const list = some => some.length > 2 ? some.length + " employers" : some.map(e => e.name).join(" and ");
    const whole = sectors.size === SECTORS.length ? "Everyone" :
      SECTORS.filter(s => sectors.has(s.id)).map(s => "All " + s.name.toLowerCase()).join(", ");
    return whole + (except.length ? " except " + list(except) : "") + (plus.length ? (whole ? ", plus " : "") + list(plus) : "");
  }
  const number = n => n.toLocaleString("en-CA");
  const sectorJobs = id => inSector(id).reduce((n, e) => n + e.count, 0);
  function tick(box, how) { box.checked = how === "all"; box.indeterminate = how === "some"; }
  const sectorBox = id => el("input", {type: "checkbox", "data-sector": id});
  function showSectors() {
    if (!$("sectors").children.length) {
      $("sectors").replaceChildren(...SECTORS.map(s => el("label", {class: "sector"}, icon(s.icon), el("b", null, s.name), el("small"), sectorBox(s.id))));
      $("sectorTabs").replaceChildren(...[{id: "", name: "All"}, ...SECTORS].map(s => el("button", {type: "button", "data-tab": s.id}, s.name)));
    }
    SECTORS.forEach((s, n) => {
      const label = $("sectors").children[n], how = sectorState(s.id), whole = picked.sectors.has(s.id);
      tick(label.lastChild, how);
      const some = chosen(whole ? "exclude" : "include").filter(e => e.sector === s.id).length;
      label.children[2].textContent = how !== "some" ? number(sectorJobs(s.id)) + " jobs" : whole ? "All but " + some : some + " chosen";
    });
    $("summary").textContent = pickedText();
    $("pickAll").textContent = picked.sectors.size || picked.include.size ? "Clear" : "Select all";
  }
  // The list on the employers' own screen: thousands long, in blocks of 30. Only the blocks on and near the screen have their
  // rows; every other one is an empty box as tall as they are, so a tab or a search takes as long for 3,000 employers as for 30.
  // The search looks through all three categories, or only the one whose tab is pressed.
  const employerRow = e => e.row ??= el("label", {class: "employer"}, el("span", null, e.name),
    el("small", {"aria-label": e.count === 1 ? "1 job" : number(e.count) + " jobs"}, number(e.count)), el("input", {type: "checkbox", "data-employer": e.ids[0]}));
  const tickRow = e => tick(employerRow(e).lastChild, isPicked(e) ? "all" : "none");
  const BLOCK = 30, ROW = 56;                          // ROW: the height of a row (.employer), until a block has been seen
  let blocks = [];
  function listEmployers(all) {                         // employers, or a line that says there are none
    blocks = [];
    for (let i = 0; i < all.length; i += BLOCK) blocks.push({all: all.slice(i, i + BLOCK), box: el("div"), full: false});
    blocks.forEach(b => { b.box.style.height = b.all.length * ROW + "px"; });
    if (blocks.length) fillBlock(blocks[0]);
    $("companies").replaceChildren(...blocks.map(b => b.box));
    $("companies").scrollTop = 0;
    requestAnimationFrame(fillEmployers);                // the block after it, and more on a very tall screen
  }
  function fillBlock(b) {
    b.full = true;
    b.box.style.height = "";
    b.box.replaceChildren(...b.all.map(e => {
      const own = !(e instanceof Node);
      if (own) tickRow(e);
      return own ? e.row : e;
    }));
  }
  // On every scroll: first everything is measured, then the blocks within a screen of this one get their rows, and those far away
  // lose them again (not the one the keyboard is in).
  function fillEmployers() {
    const list = $("companies"), top = list.scrollTop, tall = list.clientHeight;
    if (!tall) return;
    const at = blocks.map(b => [b.box.offsetTop, b.box.offsetHeight]);
    blocks.forEach((b, n) => {
      const [from, height] = at[n], away = Math.max(from - top - tall, top - from - height);
      if (!b.full && away < tall) fillBlock(b);
      else if (b.full && away > 4 * tall && !b.box.contains(document.activeElement)) {
        b.full = false;
        b.box.style.height = height + "px";
        b.box.replaceChildren();
      }
    });
  }
  $("companies").addEventListener("scroll", fillEmployers, {passive: true});
  function showEmployers() {
    const q = plain($("lookup").value.trim());
    const tab = SECTORS.find(s => s.id === sectorTab), kind = tab ? tab.name.toLowerCase() + " " : "";
    for (const b of $("sectorTabs").children) b.setAttribute("aria-pressed", String(b.dataset.tab === sectorTab));
    $("lookup").placeholder = tab ? `Search ${kind}employers` : "Search all employers";
    $("lookup").setAttribute("aria-label", $("lookup").placeholder);
    // One list from A to Z, nothing else in it (the owner's wish): a whole category is ticked on Job Lens's first screen.
    const some = (tab ? inSector(tab.id) : employerList()).filter(e => e.plain.includes(q));
    listEmployers(some.length ? some : [el("p", {class: "nobody"},
        `No ${kind}employer by that name has open jobs. Try a shorter word${tab ? ", or press All to search every category" : ""}.`)]);
  }
  function tickEmployers() {
    for (const b of blocks) if (b.full) for (const e of b.all) if (!(e instanceof Node)) tickRow(e);
  }
  function pickScreen(open) {
    $("lensMain").hidden = open;
    $("lensPick").hidden = !open;
    if (open) {
      $("lookup").value = "";
      sectorTab = picked.sectors.size === 1 ? [...picked.sectors][0] : "";          // one category chosen: look in that one
      showEmployers();
    }
    $(open ? "pickBack" : "choose").focus({preventScroll: true});
  }
  $("choose").onclick = () => pickScreen(true);
  // Something in this file went wrong (ui/care.js noticed): what is on screen is drawn afresh from what is known.
  document.addEventListener("repair", () => {
    if (!state.data) return;
    cards.clear();
    search = {};
    employers = null;
    $("pane").dataset.key = "";
    draw();
    if ($("filters").open) preview();
  });
  addEventListener("online", () => {             // a posting that could not be fetched, still on screen
    const job = state.byKey.get($("pane").dataset.key);
    if (job && texts.failed.delete(job.key)) loadText(job);
  });
  $("pickBack").onclick = $("pickDone").onclick = () => pickScreen(false);
  $("sectorTabs").onclick = e => {
    if (e.target.dataset.tab === undefined) return;
    sectorTab = e.target.dataset.tab;
    showEmployers();
  };
  $("pickAll").onclick = () => {
    const on = !picked.sectors.size && !picked.include.size;
    for (const s of SECTORS) pickSector(s.id, on);
    tickEmployers();
    preview();
  };
  $("lookup").onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); e.target.blur(); } };          // it would send the form

  // The usual job types; the others wait behind "More types", unless one of them is chosen.
  const USUAL_TYPES = ["Full-time", "Part-time", "Permanent", "Temporary", "Casual"];
  function showTypes(all) {
    for (const label of $("types").children) label.hidden = !all && !USUAL_TYPES.includes(label.lastChild.data) && !label.firstChild.checked;
    $("moreTypes").setAttribute("aria-expanded", String(all));
    $("moreTypes").textContent = all ? "Fewer types" : "More types";
  }
  $("moreTypes").onclick = () => showTypes($("moreTypes").getAttribute("aria-expanded") !== "true");

  function preview() {
    const f = draft();
    showSectors();
    const say = text => { $("apply").textContent = $("applyPicked").textContent = text; };
    const invalid = f.high && Number(f.high) < Number(f.low);
    $("high").setCustomValidity(invalid ? "Maximum must be at least the minimum." : "");
    const listWaits = hits.waiting;
    hits.waiting = false;
    const fits = test(f), waits = hits.waiting, jobs = state.data.jobs, turn = preview.turn = (preview.turn || 0) + 1;
    hits.waiting = listWaits;
    let i = 0, n = 0;
    clearTimeout(preview.slow);
    if (waits) return say("Show jobs");        // the postings' words are on their way, and then this is asked again
    preview.slow = setTimeout(() => say("Show jobs"), 150);     // the old number must not stand for the new
    (function count() {
      const until = performance.now() + SLICE;
      while (i < jobs.length && performance.now() < until) for (const end = Math.min(i + 100, jobs.length); i < end; i++) if (fits(jobs[i])) n++;
      if (i < jobs.length) return soon(() => { if (turn === preview.turn) count(); });
      clearTimeout(preview.slow);
      say(!state.whole ? "Show jobs" : "Show " + number(n) + (n === 1 ? " job" : " jobs"));
    })();
  }

  function populate(f) {
    setNearby(f.nearby || null);
    $("includeUnconfirmed").checked = !!f.includeUnconfirmed;
    $("radius").value = f.nearby?.km || 25;
    cityOptions(f.province, f.place);
    for (const id of fields) $(id).value = f[id];
    for (const radio of $("period").querySelectorAll("input")) radio.checked = radio.value === f.period;
    for (const k of ["sectors", "include", "exclude"]) picked[k] = new Set(f[k]);
    keywords = f.keywords.flatMap(some => some.map((text, n) => ({text, or: n > 0})));
    if (!keywords.length) keywords = [{text: ""}];
    showKeywords();
    $("types").replaceChildren(...state.data.types.map(t =>
      el("label", null, el("input", {type: "checkbox", checked: f.types.includes(t), value: t}), t)));
    const order = t => (USUAL_TYPES.indexOf(t) + 1 || 99);
    $("types").append(...[...$("types").children].sort((a, b) => order(a.lastChild.data) - order(b.lastChild.data)));
    showTypes(false);
    preview();
  }

  $("lens").onclick = () => {
    populate(state.filters);
    $("lensMain").hidden = false;
    $("lensPick").hidden = true;
    $("filters").showModal();
    document.querySelector("#lensMain .lens-body").scrollTop = 0;
  };
  $("cancel").onclick = () => $("filters").close();
  $("filters").oncancel = e => { if (e.target === $("filters") && !$("lensPick").hidden) { e.preventDefault(); pickScreen(false); } };   // Escape, or a phone's Back
  $("clear").onclick = () => populate(defaults);
  $("criteria").oninput = e => {
    if (e.target === $("province") || e.target === $("place")) setNearby(null);
    if (e.target === $("province")) cityOptions(e.target.value, $("place").value);
    if (e.target === $("lookup")) return showEmployers();
    const {sector, employer, keyword} = e.target.dataset;
    if (keyword) {
      keywords[keyword].text = e.target.value;
      readKeywords();
      clearTimeout(preview.typing);
      preview.typing = setTimeout(preview, 200);
      return;
    }
    if (sector) pickSector(sector, !picked.sectors.has(sector));
    if (employer) pickEmployer(employerList().find(one => one.ids[0] === employer));
    if (employer) tickEmployers();
    preview();
  };
  $("keywords").onkeydown = e => { if (e.key === "Enter" && e.target.dataset.keyword) { e.preventDefault(); e.target.blur(); } };
  $("criteria").onsubmit = e => {
    e.preventDefault();
    if ($("apply").disabled) return;
    const chosen = draft();
    $("filters").close();
    applyFilters(chosen);
  };

  const starred = () => location.hash === "#/starred" || location.hash.startsWith("#/starred/job/");
  const tracking = () => location.hash === "#/tracker";
  const base = () => starred() ? "#/starred" : "#";
  let month, selected = "";
  const iso = date => date.toISOString().slice(0, 10);

  // A tapped star changes at the tap itself, before it is saved; the beaver only comes after it (critters.js). Nothing a visitor
  // taps may wait for a helper (the owner's choice, 2026-12-30).
  function star(j) {
    return el("button", {class: "star", "aria-pressed": String(stars.has(j.key)),
      "data-key": j.key, "aria-label": "Star " + j.title, onclick: e => {
        if (stars !== guest) {
          // the synced list confirms the change a moment later; if it could not be saved, it is put back
          const key = j.key, on = stars.has(key), mine = stars;
          if (on && j.saved && !sureToDelete(j.title)) return;
          if (on) stars.delete(key); else stars.add(key);
          account.toggle(key, on).then(ok => {
            // the copy and the stage go only once the job is really unstarred
            if (ok !== false && on && !stars.has(key)) {
              copied.delete(key);
              if (stages?.[key]) account.setStage(key, null);
            }
            if (ok !== false || stars !== mine || stars.has(key) === on) return;
            if (on) stars.add(key); else stars.delete(key);
            showStars();
            if (starred()) draw();
          });
          showStars();
          pop(e.currentTarget, !on);
          if (starred()) draw();                 // a job unstarred on the Starred page leaves it now
        }
        else if (account) account.signInAndStar(j.key);
        else alert("Starring jobs needs a Google sign-in, which isn't available right now. Please try again later.");
      }}, icon("star"));
  }
  // Every star button on the page (in the list and on the open posting) and the Starred count show the star list.
  function showStars() {
    const count = $("saved"), before = count.textContent;
    count.textContent = [...stars].filter(onHand).length;
    for (const b of document.querySelectorAll(".star[data-key]")) b.setAttribute("aria-pressed", String(stars.has(b.dataset.key)));
    if (before !== count.textContent && state.data && !calm.matches) {
      count.animate([{transform: "scale(1)"}, {transform: "scale(1.35)", offset: .35}, {transform: "scale(1)"}],
        {duration: 420, easing: "cubic-bezier(.3, 1.5, .5, 1)"});
    }
  }
  // A tapped star springs: a turned-on star pops with a ring and a spray of sparks, a turned-off one shrinks back.
  function pop(button, on) {
    if (calm.matches) return;
    button.querySelector("svg")?.animate(on
      ? [{transform: "scale(1)"}, {transform: "scale(.72)", offset: .18}, {transform: "scale(1.38) rotate(-14deg)", offset: .5},
        {transform: "scale(.94) rotate(4deg)", offset: .75}, {transform: "none"}]
      : [{transform: "scale(1)"}, {transform: "scale(.7)", offset: .4}, {transform: "none"}],
      {duration: on ? 560 : 280, easing: "cubic-bezier(.2, .8, .2, 1)"});
    if (!on) return;
    button.querySelector(".star-burst")?.remove();
    const burst = el("span", {class: "star-burst", "aria-hidden": "true"});
    button.append(burst);
    setTimeout(() => burst.remove(), 700);
  }

  function updateLibrary() {
    showStars();
    $("dataTools").hidden = stars === guest;
    const view = tracking() ? "trackerLink" : starred() ? "library" : "explore";
    for (const id of ["library", "explore", "trackerLink"]) {
      if (id === view) $(id).setAttribute("aria-current", "page");
      else $(id).removeAttribute("aria-current");
    }
    document.body.classList.toggle("savedView", starred());
    document.body.classList.toggle("trackerView", tracking());
    $("tracker").hidden = !tracking();
  }

  function calendar(jobs, total) {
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
      el("small", null, "Select a red day to see which jobs close. " +
        (stars === guest ? "Sign in with Google to star jobs." : "Closed jobs stay in your list until you unstar them.")),
      ...(copyNote ? [el("small", {class: "copy-note", role: "status"}, copyNote)] : []),
      el("div", {class: "spread"}, arrow(-1), el("strong", {"aria-live": "polite"}, label), arrow(1)), grid,
      el("div", {class: "spread"}, el("button", {onclick: () => { selected = ""; draw(); }}, "All dates (" + total + ")"),
        counts.has("unknown") ? choose("unknown", "No deadline (" + counts.get("unknown") + ")") : null));
  }

  function monogram(j, name = employerOf(j)) {
    const words = name.split(/\s+/).filter(w => !/^(of|the|and|de|du|&)$/i.test(w));
    const initials = words.length === 1 ? words[0].slice(0, 2) : words.slice(0, 3).map(w => w[0]).join("");
    const hue = [...j.source].reduce((sum, ch) => sum + ch.charCodeAt(0), 0) % 6;
    return el("span", {class: "mark tone" + hue, "aria-hidden": "true"}, initials.toUpperCase());
  }

  // A posting written in French (pipeline/french.py): marked on the right of its card and on the left of the open posting.
  const frenchMark = j => j.lang === "fr" ? el("span", {class: "lang", title: "This posting is in French"}, icon("lily"), "French") : null;

  function row(j, active) {
    const c = closes(j);
    const uncertain = !starred() && !localMatch(j, state.filters);
    const near = !starred() && !uncertain && state.filters.nearby;
    const distance = near && Math.min(...j._cities.map(town => near.map.get(town) ?? Infinity));
    const where = j._cities.length > 3 ? j._cities.length + " municipalities" : j._where || j.location;
    const href = base() + "/job/" + encodeURIComponent(j.key);
    const a = el("a", {href, class: active ? "row sel" : "row",
      "aria-current": active ? "true" : null},
      el("span", {class: "org"}, monogram(j), employerOf(j),
        j.saved ? el("span", {class: "saved-copy"}, "Saved copy") : isNew(j) ? el("span", {class: "new"}, "New") : null, frenchMark(j)),
      el("span", {class: "t", lang: j.lang}, j.title),
      el("span", {class: "meta"},
        where ? el("span", null, icon("pin"), where, near && Number.isFinite(distance) ? " · ≈" + Math.round(distance) + " km" : null) : null,
        j.employment && j.employment.length < 45 ? el("span", null, icon("job"), j.employment) : null),
      uncertain ? el("span", {class: "uncertain"}, "Unconfirmed location · may be in your area") : null,
      j.salary && j.salary.length < 65 ? el("span", {class: "pay"}, icon("pay"), j.salary) : null,
      el("span", {class: "cl " + c.cls}, icon("clock"), c.text),
      j.saved || hasText(j) ? null : el("span", {class: "notext"}, "Posting text on employer site"));
    return el("li", null, a, star(j));
  }
  // The cards on screen are kept and used again, so opening a job, starring one or showing more only touches what changes.
  let cards = new Map();                       // job key -> {j, like, li}
  function showRows(jobs, open) {
    const now = new Map(), page = base() + todayNum() + state.filters.province + state.filters.place + (state.filters.nearby?.id || "");
    const list = jobs.map(j => {
      let card = cards.get(j.key);
      if (card?.j !== j || card.like !== page) card = {j, like: page, li: row(j, open === j)};
      const a = card.li.firstChild, active = open === j;
      a.classList.toggle("sel", active);
      if (active) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current");
      now.set(j.key, card);
      return card.li;
    });
    cards = now;
    const rows = $("rows"), shown = rows.children;
    let same = 0;
    while (same < shown.length && shown[same] === list[same]) same++;
    if (same === shown.length) rows.append(...list.slice(same)); else rows.replaceChildren(...list);
  }

  // The browser skips the cards that are off the screen (glass.css). It needs to know about how high one is: as the first ones here.
  function cardHeight() {
    const heights = Array.from($("rows").children).slice(0, 4).map(li => li.offsetHeight).filter(Boolean);
    if (heights.length) $("rows").style.setProperty("--card", Math.round(heights.reduce((a, b) => a + b) / heights.length) + "px");
  }

  function applyFilters(f) {
    state.filters = f.sectors.length === SECTORS.length && !f.exclude.length ? {...f, sectors: [], include: []} : f;
    state.shown = PAGE;
    save();
    draw();
  }

  $("region").onchange = () => applyFilters({...state.filters, province: $("region").value, place: "", nearby: undefined});

  // Load the geography only on demand. Use the complete search, including jobs beyond the first page.
  const mapDialog = $("jobMap");
  let geography, mapDetail, mapRun = 0;
  // Search objects are replaced for each new query, job list or filter combination.
  const mappedSearches = new WeakMap();
  const loadShapes = () => geography ??= insist(() => getJson("/ui/canada.json", {}, false), [800, 2500]).catch(e => { geography = null; throw e; });
  function loadDetail() {
    return mapDetail ??= getJson("/ui/map-detail.json", {}, false).catch(() => {
      mapDetail = null;  // keep the base map usable and retry on the next visit
      return null;
    });
  }
  $("closeMap").onclick = () => mapDialog.close();
  window.addEventListener("hashchange", () => mapDialog.close());
  $("map").onclick = async () => {
    const run = ++mapRun;
    $("mapBody").hidden = true;
    $("mapStatus").hidden = false;
    $("mapStatus").textContent = "Loading map…";
    mapDialog.showModal();
    const active = () => mapDialog.open && run === mapRun;
    const failed = () => {
      painter?.stop();
      if (!active()) return;
      $("mapBody").hidden = true;
      $("mapStatus").hidden = false;
      $("mapStatus").textContent = "Couldn’t load the map. Check your connection and reopen it.";
    };
    let painter, begun = false;
    try {
      const currentSearch = search;
      const [module, towns, {default: Supercluster}] = await insist(again => Promise.all([
        import("./map.js" + again), townCentres(), import("./clusters.js" + again)
      ]), [800, 2500]);
      if (!active()) return;
      painter = module.painter(loadShapes, loadDetail);        // it gets the land ready meanwhile
      let layers = mappedSearches.get(currentSearch);
      if (!layers) {
        const {local, open} = currentSearch, f = {...currentSearch.f, within: state.data.within};
        layers = {places: await module.locations(local, f, towns, employerOf, soon, active),
          open: module.unconfirmed(open, f, towns, state.data.provinces, employerOf)};
      }
      const others = await module.prepare(layers.places, Supercluster, soon, active);
      if (!active()) return;
      mappedSearches.set(currentSearch, layers);
      if (!layers.places.towns.length && !layers.open.total) {
        $("mapStatus").textContent = "No matching jobs. Clear your search or adjust Job Lens.";
        return;
      }
      $("mapStatus").hidden = true;
      $("mapBody").hidden = false;
      module.showMap({$, el, icon, plain, number, employerOf, ...layers, Supercluster, painter, failed});
      begun = true;
      if (others) whenIdle(others);
    } catch { failed(); }
    finally { if (!begun) painter?.stop(); }
  };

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
    if (f.nearby) add("Within " + f.nearby.km + " km of me", {nearby: undefined});
    if (f.includeUnconfirmed && (f.province || f.place || f.nearby)) add("Unconfirmed locations", {includeUnconfirmed: false});
    add(f.edu, {edu: ""});
    if (f.low || f.high) add((f.low ? "$" + f.low : "$0") + (f.high ? "–$" + f.high : "+") +
      (f.period === "hour" ? "/hr" : "/yr"), {low: "", high: ""});
    const sectorOf = new Map(f.sectors.length ? state.data.sources.map(s => [s.id, s.category]) : []);
    if (f.sectors.length < SECTORS.length) for (const s of SECTORS) {          // all three: everyone, except the ones named below
      if (f.sectors.includes(s.id)) add(s.name + " employers", {sectors: f.sectors.filter(id => id !== s.id), exclude: f.exclude.filter(id => sectorOf.get(id) !== s.id)});
    }
    for (const k of ["include", "exclude"]) {      // an employer with several feeds is one chip
      for (const name of new Set(f[k].map(nameOf))) add((k === "exclude" ? "Except " : "") + name, {[k]: f[k].filter(id => nameOf(id) !== name)});
    }
    for (const type of f.types) add(type, {types: f.types.filter(t => t !== type)});
    for (const some of f.keywords) add(some.join(" or "), {keywords: f.keywords.filter(other => other !== some)});
    $("chips").hidden = !chips.length || starred();
    $("chips").replaceChildren(...chips, el("button", {class: "reset", onclick: () => {
      applyFilters({...defaults});
      $("lens").focus({preventScroll: true});
    }}, "Clear filters"));
  }

  // A file that does not come is asked for again, a little later each time (`waits`, in ms), and at once when the connection is back.
  const later = ms => new Promise(go => {
    const on = () => { clearTimeout(timer); removeEventListener("online", on); go(); }, timer = setTimeout(on, ms);
    addEventListener("online", on);
  });
  // `get` is told what to put after the address of a script: many browsers remember that one did not come and never ask for it
  // again under the same address.
  async function insist(get, waits = [500, 2000]) {
    for (let n = 0; n < waits.length; n++) {
      try { return await get(n ? "?again=" + n : ""); } catch { await later(waits[n]); }
    }
    return get("?again=" + waits.length);
  }

  const desktop = matchMedia("(min-width: 860px)");
  desktop.addEventListener("change", () => { draw(); whenIdle(cardHeight); });

  // Not everything a page shows may be here yet: while the jobs come in, or while a search goes through them. The page then
  // stays as it is, and is drawn as soon as that has changed. `late`: such a page waits (and what draw was called with).
  let late = null;
  function draw(navigating = false) {
    if (!state.data) return;
    if (late !== null) navigating = navigating || late;
    late = null;
    updateLibrary();
    const key = current();
    if (!state.whole && (tracking() || starred() || key && !state.byKey.has(key))) {
      late = navigating;
      return comingIn();
    }
    if (tracking()) {
      announce();
      document.title = "Tracker · Job Finder";
      return drawTracker();
    }
    document.querySelector(".controls").hidden = starred();
    $("calendar").hidden = !starred();
    const f = state.filters;
    const n = [f.sectors.length || f.include.length || f.exclude.length, f.province || f.place || f.nearby, f.edu, f.low || f.high, f.types.length, f.keywords.length].filter(Boolean).length;
    $("region").value = f.province;
    showFilters(f);
    $("lensLabel").textContent = n ? "Job Lens (" + n + ")" : "Job Lens";
    document.querySelector(".sort").hidden = starred();
    let list, closed = 0, counted = true;
    if (starred()) {
      const mine = [...stars].map(key => state.byKey.get(key) || copyOf(key)).filter(Boolean);
      const open = mine.filter(j => !over(j)).sort((a, b) => (a.closing_date || "9999").localeCompare(b.closing_date || "9999") || a._n - b._n);
      const past = mine.filter(over).sort((a, b) => (b.closing_date || "").localeCompare(a.closing_date || ""));   // latest first
      calendar(open, mine.length);
      list = selected ? open.filter(j => (j.closing_date || "unknown") === selected) : [...open, ...past];
      closed = selected ? 0 : past.length;
    } else {
      const found = filtered();
      $("map").disabled = !found.done || hits.waiting || !state.whole || state.q !== $("q").value.trim();
      if (!settled(found)) { late = navigating; return; }
      list = listOf(found);
      counted = found.done;                    // otherwise the count follows when the search is through
    }
    announce();
    if (state.data.paused && !starred()) $("count").textContent = "";
    else if (counted) {
      const unsure = !starred() && (f.province || f.place || f.nearby) ? search.unsure.length : 0;
      $("count").textContent = (list.length === 1 ? "1 job" : `${list.length} jobs`) + (closed ? ` · ${closed} closed` : "") + (!starred() && state.q ? ` matching “${state.q}”` : "")
        + (!starred() && (state.q || f.keywords.length) && hits.waiting ? " · checking posting text…" : "")
        + (unsure ? ` · ${list.length - unsure} local, ${unsure} unconfirmed` : "");
    } else if (!$("count").textContent) $("count").textContent = "Counting jobs…";
    const linked = key && (state.byKey.get(key) || copyOf(key));
    // Opening a deep link must work even when saved filters exclude that job.
    // A starred link waits for the stars to load, and a saved copy opens wherever it is linked from.
    if (linked && !linked.saved && !navigating && !(starred() ? list.includes(linked) || stars !== guest && !starsSettled : search.fits(linked))) {
      history.replaceState(null, "", starred() ? "#/starred" : "#/");
    }
    const visible = list.slice(0, starred() ? list.length : state.shown);
    const previewJob = desktop.matches && (visible.find(j => hasText(j) && !j.filled) || list[0]);
    const job = current() ? linked : previewJob;
    showRows(visible, job);
    const empty = starred() ? (stageStatus === "reconnect" ? "Reconnect Google Drive to see your starred jobs." : stars === guest ? "Sign in with Google, then tap the star beside a job to save it here." :
      "Tap the star beside a job to save it here.") : state.data.paused ? HIDDEN : "No jobs match. Clear your search or adjust Job Lens.";
    if (!list.length) $("rows").append(el("li", {class: "none muted"}, empty));
    $("more").hidden = starred() || list.length <= state.shown;
    $("more").textContent = counted ? `Show more (${list.length - state.shown} left)` : "Show more";
    document.body.classList.toggle("reading", !!current() && !!linked);
    if (!job || $("pane").dataset.key !== job.key || navigating) {
      $("pane").dataset.key = job ? job.key : "";
      if (job) { texts.failed.delete(job.key); loadText(job); }     // one that could not be fetched before is tried again
      $("pane").replaceChildren(job ? detail(job) :
        el("div", {class: "empty muted"}, icon(starred() ? "star" : "search"),
          current() && !state.data.paused ? "That job has closed or is no longer listed." : empty));
      $("pane").scrollTop = 0;
    }
    document.title = current() && linked ? `${linked.title} · Job Finder` : starred() ? "Starred · Job Finder" : "Job Finder";
    if (navigating && linked) {
      if (!desktop.matches) window.scrollTo(0, 0);
      $("pane").focus({preventScroll: true});
    }
  }

  // The numbers under the headline, with the first page that is drawn: the loading scene (critters.js) lifts when it sees them.
  function announce() {
    const said = state.data.paused ? HIDDEN : load.failed ? "Some jobs couldn’t be loaded. Trying again…"
      : `${state.data.open} open jobs from ${state.data.sources.length} employers`;
    if ($("made").textContent !== said) $("made").textContent = said;
  }
  // A page that needs all of the jobs, asked for before they are here (a slow connection).
  function comingIn() {
    if (load.failed) announce();
    const text = load.failed ? $("made").textContent : "Loading jobs…";
    $("count").textContent = tracking() ? "" : text;
    $("rows").replaceChildren();
    cards.clear();
    $("more").hidden = true;
    $("trackerStatus").textContent = tracking() ? text : "";
  }

  // Application tracker. Starred jobs still on the board use their live details; jobs that have left the board
  // (closed, taken down) keep the snapshot saved with their stage, so an interview after the closing date isn't lost.
  const todayIso = () => iso(new Date(todayNum() * 864e5));
  const validDay = s => /^\d{4}-\d\d-\d\d$/.test(s || "") ? s : "";
  const ROUNDS = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth"];
  const roundName = i => (ROUNDS[i] || `Round ${i + 1}`) + " interview";
  const STEP = {preparing: 0, applied: 1, interview: 2, accepted: 3, rejected: 3};
  const wholeDay = new Intl.DateTimeFormat(undefined, {weekday: "long", month: "long", day: "numeric", timeZone: "UTC"});
  const longDay = s => wholeDay.format(dayNum(s) * 864e5);

  function trackedJobs() {
    const keys = new Set([...stars, ...Object.keys(stages || {})]);
    return [...keys].map(key => {
      const saved = (stages || {})[key];
      const job = state.byKey.get(key);
      if (!job && !saved) return null;
      const stage = STAGES.some(s => s.id === saved?.stage) ? saved.stage : "preparing";
      return {key, job, saved, stage,
        title: job ? job.title : saved.title || "Untitled job",
        employer: job ? nameOf(job.source) : saved.employer || saved.source || "Employer",
        source: job ? job.source : saved.source || "",
        url: job ? null : webLink(saved.url),
        closing: job ? job.closing_date : saved.closing || "",
        updated: saved?.updated || "",
        applied: validDay(saved?.applied), accepted: validDay(saved?.accepted), rejected: validDay(saved?.rejected),
        interviews: Array.isArray(saved?.interviews) ? saved.interviews.slice(0, 8).map(validDay) : []};
    }).filter(Boolean).sort((a, b) => STEP[a.stage] - STEP[b.stage] || (a.stage === "rejected") - (b.stage === "rejected") ||
      (b.updated || "").localeCompare(a.updated || "") || (a.closing || "9999").localeCompare(b.closing || "9999") ||
      a.title.localeCompare(b.title));
  }

  // Saves the whole entry for one job: its stage, its dates, and a snapshot of the posting. The card moves at once, before it is saved.
  async function record(item, changes) {
    const next = {...item, ...changes};
    const j = item.job;
    const moved = next.stage !== item.stage;
    const entry = {stage: next.stage, title: item.title.slice(0, 200), employer: item.employer.slice(0, 120),
      source: item.source.slice(0, 80), url: (j ? webLink(j.url) || webLink(j.apply_url) : item.url) || "",
      closing: item.closing || "", updated: moved || !item.updated ? todayIso() : item.updated,
      applied: validDay(next.applied), interviews: next.interviews.slice(0, 8).map(validDay),
      accepted: validDay(next.accepted), rejected: validDay(next.rejected)};
    movedKey = moved ? item.key : null;
    if (!await account.setStage(item.key, entry)) {
      movedKey = null;
      $("trackerStatus").textContent = "Couldn’t save that change. Check your connection and try again.";
    }
  }

  async function untrack(item) {
    if (!item.job && !sureToDelete(item.title)) return;
    const ok = (!stars.has(item.key) || await account.toggle(item.key, true) !== false) && await account.setStage(item.key, null);
    if (ok) copied.delete(item.key);
    if (!ok) $("trackerStatus").textContent = "Couldn’t remove that job. Check your connection and try again.";
  }

  // A pill that opens the date picker. The real date input covers it, so taps and keyboard both reach it.
  function datePill(cls, text, value, onPick, f, editable) {
    const input = el("input", {type: "date", value: value || null, "data-f": f, disabled: !editable,
      "aria-label": text + (value ? ", " + longDay(value) + ". Change date" : ". Set date"),
      onchange: e => onPick(validDay(e.target.value)),
      onclick: e => { try { e.target.showPicker(); } catch { /* the browser opens its own picker */ } }});
    return el("span", {class: "pill " + cls + (value ? "" : " unset")}, el("span", null, text),
      el("b", null, value ? fmt(value) : "Set date"), input);
  }

  const cardIds = new Map();
  const editing = new Set();
  let deciding = null;
  function trackerCard(item, editable) {
    const stage = STAGES.find(s => s.id === item.stage);
    if (!cardIds.has(item.key)) cardIds.set(item.key, "tk" + cardIds.size);
    const name = cardIds.get(item.key);
    const f = what => item.key + "|" + what;
    const here = item.job || item.saved?.posting;   // on the board, or a saved copy to read here
    const href = here ? (stars.has(item.key) ? "#/starred" : "#") + "/job/" + encodeURIComponent(item.key) : item.url;
    const title = href ? el("a", {class: "t", href, target: here ? null : "_blank",
      rel: here ? null : "noopener noreferrer"}, item.title) : el("span", {class: "t"}, item.title);
    const c = item.job ? closes(item.job) : {text: state.data.paused ? "Not shown for now" : "Posting closed", cls: "past-post"};
    const progress = el("div", {class: "tk-progress", "aria-hidden": "true"},
      ...[0, 1, 2, 3].map(i => el("i", {class: i <= STEP[item.stage] ? "on" : null})));
    const open = editing.has(item.key);

    // The interview chain: one pill per round, and the next round waiting beside the last one.
    let rounds = null;
    if (item.stage === "interview" || item.interviews.some(Boolean)) {
      const pills = item.interviews.map((d, i) => datePill("meeting", roundName(i), d, value =>
        record(item, {interviews: item.interviews.map((x, k) => k === i ? value : x)}), f("round" + i), editable));
      if (item.stage === "interview" && item.interviews.length < 8 && editable) {
        const n = item.interviews.length;
        const input = el("input", {type: "date", "data-f": f("add"), "aria-label": "Add " + roundName(n).toLowerCase() + ": choose its date",
          onchange: e => validDay(e.target.value) && record(item, {interviews: [...item.interviews, e.target.value]}),
          onclick: e => { try { e.target.showPicker(); } catch { /* own picker */ } }});
        pills.push(el("span", {class: "pill add"}, icon("plus"), el("b", null, roundName(n)), input));
      }
      rounds = el("div", {class: "tk-rounds", role: "group", "aria-label": "Interview rounds"}, ...pills);
    }

    // The one obvious next step for each stage.
    const go = (label, changes, primary, key) => el("button", {"data-f": f(key), disabled: !editable,
      class: primary ? "go primary" : "go",
      onclick: () => { deciding = null; record(item, changes); }},
      label, primary ? icon("arrow") : null);
    const today = todayIso();
    let actions;
    if (item.stage === "preparing") actions = [go("Mark applied", {stage: "applied", applied: item.applied || today}, true, "applied")];
    else if (item.stage === "applied") actions = [go("Rejected", {stage: "rejected", rejected: today}, false, "rejected"),
      go("Got an interview", {stage: "interview", interviews: item.interviews.length ? item.interviews : [""]}, true, "interview")];
    else if (item.stage === "interview") actions = deciding === item.key ?
      [go("Rejected", {stage: "rejected", rejected: item.rejected || today}, false, "rejected"),
        go("Accepted", {stage: "accepted", accepted: item.accepted || today}, true, "accepted")] :
      [el("button", {class: "go primary", "data-f": f("outcome"), disabled: !editable,
        onclick: () => { deciding = item.key; draw(); requestAnimationFrame(() => document.querySelector(`[data-f="${CSS.escape(f("accepted"))}"]`)?.focus()); }},
        "Record outcome", icon("arrow"))];
    else actions = [datePill("outcome", stage.label, item[item.stage], value => record(item, {[item.stage]: value}), f("final"), editable)];

    // Left of the actions: the closing date while you prepare, then the day you applied (tap to change it).
    const lead = item.stage === "preparing" ? el("span", {class: "cl " + c.cls}, c.text) :
      item.stage === "applied" ? datePill("applied", "Applied", item.applied, value => record(item, {applied: value}), f("appliedOn"), editable) :
      el("span", {class: "tk-dates"}, item.applied ? "Applied " + fmt(item.applied) : c.text.replace(/ · .*/, ""));

    const card = el("li", {class: "tk-card stage-" + item.stage + (open ? " open" : ""), id: name},
      progress,
      el("div", {class: "tk-top"},
        el("h3", null, stage.label),
        el("small", null, item.updated ? "Moved " + fmt(item.updated) : "Starred"),
        editable ? el("button", {class: "tk-edit-btn", "aria-expanded": String(open), "data-f": f("edit"),
          title: open ? "Close editor" : "Edit stage and dates", "aria-label": (open ? "Close editor for " : "Edit stage and dates for ") + item.title,
          onclick: () => { open ? editing.delete(item.key) : editing.add(item.key); draw(); }}, icon(open ? "close" : "pencil")) : null),
      title,
      el("div", {class: "org"}, monogram({source: item.source || item.employer}, item.employer), el("span", {class: "who"}, item.employer)),
      rounds,
      open ? editor(item, editable) : null,
      el("div", {class: "tk-foot"}, lead, el("div", {class: "acts"}, ...actions)));
    return card;
  }

  // Everything about one application, editable in place: stage, each date, each interview round.
  function editor(item, editable) {
    const f = what => item.key + "|e-" + what;
    const day = (label, field) => el("label", null, label, el("input", {type: "date", value: item[field] || null, "data-f": f(field),
      disabled: !editable, onchange: e => record(item, {[field]: validDay(e.target.value)})}));
    const stageSelect = el("select", {"data-f": f("stage"), disabled: !editable,
      onchange: e => record(item, {stage: e.target.value})}, ...STAGES.map(s => el("option", {value: s.id}, s.label)));
    stageSelect.value = item.stage;
    return el("div", {class: "tk-editor"},
      el("label", null, "Stage", stageSelect),
      day("Applied", "applied"),
      el("fieldset", null, el("legend", null, "Interviews"),
        ...item.interviews.map((d, i) => el("div", {class: "round-row"},
          el("label", null, roundName(i), el("input", {type: "date", value: d || null, "data-f": f("r" + i), disabled: !editable,
            onchange: e => record(item, {interviews: item.interviews.map((x, k) => k === i ? validDay(e.target.value) : x)})})),
          el("button", {class: "tk-x", "data-f": f("x" + i), disabled: !editable, "aria-label": "Remove " + roundName(i).toLowerCase(),
            onclick: () => record(item, {interviews: item.interviews.filter((x, k) => k !== i)})}, icon("close")))),
        item.interviews.length < 8 ? el("button", {class: "tk-add", "data-f": f("add"), disabled: !editable,
          onclick: () => record(item, {interviews: [...item.interviews, ""]})}, icon("plus"), "Add " + roundName(item.interviews.length).toLowerCase()) : null),
      el("div", {class: "pair"}, day("Accepted", "accepted"), day("Rejected", "rejected")),
      el("button", {class: "tk-drop", "data-f": f("drop"), disabled: !editable, onclick: () => untrack(item)}, "Remove from Tracker and Starred"));
  }

  // The calendar: every date you've added, plus closing dates for jobs you haven't applied to yet.
  const CAL = "jf-tracker-calendar";
  const EVENTS = [["closing", "Closing dates"], ["applied", "Applied"], ["interview", "Interviews"], ["outcome", "Outcomes"]];
  let calShow = {closing: true, applied: true, interview: true, outcome: true}, calMonth = null, calDay = "";
  try { calShow = {...calShow, ...JSON.parse(localStorage.getItem(CAL) || "{}")}; } catch { /* defaults */ }
  function events(items) {
    const out = [];
    for (const item of items) {
      const add = (type, date, label) => { if (date) out.push({type, date, label, item}); };
      if (item.stage === "preparing" && item.job?.closing_date) add("closing", item.job.closing_date, "Closes");
      add("applied", item.applied, "Applied");
      item.interviews.forEach((d, i) => add("interview", d, roundName(i)));
      add("accepted", item.accepted, "Accepted");
      add("rejected", item.rejected, "Rejected");
    }
    return out.filter(e => calShow[e.type === "accepted" || e.type === "rejected" ? "outcome" : e.type])
      .sort((a, b) => a.date.localeCompare(b.date) || a.item.title.localeCompare(b.item.title));
  }

  function showCard(item) {
    if (trackerTab !== "all" && trackerTab !== item.stage) { trackerTab = "all"; draw(); }
    const at = deck.shown.findIndex(i => i.key === item.key);
    if (at >= deck.count) { deck.count = at + CARDS; layCards(); }
    const card = $(cardIds.get(item.key));
    if (!card) return;
    card.scrollIntoView({behavior: calm.matches ? "auto" : "smooth", block: "center"});
    card.classList.remove("flash");
    requestAnimationFrame(() => card.classList.add("flash"));
    card.querySelector("a.t, button")?.focus({preventScroll: true});
  }

  function drawCalendar(items) {
    const today = todayIso();
    const evs = events(items);
    if (!calMonth) calMonth = today.slice(0, 7);
    const says = JSON.stringify([today, calMonth, calDay, calShow, desktop.matches, evs.map(e => [e.type, e.date, e.label, e.item.key, e.item.title, e.item.stage])]);
    if (says === drawCalendar.says && $("trackerCal").firstChild) return;        // it says the same as before
    drawCalendar.says = says;
    const byDay = new Map();
    for (const e of evs) byDay.has(e.date) ? byDay.get(e.date).push(e) : byDay.set(e.date, [e]);
    const first = new Date(calMonth + "-01T00:00:00Z");
    const label = first.toLocaleDateString(undefined, {month: "long", year: "numeric", timeZone: "UTC"});
    const step = n => el("button", {class: "nav", "aria-label": n < 0 ? "Previous month" : "Next month", onclick: () => {
      first.setUTCMonth(first.getUTCMonth() + n);
      calMonth = iso(first).slice(0, 7);
      calDay = "";
      draw();
    }}, icon(n < 0 ? "back" : "arrow"));
    const grid = el("div", {class: "tk-days"}, ..."SMTWTFS".split("").map(d => el("span", {class: "wd", "aria-hidden": "true"}, d)));
    for (let i = 0; i < first.getUTCDay(); i++) grid.append(el("span"));
    for (let d = 1; d <= 31; d++) {
      const date = new Date(first);
      date.setUTCDate(d);
      const key = iso(date);
      if (!key.startsWith(calMonth)) break;
      const list = byDay.get(key) || [];
      const marks = el("span", {class: "marks", "aria-hidden": "true"},
        ...[...new Set(list.map(e => e.type))].slice(0, 4).map(t => el("i", {class: "ev-" + t})));
      const cls = (key === today ? " today" : "") + (key === calDay ? " picked" : "") + (key < today ? " gone" : "");
      grid.append(list.length ?
        el("button", {class: "day" + cls, "aria-pressed": String(key === calDay), "aria-current": key === today ? "date" : null,
          "aria-label": longDay(key) + ": " + list.map(e => e.label + ", " + e.item.title).join("; "),
          onclick: () => { calDay = calDay === key ? "" : key; draw(); }}, el("span", null, String(d)), marks) :
        el("span", {class: "day" + cls, "aria-current": key === today ? "date" : null}, el("span", null, String(d))));
    }
    const upcoming = calDay ? byDay.get(calDay) || [] : evs.filter(e => e.date >= today).slice(0, 6);
    const agenda = el("ol", {class: "tk-agenda"}, ...upcoming.map(e => el("li", null,
      el("button", {onclick: () => showCard(e.item)},
        el("i", {class: "ev-" + e.type, "aria-hidden": "true"}),
        el("span", {class: "when"}, e.date === today ? "Today" : fmt(e.date)),
        el("span", {class: "what"}, el("strong", null, e.label), el("span", null, e.item.title))))));
    if (!upcoming.length) agenda.append(el("li", {class: "none"}, calDay ? "Nothing on this day." :
      "Nothing coming up. Add an interview date on a card and it shows here."));
    const toggles = el("div", {class: "tk-show", role: "group", "aria-label": "Show on calendar"}, ...EVENTS.map(([id, text]) =>
      el("button", {"aria-pressed": String(!!calShow[id]), onclick: () => {
        calShow = {...calShow, [id]: !calShow[id]};
        try { localStorage.setItem(CAL, JSON.stringify(calShow)); } catch { /* this visit only */ }
        draw();
      }}, el("i", {class: "ev-" + (id === "outcome" ? "accepted" : id), "aria-hidden": "true"}), text)));
    const coming = evs.filter(e => e.date >= today).length;
    const box = el("details", {class: "tk-cal-box", open: desktop.matches || calOpen ? true : null,
      ontoggle: e => { calOpen = e.target.open; }},
      el("summary", null, icon("calendar"), "Calendar", el("small", null, coming ? coming + " coming up" : "")),
      el("div", {class: "tk-cal-head"}, step(-1), el("h2", {"aria-live": "polite"}, label), step(1)),
      grid,
      el("h3", null, calDay ? longDay(calDay) : "Coming up",
        calDay ? el("button", {class: "clear", onclick: () => { calDay = ""; draw(); }}, "Show all") : null),
      agenda,
      el("h3", {class: "show-title"}, "Show on calendar"), toggles);
    $("trackerCal").replaceChildren(box);
  }
  let calOpen = false;

  // The cards of the Tracker. Only those down to a little below the screen are made, and one that says the same as before stays as it
  // is: with hundreds of applications a tap would otherwise make them all again.
  const CARDS = 24;
  const deck = {made: new Map(), shown: [], count: CARDS, editable: false, list: el("ol", {class: "tk-grid"}), end: el("div", {"aria-hidden": "true"}),
    near: window.IntersectionObserver && new IntersectionObserver(seen => {
      if (!seen.at(-1).isIntersecting || deck.count >= deck.shown.length) return;
      deck.count += CARDS;
      layCards();
    }, {rootMargin: "1000px"})};
  function cardOf(item) {
    const {job, saved, ...rest} = item;
    const says = JSON.stringify([rest, !!saved?.posting, deck.editable, editing.has(item.key), deciding === item.key, stars.has(item.key),
      !!state.data.paused, todayIso()]);
    const was = deck.made.get(item.key);
    if (was && was.job === job && was.says === says) return was.card;
    const card = trackerCard(item, deck.editable);
    deck.made.set(item.key, {job, says, card});
    return card;
  }
  function layCards() {
    const {shown, list, end, near} = deck;
    const wanted = (near ? shown.slice(0, deck.count) : shown).map(cardOf);
    if (!wanted.length) wanted.push(el("li", {class: "tk-empty"}, (STAGES.find(s => s.id === trackerTab) || STAGES[0]).empty));
    const stay = new Set(wanted);
    for (const card of [...list.children]) if (!stay.has(card)) card.remove();
    wanted.forEach((card, i) => { if (list.children[i] !== card) list.insertBefore(card, list.children[i] || null); });
    if (list.parentNode !== $("trackerBoard")) $("trackerBoard").replaceChildren(list, end);
    near?.unobserve(end);
    if (deck.count < shown.length) near?.observe(end);        // tells at once whether the end is still near
  }

  function drawTracker() {
    const signedIn = stars !== guest && stages !== null;
    const editable = signedIn && stageStatus === "ready";
    const items = signedIn ? trackedJobs() : [];
    const n = id => items.filter(i => i.stage === id).length;
    const parts = [n("applied") && n("applied") + " applied", n("interview") && n("interview") + (n("interview") === 1 ? " interview" : " interviews"),
      n("accepted") && n("accepted") + " accepted"].filter(Boolean);
    $("trackerSummary").textContent = !signedIn ? "Follow every starred job from first look to final answer." :
      !items.length ? "Nothing tracked yet." :
      (items.length === 1 ? "1 job" : items.length + " jobs") + " tracked" + (parts.length ? " · " + parts.join(", ") : "");
    $("trackerStatus").textContent = !account ? (document.documentElement.dataset.project && !accountFailed ?
      "Connecting…" : "Sign-in isn’t available right now, so stages can’t be saved.") :
      !signedIn ? "" : stageStatus === "error" ? "Stages can’t be loaded right now. Your stars are safe; reload to try again." :
      stageStatus === "loading" ? "Loading your stages…" :
      stageStatus === "reconnect" ? "Reconnect Google Drive to see your applications." : "";
    $("trackerCal").hidden = !signedIn;
    if (!signedIn) {
      $("trackerTabs").replaceChildren();
      deck.made.clear();
      $("trackerBoard").replaceChildren(el("div", {class: "tk-welcome"},
        el("div", {class: "tk-preview", "aria-hidden": "true"}, ...STAGES.map(s =>
          el("span", {class: "stage-" + s.id}, el("i"), s.label))),
        el("h2", null, "Sign in to track your applications"),
        el("p", null, "Every job you star gets a stage and its dates, from preparing to a final answer. Your tracker follows you to any device."),
        account ? el("button", {class: "btn primary", onclick: () => account.signIn()}, "Sign in with Google") : null));
      return;
    }
    const focused = document.activeElement?.dataset?.f;
    $("trackerTabs").replaceChildren(...[{id: "all", label: "All"}, ...STAGES].map(s => el("button", {
      class: "stage-" + s.id, "aria-pressed": String(trackerTab === s.id), onclick: () => { trackerTab = s.id; deck.count = CARDS; draw(); }},
      s.id === "all" ? null : el("span", {class: "dot", "aria-hidden": "true"}), s.label,
      el("b", null, String(s.id === "all" ? items.length : n(s.id))))));
    const tracked = new Set(items.map(i => i.key));
    for (const key of deck.made.keys()) if (!tracked.has(key)) deck.made.delete(key);
    deck.shown = trackerTab === "all" ? items : items.filter(i => i.stage === trackerTab);
    deck.editable = editable;
    layCards();
    drawCalendar(items);
    if (focused) document.querySelector(`[data-f="${CSS.escape(focused)}"]`)?.focus({preventScroll: true});
  }

  // A card that changes stage glides to its new place, and those it passes make room (where motion is welcome). They are in
  // their new places from the start and only drawn on the way there, so taps count meanwhile (a view transition swallows them).
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  function redraw() {
    const glide = movedKey && tracking() && !calm.matches && !document.documentElement.classList.contains("save-extras");
    const places = () => new Map(glide ? [...document.querySelectorAll(".tk-card")].map(card => [card.id, card.getBoundingClientRect()]) : []);
    const was = places(), moved = cardIds.get(movedKey), seen = r => r.bottom > 0 && r.top < innerHeight;
    movedKey = null;
    draw();
    for (const [id, to] of places()) {
      const from = was.get(id), x = from?.left - to.left, y = from?.top - to.top;
      if (!from || !x && !y || !seen(from) && !seen(to)) continue;
      const zIndex = id === moved ? 1 : 0;
      $(id).animate([{transform: `translate(${x}px, ${y}px)`, zIndex}, {transform: "none", zIndex}], {duration: 380, easing: "cubic-bezier(.2, .8, .2, 1)"});
    }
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
      const heading = line.length <= 70 && !/[.,;!?]$/.test(line) && !/:./.test(line) && /^[A-ZÀ-ÖØ-Þ0-9]/.test(line) && line.split(" ").length <= 9;
      const lv = !heading && line.match(/^([A-ZÀ-ÖØ-Þ][^:]{1,40}):\s+(.+)$/);
      out.push(heading ? el("h3", null, line.replace(/:$/, "")) : lv ? el("p", null, el("strong", null, lv[1] + ": "), lv[2]) : el("p", null, line));
    }
    return out;
  }

  function fact(symbol, label, value) {
    return value ? el("div", {class: "fact"}, el("dt", null, icon(symbol), label), el("dd", null, value)) : null;
  }

  // French postings in English. A posting always opens in French; its button swaps it for an automatic translation and back.
  // translate.js does the work on this device, in the background; what it has done so far shows at once.
  const english = new Map();             // {key: {on, state: "loading" | "working" | "done" | "failed", percent, why, title, employment, department, text}}
  const here = document.currentScript.src;
  let translator = null, resting;
  const inEnglish = j => { const e = english.get(j.key); return e?.on && e.text != null ? e : null; };
  const TROUBLE = {download: "Couldn’t get the translator. Check your connection and try again.",
    browser: "This browser can’t translate here. You can still open the posting on the employer site."};

  function translate(j) {
    const e = english.get(j.key);
    if (e?.state === "loading" || e?.state === "working" || textComing(j)) return;
    if (e?.state === "done") { e.on = !e.on; return showLanguage(j.key); }
    for (const [key, other] of english) if (other.state !== "done") english.delete(key);      // one at a time
    english.set(j.key, {on: true, state: "loading", percent: 0});
    showLanguage(j.key);
    clearTimeout(resting);
    const stop = why => {
      translator?.terminate();
      translator = null;
      for (const [key, e] of english) if (e.state !== "done") { Object.assign(e, {on: false, state: "failed", why}); showLanguage(key); }
    };
    try {
      if (!translator) {
        translator = new Worker(new URL("translate.js", here));
        translator.onerror = () => stop("browser");
        translator.onmessage = ({data}) => {
          const e = english.get(data.id);
          if (!e) return;
          if (data.error) return stop(data.error);
          if (data.got != null) Object.assign(e, {percent: Math.floor(data.got * 100), first: data.first || e.first});
          else {
            const {title, employment, department, text, part} = data;
            Object.assign(e, {title, employment, department, text, state: part === 1 ? "done" : "working", percent: Math.floor(part * 100)});
          }
          if (e.state === "done") resting = setTimeout(() => { translator?.terminate(); translator = null; }, 120000);   // gives its memory back
          showLanguage(data.id);
        };
      }
      translator.postMessage({id: j.key, title: j.title, employment: j.employment, department: j.department, text: j.description || ""});
    } catch (err) { stop("browser"); }
  }

  function languageBar(j) {
    const button = el("button", {class: "btn translate", onclick: () => translate(j)});
    const bar = el("div", {class: "langbar"}, frenchMark(j), button, el("span", {class: "sr-only", role: "status"}), el("span", {class: "langnote"}));
    dressBar(bar, j);
    return bar;
  }
  function dressBar(bar, j) {
    const e = english.get(j.key), busy = e?.state === "loading" || e?.state === "working";
    const [button, status, note] = [".translate", "[role=status]", ".langnote"].map(s => bar.querySelector(s));
    const text = busy ? (e.state === "loading" ? "Getting the translator" : "Translating") :
      e?.state === "failed" ? TROUBLE[e.why] : e?.on ? "Automatic translation, may contain mistakes." : "";
    button.textContent = busy ? "Translating…" : e?.on ? "Show original" : "Translate to English";
    button.setAttribute("aria-disabled", String(busy || textComing(j)));
    if (status.textContent !== text) status.textContent = text;
    note.setAttribute("aria-hidden", "true");
    note.textContent = busy ? text + (e.first && e.state === "loading" ? " (28 MB, first time only)" : "") + ": " + e.percent + "%" : text;
  }
  // Swaps the words of the posting on screen, leaving the reader's place and the focus alone.
  function showLanguage(key) {
    const j = state.byKey.get(key) || copyOf(key), post = $("pane").querySelector(".post");
    if (!j || !post || $("pane").dataset.key !== key) return;
    const e = inEnglish(j), title = post.querySelector("h2"), text = post.querySelector(".text"), lang = e ? "en" : "fr";
    dressBar(post.querySelector(".langbar"), j);
    if (english.get(key)?.state === "loading") return;           // still in French: nothing to swap yet
    title.textContent = e ? e.title : j.title;
    title.lang = lang;
    post.querySelector(".facts").replaceWith(facts(j));
    if (!text) return;
    text.replaceChildren(...body(e ? e.text : j.description));
    text.lang = lang;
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
  // Where a signed-in visitor's stars and Tracker are kept (ui/account.js): "ours", "drive" or "reconnect".
  // Everyone is asked once per browser; after that the choice is in Settings.
  const ASKED = "jf-storage-asked";
  let kept = null, moving = false;
  function showPlace(where, note) {
    kept = where;
    $("driveBar").hidden = where !== "reconnect";
    $("driveNote").textContent = note || "";
    const inDrive = where === "drive" || where === "reconnect";
    if (where) {
      $("dataPlace").textContent = inDrive ? "Your stars and Tracker are kept in your own Google Drive. We don’t keep a copy." :
        "We keep your stars and Tracker for you. We never sell them or share them with employers.";
    }
    $("placeDrive").classList.toggle("chosen", inDrive);
    $("placeOurs").classList.toggle("chosen", where === "ours");
    let asked = true;
    try { asked = !!localStorage.getItem(ASKED); } catch { /* no way to remember the answer: don't keep asking */ }
    if (where === "ours" && !asked) setTimeout(() => {
      if (kept === "ours" && !document.querySelector("dialog[open]")) openStorage();
    }, 1500);
  }
  function openStorage() {
    $("storageStatus").textContent = "";
    $("useOurs").textContent = kept === "ours" ? "Keep it with Job Finder" : "Move it to Job Finder";
    $("storage").showModal();
    try { localStorage.setItem(ASKED, "1"); } catch { /* asked again next time */ }
  }
  async function moveTo(action) {
    const buttons = [$("useDrive"), $("useOurs"), $("storageClose")];
    moving = true;
    for (const b of buttons) b.disabled = true;
    $("storageStatus").textContent = "Moving your data. Keep this page open…";
    let text = "Something went wrong. Reload the page to see where your data is.";
    try { ({text} = await action()); } catch { /* said above */ }
    for (const b of buttons) b.disabled = false;
    moving = false;
    $("useOurs").textContent = kept === "ours" ? "Keep it with Job Finder" : "Move it to Job Finder";
    $("storageStatus").textContent = text;
  }
  $("storage").oncancel = e => { if (moving) e.preventDefault(); };
  $("storageOpen").onclick = () => { $("preferences").close(); openStorage(); };
  $("storageClose").onclick = () => $("storage").close();
  $("useDrive").onclick = () => moveTo(() => account.useDrive());
  $("useOurs").onclick = () => kept === "ours" ? $("storage").close() : moveTo(() => account.useOurs());
  $("driveAgain").onclick = async () => {
    $("driveAgain").disabled = true;
    await account.reconnect();
    $("driveAgain").disabled = false;
  };
  const askErase = open => { $("eraseConfirm").hidden = !open; $("erase").setAttribute("aria-expanded", String(open)); };
  $("preferences").addEventListener("close", () => askErase(false));
  $("erase").onclick = () => { $("eraseStatus").textContent = ""; askErase($("eraseConfirm").hidden); };
  $("eraseNo").onclick = () => { askErase(false); $("erase").focus(); };
  $("eraseYes").onclick = async () => {
    $("eraseYes").disabled = $("eraseNo").disabled = $("erase").disabled = true;
    $("eraseStatus").textContent = "Deleting…";
    $("eraseStatus").textContent = await account.erase();
    $("eraseYes").disabled = $("eraseNo").disabled = $("erase").disabled = false;
    askErase(false);
  };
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
      const {reasons} = await insist(again => import("./reasons.js" + again));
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

  function facts(j) {
    const words = inEnglish(j) || j;
    return el("dl", {class: "facts"},
      fact("pay", "Salary", j.salary), fact("job", "Job type", words.employment),
      fact("building", "Department", words.department),
      j.location && j.location !== (j._where || j.location) ? fact("pin", "Posting location", j.location) : null,
      fact("mail", "Apply by email", j.email));
  }

  function posting(j) {
    const translated = inEnglish(j), lang = translated ? "en" : j.lang;
    if (j.description) return el("div", {class: "text", lang}, body(translated ? translated.text : j.description));
    if (textComing(j)) return el("div", {class: "text-loading", role: "status"}, el("span", {class: "sr-only"}, "Loading the posting text…"),
      el("i"), el("i"), el("i"), el("i"));
    if (j.saved) return el("div", {class: "notice"}, el("p", null, "The full text of this posting wasn’t saved before it closed."));
    return el("div", {class: "notice"}, el("p", null, "This employer’s posting text can’t be shown here yet."),
      el("p", null, "Open it on the employer site to read the full posting."));
  }

  function detail(j) {
    const c = closes(j);
    const url = webLink(j.url), applyUrl = webLink(j.apply_url);
    const action = (label, href, primary) => el("a", {class: primary ? "btn primary" : "btn",
      href, target: "_blank", rel: "noopener noreferrer"}, label, icon("external"));
    const locationText = j._where || j.location, translated = inEnglish(j), lang = translated ? "en" : j.lang;
    return el("article", {class: "post"},
      el("a", {class: "back", href: starred() ? "#/starred" : "#/"}, icon("back"), starred() ? "Starred jobs" : "All jobs"),
      el("div", {class: "postbar"},
        el("div", {class: "org"}, monogram(j),
          el("div", null, el("strong", null, employerOf(j)),
            j.first_seen ? el("small", null, "First seen " + fmt(j.first_seen)) : null)),
        j.saved ? null : copyLink(j), !j.saved || stars.has(j.key) ? star(j) : null),
      j.lang === "fr" ? languageBar(j) : null,
      el("h2", {lang}, translated ? translated.title : j.title),
      el("div", {class: "meta"},
        locationText ? el("span", null, icon("pin"), locationText) : null,
        el("span", {class: "cl " + c.cls}, icon("calendar"), c.text)),
      facts(j),
      j.saved ? el("div", {class: "notice kept"}, el("p", null, (state.data.paused ? HIDDEN + " " : "This posting is no longer on the board. ") +
        (j.description ? "This is the copy saved to your account" + (j.savedOn ? " on " + fmt(j.savedOn) : "") + ". It stays until you unstar the job." :
          "Its details are saved to your account until you unstar the job."))) : null,
      j.check ? el("div", {class: "notice check"}, el("p", null, "Check before applying: " + j.check.join("; ") + "."),
        el("p", null, "Never pay, buy gift cards or share banking details to get a job.")) : null,
      el("div", {class: "actions"},
        url ? action("Open on employer site", url, !j.saved) : null,
        applyUrl && applyUrl !== url ? action("Apply", applyUrl, !url) : null,
        reports && !j.saved ? el("button", {class:"flag", onclick:() => report(j)}, "⚑ Report job") : null),
      el("h3", {class: "sectionTitle"}, "Job description"),
      posting(j));
  }

  const decoded = s => { try { return decodeURIComponent(s); } catch { return s; } };      // a damaged link must not stop the page
  const current = () => { const m = location.hash.match(/^#(?:\/starred)?\/job\/(.+)$/); return m ? decoded(m[1]) : null; };
  const keyOf = link => link ? decodeURIComponent(link.hash.slice(link.hash.indexOf("/job/") + 5)) : null;   // the job a card opens
  // Keep the list position when a phone user returns from a posting.
  let listPosition = null;
  // A job opens at the tap itself; the fox only comes after it (critters.js). It must never wait for a helper (the owner's
  // choice, 2026-12-30: it used to open under the fox's paw, 0.3 s after the tap).
  $("rows").addEventListener("click", e => {
    const link = e.target.closest(".row");
    if (!link || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    if (!desktop.matches) listPosition = {y: window.scrollY, hash: link.hash, library: starred()};
    loadText(state.byKey.get(keyOf(link)));
  });
  // Pointing at a card, or touching it, already fetches its posting text, so it is usually there when the job opens.
  let pointing;
  const fetchAhead = e => loadText(state.byKey?.get(keyOf(e.target.closest?.(".row"))), "low");
  $("rows").addEventListener("pointerover", e => { clearTimeout(pointing); if (e.pointerType === "mouse") pointing = setTimeout(fetchAhead, 70, e); });
  $("rows").addEventListener("touchstart", fetchAhead, {passive: true});
  $("rows").addEventListener("focusin", fetchAhead);

  let lastView = "";
  function route() {
    if (!state.data) return;
    const view = tracking() ? "tracker" : starred() ? "starred" : "explore";
    const entered = view !== lastView;
    lastView = view;
    if (tracking()) {
      if (entered) deck.count = CARDS;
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

  // Loads the board: board.json has everything about it and its first jobs, which are shown at once; the rest follows in parts
  // (board/NNN.json), a few at a time, and joins the list in order.
  const published = document.documentElement.dataset.board;
  async function load(again = false) {
    let board;
    try {
      // "no-cache": always checked with the server, but an unchanged board is not downloaded again
      const r = await (published && !again && window.jobsDownload || fetch(published || "/api/board", {cache: "no-cache"}));
      if (!r.ok && published) throw new Error("The jobs aren’t published yet. Run the Publish site workflow on GitHub.");
      board = await r.json(); if (!r.ok) throw new Error(board.error || "Couldn’t load jobs.");
    } catch (e) {
      const said = e instanceof TypeError ? "" : e.message;          // that would be the browser's own words for a lost connection
      $("made").textContent = `${said || "Couldn’t load jobs."} Trying again…`;
      await later(wait());
      return load(true);
    }
    const {columns, jobs, parts = [], ...about} = board;
    show(empty(about));
    load.failed = false;
    setUp();
    await add(state, jobs || columns);
    route();
    for (let first = true; !state.whole; first = false) {
      try {
        await rest(state, parts, () => { if (late !== null) draw(); else goOn(); });
        complete(state);
        if (!first) {                            // what was worked out without the missing jobs is worked out again
          employers = state.cities = towns.of = null;
          hits.version++;
        }
      } catch (e) {
        if (e === NEWER && (!again || !first)) return load(true);
        load.failed = true;
        if (first) { connect(); if (!search.done) goOn(); }
        draw();
        await later(e === NEWER ? 60000 : wait());
      }
    }
    load.failed = false;
    if ($("filters").open) preview();
    if (!search.done) goOn();
    if (!connect.asked) connect();
    draw();
    for (const part of [cardHeight, cities, employerList]) whenIdle(() => part());       // so that Job Lens opens at once
    warmUp();
  }
  const wait = () => [3000, 8000, 20000, 60000][Math.min(wait.n = (wait.n ?? -1) + 1, 3)];       // between one try and the next
  const NEWER = new Error("published again since");      // a file is for another list than the one it was asked for
  const allIn = () => state.whole || load.failed;
  const empty = about => ({data: {...about, jobs: [], open: about.count}, names: new Map(about.sources.map(s => [s.id, s.name])),
    byKey: new Map(), at: [], here: 0, whole: false, newest: null, cities: null, out: null});
  function show(board) {
    Object.assign(state, board);
    Object.assign(hits, {files: new Map(), words: new Map(), version: 0, waiting: false});
    search = {};
  }
  async function rest(board, parts, added = () => {}) {
    const files = [], {stamp, packed} = board.data;
    const get = n => getJson(`board/${fileName(n + 1)}?v=${parts[n]}`, {}, packed);
    const ask = n => files[n] ??= insist(() => get(n));
    for (let n = board.here; n < parts.length; n++) {      // after a failure: from where it stopped
      for (let k = n; k < Math.min(n + 4, parts.length); k++) ask(k).catch(() => { /* told when its turn comes */ });
      const part = await ask(n);
      files[n] = true;                           // no longer needed
      if (part.stamp !== stamp) throw NEWER;
      await add(board, part.columns);
      board.here = n + 1;
      added();
    }
  }
  // Takes jobs in, a slice at a time: columns as published, or a list of jobs as the local server sends them.
  function add(board, from) {
    const jobs = Array.isArray(from) ? from : null, n = jobs ? jobs.length : from.title.length, make = jobs ? i => jobs[i] : unpack(from, board.data);
    // A static deployment may outlive a browser check. Keep ordinary board entries untouched.
    const now = Date.now(), day = new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/Vancouver", year: "numeric", month: "2-digit", day: "2-digit"}).format(now);
    const fresh = j => {
      if (!j.browser_checked) return true;
      const age = now - Date.parse(j.browser_checked);
      return age >= 0 && age < 86400000 && j.closing_date > day;
    };
    let i = 0;
    return new Promise(resolve => (function slice() {
      const until = performance.now() + SLICE;
      while (i < n && performance.now() < until) {
        for (const end = Math.min(i + 50, n); i < end; i++) {
          const j = make(i), kept = fresh(j);
          j._n = board.at.length;
          board.at.push(kept ? j : null);
          if (!kept) continue;
          place(j);
          board.data.jobs.push(j);
          board.byKey.set(j.key, j);
        }
      }
      if (i < n) soon(slice); else resolve();
    })());
  }
  function complete(board) {
    takeDown(board);
    const {jobs, sources} = board.data, counts = new Map();
    for (const j of jobs) counts.set(j.source, (counts.get(j.source) || 0) + 1);
    for (const source of sources) source.count = counts.get(source.id) || 0;
    board.data.open = jobs.length;
    board.whole = true;
  }
  // Jobs that were taken down since the site was published: the owner's computer notes them within minutes (jobs/sensor.py of the
  // scraper), and this asks for the note every few minutes. {gone: {employer: [job keys]}, silent: [employers whose jobs could not be
  // confirmed for two days]}. A job that is off the note again comes back. The note can only hide jobs, and never more than TOO_MANY
  // of them: that would be a fault, or somebody else's work, so then every job stays.
  const NOTE = document.documentElement.dataset.gone, NOTE_EVERY = 5 * 60000, TOO_MANY = 0.1;
  let note = null;
  function takeDown(board) {
    if (!note || board.data.paused) return false;
    const out = board.out ??= new Map(), all = board.data.jobs.length + out.size, off = new Set();
    for (const [key, j] of [...board.byKey, ...out]) if (note.silent.has(j.source) || note.gone.get(j.source)?.has(key)) off.add(key);
    if (off.size > Math.max(50, all * TOO_MANY)) off.clear();
    let changed = false;
    for (const key of off) {
      const j = board.byKey.get(key);
      if (!j) continue;
      out.set(key, j);
      board.byKey.delete(key);
      board.at[j._n] = null;
      changed = true;
    }
    for (const [key, j] of out) {
      if (off.has(key)) continue;
      out.delete(key);
      board.byKey.set(key, j);
      board.at[j._n] = j;
      changed = true;
    }
    if (changed) board.data.jobs = board.at.filter(Boolean);
    return changed;
  }
  async function askNote() {
    if (!NOTE || document.hidden || performance.now() - (askNote.at ?? -1e9) < NOTE_EVERY) return;
    askNote.at = performance.now();
    try {
      const got = await getJson(NOTE, {cache: "no-cache", credentials: "omit", referrerPolicy: "no-referrer"}, false);
      const texts = list => new Set(Array.isArray(list) ? list.filter(x => typeof x === "string") : []);
      note = {gone: new Map(Object.entries(got?.gone || {}).map(([id, keys]) => [id, texts(keys)])), silent: texts(got?.silent)};
    } catch { return; }                          // the jobs stay as they are until the next time
    if (!state.whole || renew.on || !takeDown(state)) return;
    complete(state);
    search = {};
    employers = state.cities = state.newest = towns.of = null;
    hits.version++;
    draw();
    if ($("filters").open) preview();
  }
  // The site is published again several times a day. When a file turns out to be for a newer list than the one on this page, the
  // new list is fetched, unseen, and takes the old one's place. False when that was just tried.
  function renew() {
    if (renew.on) return true;
    if (performance.now() - (renew.at ?? -1e9) < 60000) return false;
    renew.at = performance.now();
    renew.on = true;
    (async () => {
      const {columns, parts = [], ...about} = await getJson(published, {cache: "no-cache"}, false), board = empty(about);
      await add(board, columns);
      await rest(board, parts);
      complete(board);
      show(board);
      employers = towns.of = null;
      if ($("filters").open) { showSectors(); if (!$("lensPick").hidden) { const at = $("companies").scrollTop; showEmployers(); $("companies").scrollTop = at; } }
    })().catch(() => { hits.files.clear(); }).finally(() => { renew.on = false; hits.version++; draw(); if ($("filters").open) preview(); });
    return true;
  }
  function setUp() {
    const data = state.data;
    const when = data.made.replace(/^(\d{4})-(\d\d)-(\d\d) /, (_, y, m, d) => fmt(`${y}-${m}-${d}`) + ", ");
    $("updated").textContent = "Updated " + when + " MT";
    $("updated").title = "Edmonton time";
    const f = state.filters;
    const active = id => state.names.has(id);
    if (!data.paused) {                        // with every job hidden no employer is known: keep the visitor's choices for later
      f.include = f.include.filter(active);
      f.exclude = f.exclude.filter(active);
    }
    f.keywords = (Array.isArray(f.keywords) ? f.keywords : []).map(some => [some].flat().filter(k => k && typeof k === "string")).filter(some => some.length);
    f.sectors = f.sectors.filter(id => SECTORS.some(s => s.id === id));
    // Filters kept from before there were categories: "everyone except these" ticks all three, and "only these" needs no exceptions.
    if (f.exclude.length && !f.sectors.length) { if (f.include.length) f.exclude = []; else f.sectors = SECTORS.map(s => s.id); }
    fillSelect($("province"), "All of Canada", Object.entries(data.provinces), f.province);
    f.province = $("province").value;
    fillSelect($("region"), "All locations", Object.entries(data.provinces), f.province);
    $("region").disabled = false;
    if (f.place && data.towns && !data.paused) {
      cityOptions(f.province, f.place);
      f.place = $("place").value;
    }
    fillSelect($("edu"), "Any education", data.education.map(k => [k, k]), f.edu);
    $("sort").value = state.sort;
    $("lens").disabled = false;
  }
  function connect() {
    const config = document.documentElement.dataset;
    if (!config.project || connect.asked) return;
    connect.asked = true;
    $("account").hidden = false;
    $("syncStatus").textContent = "Connecting…";
    insist(again => import("./account.js" + again)).then(module => module.connect(config, (keys, settled) => {
      stars = keys ? new Set(keys) : guest;
      starsSettled = !!keys && !!settled;
      if (!keys) { copied.clear(); copyNote = ""; }
      keepCopies();
      draw();
    }, (entries, status) => {
      stages = entries;
      stageStatus = status;
      keepCopies();
      redraw();
    }, showPlace)).then(client => { account = client; keepCopies(); draw(); }).catch(() => {
      accountFailed = true;
      draw();
      $("syncStatus").textContent = "Sign-in unavailable right now, so jobs can't be starred. Reload to try again.";
    });
  }
  // The published files hold the jobs as columns, each repeated value once (pipeline/site_data.py pack). Returns a function that
  // makes the job at a place in them.
  function unpack(c, board) {
    const n = c.title.length;
    const marked = places => { const all = new Uint8Array(n); for (const i of places) all[i] = 1; return all; };
    const filled = marked(c.filled), textless = marked(c.textless);
    const [[folders, folder], names] = c.key, coded = field => i => c[field][0][c[field][1][i]];
    const [company, location, regions, employment, salary, department, closing_date, closing_text, first_seen] = ["company", "location",
      "regions", "employment", "salary", "department", "closing_date", "closing_text", "first_seen"].map(coded);
    const kinds = new Map();                     // the same mix of job types: the same list
    const typesOf = bits => {
      if (!kinds.has(bits)) kinds.set(bits, board.types.filter((_, k) => bits >> k & 1));
      return kinds.get(bits);
    };
    // an application link: 0 when it is the job's own, or [how much of the start they share, the rest]
    const applyTo = (link, url) => link === undefined ? "" : link === 0 ? url : url.slice(0, link[0]) + link[1];
    return i => {
      const key = folders[folder[i]] + names[i], url = c.url[i] ?? key;
      return {_n: 0, key, title: c.title[i], company: company(i), source: board.sources[c.source[i]].id, location: location(i),
        regions: regions(i), unsure: c.unsure[i] || "", employment: employment(i), salary: salary(i), department: department(i),
        closing_date: closing_date(i), closing_text: closing_text(i), first_seen: first_seen(i), url,
        apply_url: applyTo(c.apply_url[i], url), email: c.email[i] || "", types: typesOf(c.types[i]), edu: board.education[c.edu[i]],
        filled: !!filled[i], textApart: !textless[i], description: "", lang: c.lang[i], check: c.check[i],
        browser_checked: c.browser_checked[i]};
    };
  }

  // Gets search ready in the gaps while the page is idle, so the first letter typed is as quick as the next.
  const whenIdle = window.requestIdleCallback ? f => requestIdleCallback(f, {timeout: 4000}) : f => setTimeout(f, 60);
  function warmUp(from = 0) {
    whenIdle(gap => {
      const jobs = state.data.jobs, until = performance.now() + Math.min(8, gap?.timeRemaining?.() || 6);
      let i = from;
      while (i < jobs.length && performance.now() < until) for (const end = Math.min(i + 200, jobs.length); i < end; i++) wordsOf(jobs[i]);
      if (i < jobs.length) warmUp(i);
    });
  }

  // Posting text. The published board.json leaves it out (it is hundreds of megabytes); it is in many small files
  // (text/NNN.json, pipeline/site_data.py), and the one with a job's text is fetched when that job is opened or about to be.
  // (The local server's jobs have their text already: nothing to load.)
  const texts = {coming: new Map(), failed: new Set()};
  const hasText = j => !!(j.description || j.textApart);
  const textComing = j => !j.description && j.textApart && !texts.failed.has(j.key);
  function loadText(j, priority = "high") {
    if (!j || j.description || !j.textApart || texts.coming.has(j.key)) return;
    const n = partOf(j.key, state.data.text.length);
    texts.coming.set(j.key, insist(() => getJson(`text/${fileName(n)}?v=${state.data.text[n]}`, {priority})).then(found => {
      j.description = found[j.key] || "";
      if (!j.description) throw new Error("no text");
      texts.failed.delete(j.key);
    }).catch(() => texts.failed.add(j.key)).finally(() => { texts.coming.delete(j.key); arrived(j); }));
  }
  function arrived(j) {
    const post = $("pane").dataset.key === j.key && $("pane").querySelector(".post"), gap = post && post.querySelector(".text-loading");
    if (gap) {                                   // the posting on screen was waiting for it
      gap.replaceWith(posting(j));
      const bar = post.querySelector(".langbar");
      if (bar) dressBar(bar, j);
    }
    keepCopies();
  }

  let typing;
  $("q").addEventListener("input", e => {
    $("map").disabled = true;
    clearTimeout(typing);
    typing = setTimeout(() => { state.q = e.target.value.trim(); state.shown = PAGE; draw(); }, 120);
  });
  $("sort").addEventListener("change", e => { state.sort = e.target.value; save(); draw(); });
  $("more").addEventListener("click", () => { state.shown += PAGE; draw(); });
  // Moving between pages: the page changes at once (taps are never held up), then its new content rises softly into
  // place instead of cutting in. Only opacity and position move, which the browser animates off the main thread.
  let shown = current();                       // the job on screen before this change (the address has already moved)
  function navigate() {
    const was = shown, view = lastView;
    route();
    shown = current();
    if (!state.data || calm.matches || document.hidden || tracking() || (was === shown && view === lastView)) return;
    const fresh = current() ? $("pane").firstElementChild : $("rows");
    fresh?.animate([{opacity: 0, transform: "translateY(12px)"}, {opacity: 1, transform: "none"}],
      {duration: 280, easing: "cubic-bezier(.2, .8, .2, 1)"});
  }
  window.addEventListener("hashchange", navigate);
  load();
  askNote();
  setInterval(askNote, 30000);                   // it asks only when five minutes have passed and the page is on screen
  document.addEventListener("visibilitychange", askNote);
})();
