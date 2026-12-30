// Runs before the job board in the example site (scripts/employers_page.py). It makes 800,000 SAMPLE jobs, spread across Canada, in the visitor's
// own browser: nothing that size is downloaded. Every job is worked out from its number, so none of them takes room until it is looked at.
// It also says what sign-in and links to an employer would do on the real site, and keeps nothing in the browser.
"use strict";
(() => {
  const TOTAL = 800000, FIRST = 2000, PART = 10000, FILES = 2048;       // FIRST and PART as in pipeline/site_data.py

  // The example may be on the same address as the real site: never read or change a visitor's real filters there.
  const kept = new Map(new URLSearchParams(location.search).has("map") ? [["look", "classic"]] : []);      // the map alone needs no moving sky
  Object.defineProperty(window, "localStorage", {value: {
    getItem: k => kept.has(k) ? kept.get(k) : null, setItem: (k, v) => { kept.set(k, String(v)); }, removeItem: k => { kept.delete(k); }}});

  const realFetch = window.fetch.bind(window), json = url => realFetch(url).then(r => r.json());
  const now = new Date(), day0 = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) / 864e5;
  const date = n => new Date((day0 + n) * 864e5).toISOString().slice(0, 10);
  // The same whole number for the same job every time, well mixed.
  const mix = (n, salt) => {
    n = Math.imul(n + 1 ^ salt, 0x9E3779B1); n ^= n >>> 15; n = Math.imul(n, 0x85EBCA6B); n ^= n >>> 13; n = Math.imul(n, 0xC2B2AE35);
    return (n ^ n >>> 16) >>> 0;
  };

  const TYPES = ["Permanent", "Full-time", "Part-time", "Temporary", "Casual", "Contract", "Seasonal", "Fixed-term contract", "Apprenticeship",
    "Freelance", "Internship/co-op", "Others"];
  const EDUCATION = ["No formal education", "High school", "Certificate or diploma", "Bachelor’s degree", "Master’s degree", "Doctorate", "Not specified"];
  const PROVINCES = {AB: "Alberta", BC: "British Columbia", MB: "Manitoba", NB: "New Brunswick", NL: "Newfoundland and Labrador", NS: "Nova Scotia",
    NT: "Northwest Territories", NU: "Nunavut", ON: "Ontario", PE: "Prince Edward Island", QC: "Québec", SK: "Saskatchewan", YT: "Yukon"};
  const WORK = [["Permanent full-time", ["Permanent", "Full-time"], 11], ["Permanent part-time", ["Permanent", "Part-time"], 5],
    ["Temporary full-time", ["Full-time", "Temporary"], 3], ["Contract full-time", ["Full-time", "Contract"], 2],
    ["Casual", ["Casual"], 2], ["Seasonal full-time", ["Full-time", "Seasonal"], 1]].flatMap(([name, types, share]) => Array(share).fill({name, types}));
  const DAYS = 60;                                                      // the jobs close over this many days, soonest first
  const CLOSES = Array.from({length: DAYS + 5}, (_, n) => date(n)), SEEN = Array.from({length: 30}, (_, n) => date(-n));

  // The employers: each town gets a few, a city many more. Then which town a job is in, by the town's share.
  let occupations, employers, towns, pick;
  function prepare(samples, weights) {
    const number = new Map(samples.occupations.map((o, n) => [o.title, n]));
    occupations = samples.occupations.map(o => ({...o, title: "SAMPLE: " + o.title, pays: Array.from({length: 8}, (_, k) => {
      const low = o.low * (1 + k * .015), high = o.high * (1 + k * .015);
      return o.per === "hour" ? `$${low.toFixed(2)} to $${high.toFixed(2)} per hour`
        : `$${(Math.round(low / 100) * 100).toLocaleString("en-CA")} to $${(Math.round(high / 100) * 100).toLocaleString("en-CA")} per year`;
    })}));
    employers = [{id: "yours", name: "Your Organization", category: "private", jobs: [], count: 0}];
    const kinds = samples.employers, names = Object.keys(weights), all = names.reduce((sum, t) => sum + weights[t], 0);
    pick = new Uint16Array(1 << 18);
    let at = 0, sum = 0;
    towns = names.map((name, n) => {
      const [province, town] = name.split("|"), w = weights[name], many = Math.min(kinds.length, 2 + Math.floor(w / 9)), first = employers.length;
      const start = mix(n, 77) % kinds.length;
      for (let k = 0; k < many; k++) {
        const kind = kinds[(start + k * 7) % kinds.length];             // 7 and 25 share no divisor: every kind comes round once
        employers.push({id: "s" + employers.length, name: `SAMPLE ${kind.name}, ${town}`, category: kind.kind, jobs: kind.jobs.map(t => number.get(t)), count: 0});
      }
      sum += w;
      for (const end = Math.round(sum / all * pick.length); at < end; at++) pick[at] = n;
      return {province, name: town, regions: {[province]: [town]}, city: [name], where: `${town}, ${province}`, first, many};
    });
  }
  const townOf = n => n < 3 ? yours[n].town : towns[pick[mix(n, 1) >>> 14]];
  const employerNumber = n => { if (n < 3) return 0; const t = townOf(n); return t.first + mix(n, 2) % t.many; };
  const occupationNumber = n => { if (n < 3) return yours[n].job; const e = employers[employerNumber(n)]; return e.jobs[mix(n, 3) % e.jobs.length]; };
  const workOf = n => n < 3 ? WORK[0] : WORK[mix(n, 4) % WORK.length];
  const closesIn = n => n < 3 ? 4 : 5 + Math.floor((n - 3) / (TOTAL - 3) * DAYS);
  const seenAgo = n => n < 3 ? 0 : mix(n, 6) % 30;
  let yours;

  class Job {
    constructor(n) { this._n = n; }
    get key() { return "sample-" + this._n; }
    get url() { return "https://careers.example.com/sample/" + this._n; }
    get title() { return occupations[occupationNumber(this._n)].title; }
    get source() { return employers[employerNumber(this._n)].id; }
    get company() { return employers[employerNumber(this._n)].name; }
    get location() { return townOf(this._n).where; }
    get regions() { return townOf(this._n).regions; }
    get _where() { return townOf(this._n).where; } set _where(_) { /* always worked out */ }
    get _cities() { return townOf(this._n).city; } set _cities(_) { /* always worked out */ }
    get employment() { return workOf(this._n).name; }
    get types() { return workOf(this._n).types; }
    get salary() { return occupations[occupationNumber(this._n)].pays[mix(this._n, 5) % 8]; }
    get department() { return occupations[occupationNumber(this._n)].team; }
    get edu() { return EDUCATION[occupations[occupationNumber(this._n)].edu]; }
    get closing_date() { return CLOSES[closesIn(this._n)]; }
    get first_seen() { return SEEN[seenAgo(this._n)]; }
  }
  Object.assign(Job.prototype, {unsure: "", closing_text: "", apply_url: "", email: "", filled: false, textApart: true, description: ""});

  function text(n) {
    const o = occupations[occupationNumber(n)], e = employers[employerNumber(n)], t = townOf(n), list = items => items.map(x => "• " + x).join("\n");
    return `SAMPLE posting. This job is made up, to show how a posting looks on Job Finder.\nAbout the role\n${o.about}` +
      (n < 3 ? "\nThis is where your own job description would appear. Job seekers can read all of it here, then follow the button above to your careers site to apply." : "") +
      `\nThis job is with ${e.name === "Your Organization" ? "your organization" : e.name} in ${t.where}.` +
      `\nWhat you will do\n${list(o.do)}\nWhat you bring\n${list(o.need)}\nHow to apply\nOn the real site, people apply on the employer’s own careers site.`;
  }

  const crc = name => {                                                 // as partOf in ui/board.js
    let c = -1;
    for (const byte of new TextEncoder().encode(name)) { c ^= byte; for (let k = 0; k < 8; k++) c = c >>> 1 ^ (c & 1 ? 0xEDB88320 : 0); }
    return ((c ^ -1) >>> 0) % FILES;
  };
  const base64 = bytes => {
    let s = "";
    for (let i = 0; i < bytes.length; i += 32768) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 32768));
    return btoa(s);
  };
  let words;                                                            // a word -> the occupations whose text has it
  function searchFile(part) {
    if (!words) {
      words = new Map();
      occupations.forEach((o, n) => {
        for (const w of new Set([o.about, ...o.do, ...o.need].join(" ").toLowerCase().match(/[0-9a-zà-öø-ÿœ]+/g))) {
          if (!words.has(w)) words.set(w, new Uint8Array(occupations.length));
          words.get(w)[n] = 1;
        }
      });
    }
    const found = {stamp: "sample", words: [], jobs: []};
    for (const [w, has] of words) {
      if (crc(w.slice(0, 3)) !== part) continue;
      const steps = new Uint8Array(TOTAL * 2);
      let k = 0, last = -1;
      for (let n = 0; n < TOTAL; n++) if (has[occupationNumber(n)]) {
        let step = n - last;
        for (; step > 127; step >>= 7) steps[k++] = step & 127 | 128;
        steps[k++] = step;
        last = n;
      }
      found.words.push(w);
      found.jobs.push(base64(steps.subarray(0, k)));
    }
    return found;
  }
  function newestFirst() {
    const each = new Uint32Array(31), order = new Uint8Array(TOTAL * 3);
    for (let n = 0; n < TOTAL; n++) each[seenAgo(n) + 1]++;
    for (let d = 1; d < 31; d++) each[d] += each[d - 1];
    for (let n = 0; n < TOTAL; n++) { const k = each[seenAgo(n)]++ * 3; order[k] = n >> 16; order[k + 1] = n >> 8; order[k + 2] = n; }
    return {stamp: "sample", order: base64(order)};
  }
  const columns = (from, to) => ({title: {length: to - from}, make: i => new Job(from + i)});
  let ready;
  const data = () => ready ??= Promise.all([json("samples.json"), json("towns.json")]).then(([samples, weights]) => {
    prepare(samples, weights);
    const job = title => occupations.findIndex(o => o.title === "SAMPLE: " + title), town = name => towns.find(t => t.city[0] === name);
    yours = [{job: job("Customer Service Representative"), town: town("AB|Calgary")}, {job: job("Payroll Coordinator"), town: town("ON|Toronto")},
      {job: job("Warehouse Associate"), town: town("NS|Halifax")}];
    for (let n = 0; n < TOTAL; n++) employers[employerNumber(n)].count++;
  });
  async function answer(url) {
    await data();
    const part = parseInt(url.split("/")[1], 16);
    if (url.startsWith("newest.json")) return newestFirst();
    if (url.startsWith("board/")) return {stamp: "sample", columns: columns(FIRST + (part - 1) * PART, Math.min(TOTAL, FIRST + part * PART))};
    if (url.startsWith("search/")) return searchFile(part);
    if (url.startsWith("text/")) return new Proxy({}, {get: (_, key) => typeof key === "string" && key.startsWith("sample-") ? text(+key.slice(7)) : undefined});
    return {kind: "board", made: date(0) + " 09:00", today: date(0), count: TOTAL, with_text: TOTAL, stamp: "sample", newest: "sample", packed: false,
      sources: employers.map(({id, name, category, count}) => ({id, name, category, count})), unsorted: [], hidden: [], provinces: PROVINCES,
      types: TYPES, education: EDUCATION, towns: towns.map(t => t.city[0]).sort(), text: Array(FILES).fill("sample"),
      search: {parts: FILES, version: "sample", deep: []}, parts: Array(Math.ceil((TOTAL - FIRST) / PART)).fill("sample"), columns: columns(0, FIRST)};
  }
  window.fetch = (url, options) => /^(board\.json|newest\.json|board\/|search\/|text\/)/.test(url)
    ? answer(url).then(made => ({ok: true, status: 200, json: async () => made})) : realFetch(url, options);

  let note, timer;
  function say(message) {
    if (!note) {
      note = document.createElement("p");
      note.setAttribute("role", "status");
      note.style.cssText = "position:fixed;z-index:9;left:50%;bottom:24px;translate:-50% 0;width:max-content;max-width:min(440px,calc(100vw - 32px));" +
        "margin:0;padding:14px 20px;border-radius:14px;background:#0c3a34;color:#fff;font-weight:600;line-height:1.4;box-shadow:0 12px 34px rgb(0 0 0/.35)";
    }
    document.body.append(note);
    note.textContent = message;
    clearTimeout(timer);
    timer = setTimeout(() => note.remove(), 5000);
  }
  document.addEventListener("click", e => {
    const at = what => e.target.closest?.(what);
    const message = at(".star") ? "On the real site, job seekers sign in to star a job and keep track of it."
      : at(".share button") ? "On the real site, this copies a link to the posting."
      : at('a[href^="https://careers.example.com"]') ? "On the real site, this opens the posting on your own careers site, where people apply."
      : null;
    if (!message) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    say(message);
  }, true);
})();
