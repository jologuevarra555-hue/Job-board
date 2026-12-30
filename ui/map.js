// Lazy-loaded Canadian hiring map. Its picture (land, heat, names) is drawn away from the page by ui/streets.js; the pins on it
// are buttons made here. Both use the same projection and the same town groups.
// Lambert azimuthal equal-area, centred on Canada. Positions and distances here are in km.
export function project(lat, lon) {
  const rad = Math.PI / 180, phi = lat * rad, delta = (lon + 96) * rad;
  const s = Math.sin(55 * rad), c = Math.cos(55 * rad);
  const a = Math.sin(phi), b = Math.cos(phi) * Math.cos(delta);
  const k = 6371 * Math.sqrt(2 / (1 + s * a + c * b));
  return {x: k * Math.cos(phi) * Math.sin(delta), y: k * (s * b - c * a)};
}

// Inverse of the equal-area projection above. Each vector tile is projected back into
// the same space as the markers, so switching detail levels never moves a town.
export function coordinates(x, y) {
  const rad = Math.PI / 180, lat0 = 55 * rad;
  const r = Math.hypot(x,y);
  if (!r) return [55,-96];
  const angle = 2 * Math.asin(r / 12742), a = Math.sin(angle), b = Math.cos(angle);
  const lat = Math.asin(b*Math.sin(lat0) - y*a*Math.cos(lat0)/r);
  const lon = Math.atan2(x*a,r*Math.cos(lat0)*b + y*Math.sin(lat0)*a);
  return [lat/rad, lon/rad-96];
}

export function streetTiles({cx,cy,w,h,scale}) {
  const rad = Math.PI / 180, [lat,lon] = coordinates(cx,cy);
  if (!(lat > 37 && lat < 85 && lon > -155 && lon < -40 && scale >= 1.1)) return [];
  let z = Math.min(14,Math.round(Math.log2(40030*Math.cos(lat*rad)*scale/505)));
  for (; z >= 4; z--) {
    const n = 2 ** z, cols = [], rows = [];
    for (const dx of [-.5,0,.5]) for (const dy of [-.5,0,.5]) {
      const [a,b] = coordinates(cx+dx*w/scale,cy+dy*h/scale);
      cols.push(n*(b+180)/360);
      rows.push(n*(1-Math.asinh(Math.tan(a*rad))/Math.PI)/2);
    }
    const l = Math.floor(Math.min(...cols)), r = Math.floor(Math.max(...cols));
    const t = Math.floor(Math.min(...rows)), b = Math.floor(Math.max(...rows));
    if (t<0 || l<0 || r>=n || b>=n) return [];
    if ((r-l+1)*(b-t+1)>20) continue;
    const keys = [];
    for (let x=l; x<=r; x++) for (let y=t; y<=b; y++) keys.push([z,x,y].join('/'));
    return keys;
  }
  return [];
}

const maxScale = 1500;
export function distanceStep(scale) {
  const km = [.05,.1,.2,.5,1,2,5,10,20,50,100,200,500,1000,2000].filter(v=>v*scale<=92).at(-1) || .05;
  return {km, width:Math.round(km*scale)};
}

// Whether a pin for this town belongs on the map: it has coordinates and lies in the chosen area.
// `within`: the city of each district that has a pin of its own ({"ON|Scarborough": "ON|Toronto"}).
const inView = (key, filter, coords) => !!coords[key] && (filter.nearby ? filter.nearby.map.get(key) <= filter.nearby.km
  : filter.place ? key === filter.place || filter.within?.[key] === filter.place : !filter.province || key.startsWith(filter.province + "|"));

// One job can appear in many towns, but only once in each. Match Job Lens's grouping by employer name.
// An employer stands in every town where it has a job, so the Employers view uses these same towns.
export async function locations(jobs, filter, coords, employerOf, soon, active) {
  const byTown = new Map(), employers = new Set();
  let mapped = 0, checked = 0, until = performance.now() + 8;
  for (const job of jobs) {
    if (++checked % 100 === 0 && performance.now() >= until) {
      await new Promise(soon);
      if (!active()) return;
      until = performance.now() + 8;
    }
    let included = false, name;
    for (const key of job._cities) {
      if (!inView(key, filter, coords)) continue;
      let town = byTown.get(key);
      if (!town) {
        const label = key.slice(3) + ", " + key.slice(0, 2);
        town = {...project(...coords[key]), coordinates: [...coords[key]].reverse(), label, jobs: [], shared: [], employers: new Map()};
        byTown.set(key, town);
      }
      if (town.jobs.at(-1) === job) continue;
      town.jobs.push(job);
      if (included) { if (included !== true) included.shared.push(job); town.shared.push(job); }
      if (!included) { name = employerOf(job); employers.add(name); }
      if (!town.employers.has(name)) town.employers.set(name, []);
      town.employers.get(name).push(job);
      included = included ? true : town;       // its only town so far, then: it is in several, and in `shared` of each
    }
    if (included) mapped++;
  }
  return {towns: [...byTown.values()], mapped, employerCount: employers.size};
}

// Why a job's place is not (fully) confirmed. pipeline/locations.py (resolve) writes these words, then the provinces the
// rest may be in: "several:AB,ON". Without a province it is somewhere in Canada.
export const REASONS = {none: "No location given", country: "Canada only", province: "Province only", town: "Town not confirmed",
  several: "Several locations, not named", more: "More locations, not named", remote: "Remote"};
export const reasonOf = job => REASONS[job.unsure.split(":")[0]] || REASONS.town;

// The jobs with an unconfirmed location by province, then "Remote" and "Canada". A job open in two provinces stands in both
// and counts once in `total`. `off`: how many of them have no pin on the map.
export function unconfirmed(jobs, filter, coords, names, employerOf) {
  const groups = new Map();
  let off = 0;
  for (const job of jobs) {
    const [why, within] = job.unsure.split(":"), name = employerOf(job);
    if (!job._cities.some(key => inView(key, filter, coords))) off++;
    for (const code of why === "remote" ? ["Remote"] : within ? within.split(",") : ["Canada"]) {
      if (!groups.has(code)) groups.set(code, {code, label: names[code] || code, unsure: true, jobs: [], employers: new Map()});
      const group = groups.get(code);
      group.jobs.push(job);
      if (!group.employers.has(name)) group.employers.set(name, []);
      group.employers.get(name).push(job);
    }
  }
  const last = group => ["Remote", "Canada"].indexOf(group.code);
  return {total: jobs.length, off, groups: [...groups.values()].sort((a, b) => last(a) - last(b) || a.label.localeCompare(b.label))};
}

// A posting or employer with several sites counts once inside a cluster, just as it does in a town.
// Only a town's `shared` jobs (those in other towns too) can be there twice, and most are not.
export function totals(towns) {
  const jobs = new Set(), employers = new Set();
  let single = 0;
  for (const town of towns) {
    single += town.jobs.length - town.shared.length;
    for (const job of town.shared) jobs.add(job);
    for (const name of town.employers.keys()) employers.add(name);
  }
  return {jobs: single + jobs.size, employers: employers.size};
}

// Supercluster expects longitude first. Use the same Lambert projection as the base map for display.
const LEVELS = 13;
const pointsOf = towns => towns.map(town => ({type: "Feature", properties: {town}, geometry: {type: "Point", coordinates: town.coordinates}}));

// To be awaited between small pieces of work: lets the page draw and answer whenever 8 ms have gone by. False: stop, the map has closed.
export function slices(soon, active) {
  let until = performance.now() + 8;
  return async () => {
    if (performance.now() >= until) { await new Promise(soon); until = performance.now() + 8; }
    return active();
  };
}

// Everything the first picture needs, made before it in slices of 8 ms, so that the page never stands still while the map opens:
// the groups of towns at each level (as Supercluster's own load does, one level at a time) and what they add up to.
export async function prepare(places, Supercluster, soon, active) {
  const pause = slices(soon, active);
  if (!places.index) {
    // its own load() makes every level in one go: with no levels asked for it only takes the towns in
    const index = new Supercluster({radius: 70, maxZoom: LEVELS, minZoom: LEVELS + 1}).load(pointsOf(places.towns));
    index.options.minZoom = 0;
    for (let level = LEVELS; level >= 0; level--) {
      if (!await pause()) return;
      index.trees[level] = index._createTree(index._cluster(index.trees[level + 1], level));
    }
    places.index = index;
  }
  // The whole country is one of the first levels. The rest is made while the visitor looks at that, before they zoom in.
  const make = async (from, to) => {
    for (let level = from; level <= to; level++) {
      if (places.levels?.has(level)) continue;
      const points = [];
      for (const feature of places.index.getClusters(WORLD, level)) { points.push(group(places, feature)); if (!await pause()) return; }
      (places.levels ??= new Map()).set(level, points);
    }
  };
  await make(2, 3);
  return () => make(4, LEVELS + 1);
}

const WORLD = [-180, -90, 180, 90];
function group(places, feature) {
  const {town, cluster_id: id} = feature.properties;
  if (town) return {x: town.x, y: town.y, members: [town], jobs: town.jobs.length, employers: town.employers.size};
  const members = places.index.getLeaves(id, Infinity).map(f => f.properties.town), [lon, lat] = feature.geometry.coordinates;
  return {...project(lat, lon), members, ...totals(members)};
}
export function groups(places, Supercluster, level) {
  places.index ??= new Supercluster({radius: 70, maxZoom: LEVELS}).load(pointsOf(places.towns));
  places.levels ??= new Map();
  if (!places.levels.has(level)) places.levels.set(level, places.index.getClusters(WORLD, level).map(f => group(places, f)));
  return places.levels.get(level);
}

const provinces = [
  ["BC",54,-125], ["AB",56,-115], ["SK",55,-106], ["MB",55,-98], ["ON",51,-86],
  ["QC",52,-71], ["NL",54,-61], ["NB",46.7,-66.5], ["NS",45,-62.7], ["PE",46.4,-63.3],
  ["YT",64,-136], ["NT",64,-118], ["NU",65,-96]
];
// Where a province's dashed count may stand: on its letters, or else the nearest free spot around them.
const AROUND = [0, 20, 40, 60].flatMap(r => Array.from({length: r ? 12 : 1}, (_, i) => [r * 1.25 * Math.cos(i * Math.PI / 6), r * Math.sin(i * Math.PI / 6)]));
const compact = new Intl.NumberFormat("en-CA", {notation: "compact", maximumFractionDigits: 1});
const clamp = (n, lo, hi) => Math.max(lo, Math.min(hi, n));

// Whoever draws the picture. {draw(view), told: called with {id, bitmap or canvas, full, failed}, stop()}. `full`: with its streets.
// A background script does it, so the page stays free to follow a finger. Where that cannot be (an old browser), the page itself
// does, without streets. `loadShapes`, `loadDetail`: the outlines, for that case only.
export function painter(loadShapes, loadDetail) {
  let worker, waiting, art;
  const self = {told: null, failed: null,
    draw(view) { waiting = view; if (worker) worker.postMessage(view); else here(); },
    stop() { worker?.terminate(); worker = waiting = self.told = self.failed = null; }};
  async function here() {
    try {
      art ??= Promise.all([import("./mapart.js"), loadShapes()]);
      const [{picture}, shapes] = await art, view = waiting;
      if (!view || !self.told) return;
      waiting = null;
      const detail = await loadDetail();
      const make = (w, h) => Object.assign(document.createElement("canvas"), {width: w, height: h});
      const canvas = make(Math.round(view.w * view.ratio), Math.round(view.h * view.ratio));
      picture(canvas.getContext("2d", {alpha: false}), view, {shapes, detail, project}, null, make);
      self.told?.({id: view.id, canvas, failed: true});
    } catch { art = null; self.failed?.(); }
  }
  function without() {
    worker?.terminate();
    worker = null;
    if (waiting && self.told) here();
  }
  try {
    worker = new Worker(new URL("./streets.js", import.meta.url), {type: "module"});
    worker.onerror = without;
    worker.onmessage = ({data}) => { if (data.unable) without(); else { if (data.id === waiting?.id) waiting = null; self.told?.(data); } };
  } catch { worker = null; }
  return self;
}

const REMEMBERED = "jf-map-unconfirmed";
export function showMap({$, el, icon, plain, number, employerOf, places, open, Supercluster, painter, failed}) {
  const modal = $("jobMap"), canvas = $("mapCanvas"), scene = $("mapScene");
  const {towns, mapped} = places, unsure = $("mapUnsure");
  const tip = $("mapTip"), heat = $("mapHeat");
  const find = $("mapSearch"), list = $("mapList"), back = $("mapBack"), markers = $("mapMarkers");
  const unit = (n, word) => number(n) + " " + word + (n === 1 ? "" : "s");
  const countText = n => unit(n, companies ? "employer" : "job");
  let companies = $("mapEmployers").getAttribute("aria-pressed") === "true";
  let selected, company, region, width, height, scale, cx, cy, disposed = false;
  let data = [], previousView;
  const local = $("mapLocal"), levelText = $("mapLevel");
  $("mapSummary").hidden = false;
  find.value = "";
  tip.hidden = true;
  function select(town, name = null) {
    if (town && !selected) previousView = {cx, cy, scale, top: list.scrollTop};
    selected = town;
    company = name;
    if (town?.unsure) {                        // a list, not a point: the map stays where it is
    } else if (town) {
      cx = town.x; cy = town.y;
      const span = town.jobs.length < 100 ? 5 : 10;
      scale = Math.max(scale, Math.min(150, Math.max(55, Math.min(width,height) / span)));
    } else if (previousView) {
      ({cx, cy, scale} = previousView);
    }
    results();
    if (!town && previousView) list.scrollTop = previousView.top;
    (town ? $("mapTown") : $("mapTitle")).focus({preventScroll: true});
    redraw();
  }
  function results() {
    const query = plain(find.value.trim());
    $("mapFind").hidden = !!selected || !!region;
    $("mapDetail").hidden = !selected && !region;
    back.setAttribute("aria-label", company ? "Back to employers" : selected?.unsure ? "Back to unconfirmed locations" : selected ? "Back to towns" : "All locations");
    $("mapTown").textContent = company || selected?.label || (region ? "Towns in this group" : "");
    const before = [];
    let items, row;
    if (!selected) {
      items = region || (query ? data.filter(t => plain(t.label).includes(query)) : data);
      $("mapCount").textContent = items.length ? unit(items.length, "town") + " · Most " + (companies ? "employers" : "jobs") + " first"
        : query ? "No towns found. Try another name." : "No confirmed towns for these results.";
      row = t => {
        const jobs = unit(t.jobs.length, "job"), employers = unit(t.employers.size, "employer");
        const button = el("button", {class: "map-location" + (t.unsure ? " unsure" : ""), onclick: () => select(t)},
          el("span", {class: "map-symbol"}, icon(t.unsure ? "help" : "pin")),
          el("span", null, t.label, el("small", null, companies ? jobs : employers)),
          el("b", null, companies ? employers : jobs), icon("next"));
        if (t.unsure) return button;
        button.onpointerenter = () => highlight(t);
        button.onpointerleave = () => highlight(null);
        button.onfocus = () => highlight(t);
        button.onblur = () => highlight(null);
        return button;
      };
      if (!region && unsure.checked && open.total) {
        const found = open.groups.filter(g => !query || plain(g.label).includes(query));
        if (found.length) before.push(el("h3", null, "Unconfirmed location"), ...found.map(row));
        if (found.length && items.length) before.push(el("h3", null, "Towns"));
        $("mapCount").textContent = unit(open.total, "job") + " with an unconfirmed location · " + unit(items.length, "town");
      } else if (!region && !items.length && !query && open.total) {
        before.push(el("button", {class: "map-location", onclick: () => { unsure.checked = true; unsure.onchange(); unsure.focus(); }},
          "List " + unit(open.total, "job") + " with an unconfirmed location"));
      }
    } else if (companies && !company) {
      items = [...selected.employers].sort(([a], [b]) => a.localeCompare(b));
      $("mapCount").textContent = countText(items.length) + " · " + unit(selected.jobs.length, "job");
      row = ([name, jobs]) => el("button", {onclick: () => select(selected, name)}, name, el("b", null, unit(jobs.length, "job")));
    } else {
      items = company ? selected.employers.get(company) : selected.jobs;
      $("mapCount").textContent = (company ? selected.label + " · " : "") + unit(items.length, "job");
      if (!company) $("mapCount").textContent += " · " + unit(selected.employers.size,"employer");
      row = j => el("a", {href: "#/job/" + encodeURIComponent(j.key), onclick: () => modal.close()},
        j.title, el("small", null, employerOf(j)),
        selected.unsure ? el("small", {class: "map-why"}, reasonOf(j), j._cities.length ? " · Also in " + j._where : null) : null);
    }
    list.replaceChildren(...before);
    list.scrollTop = 0;
    let start = 0;
    function more() {
      const first = start, rows = items.slice(first, start += 40).map(row);
      list.append(...rows);
      if (start < items.length) list.append(el("button", {onclick: e => { e.currentTarget.remove(); more(); }}, "Show more"));
      if (first) rows[0].focus();
    }
    more();
  }
  function highlight(town) {
    for (const point of shown?.visible || []) point.button?.classList.toggle("highlight", !!town && point.members.includes(town));
  }
  const rank = (a, b) => b.count - a.count || a.label.localeCompare(b.label);
  // How many jobs have no pin at all, while they are not listed.
  function note() {
    $("mapOmitted").textContent = !open.off || unsure.checked ? "" :
      unit(open.off, "job") + (open.off === 1 ? " has no confirmed town and is not shown." : " have no confirmed town and are not shown.");
  }
  unsure.onchange = () => {
    try { localStorage.setItem(REMEMBERED, unsure.checked ? "1" : ""); } catch { /* this visit only */ }
    if (selected || region) selected = company = region = previousView = null;
    note();
    results();
    redraw();
  };
  try { unsure.checked = localStorage.getItem(REMEMBERED) === "1"; } catch { unsure.checked = false; }
  $("mapUnsureCount").textContent = number(open.total);
  note();
  function category(employers) {
    companies = employers;
    company = null;
    $("mapJobs").setAttribute("aria-pressed", String(!companies));
    $("mapEmployers").setAttribute("aria-pressed", String(companies));
    modal.classList.toggle("map-employers", companies);
    for (const t of [...towns, ...open.groups]) t.count = companies ? t.employers.size : t.jobs.length;
    data = [...towns].sort(rank);
    region?.sort(rank);
    const count = companies ? places.employerCount : mapped;
    $("mapSummary").textContent = countText(count) + " in " + unit(data.length, "town");
    $("mapMetric").textContent = companies ? "Employers" : "Jobs";
    results();
    redraw();
  }
  $("mapJobs").onclick = () => category(false);
  $("mapEmployers").onclick = () => category(true);
  back.onclick = () => selected ? select(company ? selected : null) : reset();
  find.oninput = results;
  heat.onchange = redraw;

  function fit(items) {
    if (!items.length) { cx = cy = 0; scale = Math.min(width/6000,height/5000); return; }
    const xs = items.map(t => t.x), ys = items.map(t => t.y);
    const left = Math.min(...xs), right = Math.max(...xs), top = Math.min(...ys), bottom = Math.max(...ys);
    cx = (left + right) / 2;
    cy = (top + bottom) / 2;
    const span = items === towns ? 125 : 6;
    scale = Math.min(maxScale, Math.max(100, width - 98) / Math.max(span, right - left),
      Math.max(100, height - 86) / Math.max(span, bottom - top));
  }
  function reset() {
    selected = company = region = previousView = null;
    find.value = "";
    fit(towns);
    results();
    redraw();
  }
  function explore(point) {
    if (point.members.length === 1) return select(point.members[0]);
    selected = company = previousView = null;
    region = [...point.members].sort(rank);
    const before = scale;
    fit(region);
    scale = Math.min(maxScale, Math.max(scale, before * 1.65));
    results();
    $("mapTown").focus({preventScroll: true});
    redraw();
  }

  // ---------- the picture and the camera ----------
  // `cx`, `cy` and `scale` are where the map is looking. What is on screen is a `scene`: a picture with its pins, somewhat larger than
  // the screen, made for one view. While the map moves, that scene is only shifted and stretched as a whole, which costs next to
  // nothing, and the next one is drawn meanwhile (see painter) and takes its place once it is there. Nothing is ever drawn while
  // a finger waits. Every change of what the map shows (not of where it looks) raises `turn`; a scene from an older turn is dropped.
  let shown, asked, held;                       // the scene on screen, the one being drawn, one that is drawn but too small yet
  let again = false, moving = false, turn = 0, serial = 0, frame, timer, flight, coming, at;
  const camera = () => ({cx, cy, scale});
  const same = (a, b) => a.cx === b.cx && a.cy === b.cy && a.scale === b.scale;
  // How far a scene still reaches past the edges of the screen (in its own margins: 1 is all of it, below 0 it no longer covers).
  function reach(s, c = camera()) {
    const factor = c.scale / s.view.scale;
    return Math.min(((s.view.w * factor - width) / 2 - Math.abs(s.view.cx - c.cx) * c.scale) / s.px,
      ((s.view.h * factor - height) / 2 - Math.abs(s.view.cy - c.cy) * c.scale) / s.py);
  }
  function place() {
    at = camera();
    const factor = scale / shown.view.scale, dx = (shown.view.cx - cx) * scale, dy = (shown.view.cy - cy) * scale;
    scene.style.transform = same(at, shown.view) ? "" : "translate3d(" + dx + "px," + dy + "px,0) scale(" + factor + ")";
  }
  function ask(view, quick) {
    if (shown?.turn === turn && same(shown.view, view) && (quick || !shown.quick)) return;     // it is there
    if (asked) { again ||= quick || asked.quick || !same(asked.view, view); return; }
    asked = plan(view, quick);
    painter.draw(asked.view);
  }
  painter.told = data => {
    const late = [shown, held].find(s => s && s.view.id === data.id);
    if (data.id !== asked?.view.id) {            // the streets of a scene that is there already
      if (!late || late.turn !== turn) return data.bitmap?.close();
      Object.assign(late, data);
      if (late === shown) paint();
      return;
    }
    const s = Object.assign(asked, data);
    asked = null;
    if (s.turn !== turn) drop(s);
    else if (shown && (moving ? reach(s) < 0 && reach(shown) >= 0 : !same(s.view, camera()) && shown.turn === turn)) {
      if (moving) { drop(held); held = s; } else drop(s);
    } else show(s);
    if (again || s.turn !== turn) { again = false; if (!moving) ask(camera(), false); }
  };
  painter.failed = failed;
  const drop = s => { s?.bitmap?.close(); if (s) s.bitmap = null; };
  function redraw() {
    turn++;
    tip.hidden = true;
    flight = null;
    moving = false;
    clearTimeout(timer);
    cancelAnimationFrame(coming);
    coming = requestAnimationFrame(() => { if (!disposed && width && height) ask(camera(), false); });
  }
  // The map moves: once a picture at most, and only the scene as a whole.
  function move() {
    moving = true;
    tip.hidden = true;
    clearTimeout(timer);
    timer = setTimeout(settle, 115);
    frame ??= requestAnimationFrame(step);
  }
  function step(now) {
    frame = null;
    if (disposed || !shown || !moving) return;
    if (flight) {
      const {from, to, start, ms} = flight, t = Math.min(1, Math.max(0, now - start) / ms), eased = 1 - (1 - t) ** 3;
      if (t === 1) { ({cx, cy, scale} = to); flight = null; }
      else {                                     // a point that stays where it is on the screen does so all the way
        scale = from.scale * (to.scale / from.scale) ** eased;
        const part = from.scale === to.scale ? 1 - eased : (1 / scale - 1 / to.scale) / (1 / from.scale - 1 / to.scale);
        cx = to.cx + (from.cx - to.cx) * part;
        cy = to.cy + (from.cy - to.cy) * part;
      }
    }
    if (held && reach(held) >= 0) { const s = held; held = null; show(s); }
    else place();
    if (flight) { frame = requestAnimationFrame(step); clearTimeout(timer); timer = setTimeout(settle, 115); }
    const factor = scale / shown.view.scale;
    if (moving && !asked && !held && (reach(shown) < .55 || factor > 1.5 || factor < .72)) ask(flight?.to || camera(), true);
  }
  function settle() {
    if (flight || disposed) return;
    clearTimeout(timer);
    moving = false;
    if (held) { const s = held; held = null; show(s); } else if (shown) place();
    ask(camera(), false);
  }
  // Glides to a view close by; one further away is there at once, as soon as it is drawn.
  function fly(to, ms) {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches || !shown) { ({cx, cy, scale} = to); return move(); }
    flight = {from: camera(), to, start: performance.now(), ms};
    move();
    ask(to, true);                               // drawn while it is on its way
  }

  // Everything about a scene but its picture: which pins and names it has and where they stand.
  function plan(at, quick) {
    const {cx, cy, scale} = at, dark = document.documentElement.classList.contains("dark"), dense = heat.checked;
    const ratio = Math.min(devicePixelRatio, 2, Math.sqrt(3500000 / (width * height * 2)));
    const px = Math.min(210, Math.round(width * .32)), py = Math.min(170, Math.round(height * .32));
    const w = width + 2 * px, h = height + 2 * py;
    const x = v => (v - cx) * scale + w / 2, y = v => (v - cy) * scale + h / 2;
    const points = [];
    for (const town of data) {
      const tx = x(town.x), ty = y(town.y);
      if (dense && !(tx < -50 || ty < -50 || tx > w + 50 || ty > h + 50)) points.push({town, px: tx, py: ty, count: town.count});
    }

    // The Lambert view spans roughly 23,000 km around a parallel at 55° N.
    const level = clamp(Math.round(Math.log2(scale * 23000 / 512) + (width < 500 ? .75 : 0)), 0, 14);
    const candidates = [];
    if (!dense) {
      for (const group of groups(places, Supercluster, level)) {
        const tx = x(group.x), ty = y(group.y);
        if (tx < -30 || ty < -30 || tx > w + 30 || ty > h + 30) continue;
        candidates.push({...group, px: tx, py: ty, count: companies ? group.employers : group.jobs});
      }
      candidates.sort((a,b) => b.count - a.count);
    }
    let visible = [];
    const boxes = [[px + width - 65, py, px + width, py + 208],
      [px, py + height - 50, px + (unsure.checked ? Math.min(345, width - 90) : 218), py + height], [px + width - 115, py + height - 50, px + width, py + height]];
    if (scale >= 1.1) boxes.push([px,py,px+176,py+56]);
    function reserve(tx, ty, a, b) { boxes.push([tx - a, ty - b, tx + a, ty + b]); }
    function free(tx, ty, a, b) {
      return !boxes.some(([l,t,r,d]) => tx + a > l && tx - a < r && ty + b > t && ty - b < d);
    }
    // A cluster near a projection boundary can still overlap another one. Combine their
    // actual members so every town stays reachable, even when coordinates coincide.
    for (const point of candidates) {
      const other = visible.find(t => Math.hypot(t.px - point.px, t.py - point.py) < 49);
      if (other) {
        other.members = other.members.concat(point.members);
        other.joined = true;
      } else visible.push(point);
    }
    if (dense && selected && !selected.unsure) visible.push({members: [selected], px: x(selected.x), py: y(selected.y), count: selected.count});
    for (const p of visible) {
      p.active = !!selected && p.members.includes(selected);
      if (p.joined) p.count = totals(p.members)[companies ? "employers" : "jobs"];
      // A selected town can still belong to a cluster at this zoom. Show its own
      // location and total, while keeping the group available to explore on click.
      if (p.active) {
        p.px = x(selected.x);
        p.py = y(selected.y);
        p.count = selected.count;
      }
      reserve(p.px, p.py, p.active ? 37 : 25, 25);
    }
    // Not a place on the map: a count for the whole province, with its letters and a dashed outline, never merged with the town pins.
    // On a map so small that they would stand in a neighbouring province, they are in the list only until you zoom in.
    const counted = unsure.checked && !dense && scale >= .1 && scale < 2.5, counts = [];
    for (const [code, lat, lon] of counted ? provinces : []) {
      const group = open.groups.find(g => g.code === code), at = project(lat, lon);
      if (!group) continue;
      const spot = AROUND.map(([a,b]) => [x(at.x) + a, y(at.y) + b]).find(([a,b]) => free(a, b, 33, 15) &&
        a > px + 33 && a < px + width - 33 && b > py + 15 && b < py + height - 15);
      if (!spot) continue;
      reserve(spot[0], spot[1], 33, 15);
      counts.push({code, group, px: spot[0], py: spot[1]});
    }

    // The names to try, most important first; ui/mapart.js finds room for them.
    const ink = dark ? "#f1faf5" : "#203f40", texts = [];
    if (selected && !selected.unsure) texts.push({text: selected.label, x: x(selected.x), ys: [y(selected.y) - 39, y(selected.y) + 39], colour: ink, font: "bold 14px"});
    for (const [name, lat, lon] of scale < 2 ? provinces : []) {
      if (counts.some(c => c.code === name) || scale < .35 && ["NS","NB","PE"].includes(name)) continue;
      const p = project(lat, lon);
      texts.push({text: name, x: x(p.x), ys: [y(p.y)], colour: dark ? "#b8d4ce" : "#577771", font: "bold 12px"});
    }
    const used = selected && !selected.unsure ? [selected.label.slice(0,-4)] : [];
    for (const p of dense ? points : visible) {
      const town = p.town || p.members.reduce((a,b) => a.count > b.count ? a : b), name = town.label.slice(0,-4), offset = dense ? 12 : 37;
      used.push(name);
      if (town === selected || p.px < px || p.py < py || p.px > px + width || p.py > py + height) continue;
      texts.push({text: dense ? name + " · " + number(p.count) : name, x: p.px, ys: [p.py - offset, p.py + offset], colour: ink, font: "600 13px", counted: true});
    }
    return {quick, turn, px, py, visible, counts, points: dense ? points : null,
      view: {id: ++serial, quick, cx, cy, scale, w, h, ratio, dark, boxes, texts, used, inner: [px, py, px + width, py + height],
        budget: Math.max(4, Math.floor(width * height / 38500)), streetNames: Math.max(6, Math.floor(width*height/(dense ? 21000 : 9000))),
        heat: dense ? Float32Array.from(points.flatMap(p => [p.px, p.py, p.count])) : null}};
  }

  // The picture of the scene on screen, and what the corner says about its streets.
  function paint() {
    let ground = $("mapGround");
    if (shown.canvas) { shown.canvas.id = "mapGround"; shown.canvas.setAttribute("aria-hidden", "true"); ground.replaceWith(shown.canvas); shown.canvas = null; }
    else if (shown.bitmap) { ground.getContext("bitmaprenderer", {alpha: false}).transferFromImageBitmap(shown.bitmap); shown.bitmap = null; }
    const {view} = shown, area = view.scale >= 1.1 && streetTiles(view).length > 0;
    local.hidden = !area;
    $("mapSources").hidden = !area || !!shown.failed;
    if (!area) return;
    const [lat,lon] = coordinates(view.cx,view.cy), north = project(lat+.001,lon);
    $("mapCompass").style.transform = "rotate("+Math.atan2(north.x-view.cx,view.cy-north.y)+"rad)";
    if (!view.quick || !levelText.textContent) levelText.textContent = shown.failed ? "Street detail unavailable" : !shown.full ? "Loading detail…" :
      view.scale >= 160 ? "Streets" : view.scale >= 12 ? "Neighbourhoods" : "Region";
  }
  function show(s) {
    drop(shown);
    shown = s;
    hovered = null;
    const {view: {scale: size, w, h}, px, py, visible, counts} = s;
    Object.assign(scene.style, {left: -px + "px", top: -py + "px", width: w + "px", height: h + "px"});
    place();
    paint();
    $("mapScale").hidden = !heat.checked;
    $("mapKey").hidden = heat.checked;
    $("mapKeyText").textContent = (companies ? "Employers" : "Jobs") + (size >= 12 ? " by town" : " per group");
    $("mapKeyUnsure").hidden = !counts.length;
    const step = distanceStep(size);
    $("mapDistance").textContent = step.km < 1 ? number(step.km*1000)+" m" : number(step.km)+" km";
    $("mapDistance").style.width = step.width + "px";
    $("zoomIn").disabled = size >= maxScale;
    $("zoomOut").disabled = size <= farthest();

    const pin = (cls, text, description, label, x, y, onclick) => {
      const button = el("button", {class: "map-point" + cls, "aria-label": label, onclick}, el("span", null, text));
      button.style.left = x + "px";
      button.style.top = y + "px";
      if (x < px || x > px + width || y < py || y > py + height) button.tabIndex = -1;
      button.onfocus = button.onpointerenter = () => showTip(description, x - px, y - py);
      button.onblur = button.onpointerleave = () => { tip.hidden = true; };
      return button;
    };
    for (const p of visible) {
      const group = p.members.length > 1;
      const description = (p.active ? selected.label : group ? unit(p.members.length, "town") : p.members[0].label) + " · " + countText(p.count);
      p.button = pin((group ? " cluster" : "") + (p.active ? " picked" : ""), !p.active && p.count >= 1000 ? compact.format(p.count) : number(p.count),
        description, description + (group ? " · Explore " + unit(p.members.length,"town") : ""), p.px, p.py, () => explore(p));
    }
    for (const c of counts) {
      const description = c.group.label + " · " + countText(c.group.count) + " with an unconfirmed location";
      c.button = pin(" unsure" + (c.group === selected ? " picked" : ""), c.code + " " + (c.group.count >= 1000 ? compact.format(c.group.count) : number(c.group.count)),
        description, description, c.px, c.py, () => select(c.group));
    }
    const focused = markers.contains(document.activeElement);
    markers.replaceChildren(...visible.map(p => p.button), ...counts.map(c => c.button));
    if (focused) canvas.focus({preventScroll: true});
    if (s.points) s.visible = s.points.map(p => ({...p, members: [p.town]}));
  }
  function showTip(description, x, y) {
    if (pointers.size || moving || scene.style.transform) return;
    tip.textContent = description;
    tip.hidden = false;
    tip.style.left = clamp(x, 110, width - 110) + "px";
    tip.style.top = (y < 75 ? y + 48 : y - 48) + "px";
  }
  const farthest = () => Math.min(width / 8500, height / 6000);
  // `ms`: glide there; without it the map is there at once (it follows a finger or a trackpad).
  function zoom(factor, x = width / 2, y = height / 2, ms = 0) {
    const from = flight?.to || camera(), next = clamp(from.scale * factor, farthest(), maxScale), by = 1 / from.scale - 1 / next;
    const to = {cx: from.cx + (x - width / 2) * by, cy: from.cy + (y - height / 2) * by, scale: next};
    if (ms) return fly(to, ms);
    flight = null;
    ({cx, cy, scale} = to);
    move();
  }
  function pan(dx, dy, ms) {
    const from = flight?.to || camera(), to = {cx: from.cx - dx / from.scale, cy: from.cy - dy / from.scale, scale: from.scale};
    if (ms) return fly(to, ms);
    flight = null;
    ({cx, cy, scale} = to);
    move();
  }
  const GLIDE = 240;
  $("zoomIn").onclick = () => zoom(2, undefined, undefined, GLIDE);
  $("zoomOut").onclick = () => zoom(.5, undefined, undefined, GLIDE);
  $("mapFit").onclick = reset;
  function expand(on) {
    modal.classList.toggle("map-full", on);
    const b = $("mapExpand");
    b.title = on ? "Exit full screen" : "Full screen";
    b.setAttribute("aria-label", b.title);
    b.replaceChildren(icon(on ? "shrink" : "expand"));
  }
  $("mapExpand").onclick = () => expand(!modal.classList.contains("map-full"));
  modal.oncancel = e => {
    if (modal.classList.contains("map-full")) { e.preventDefault(); expand(false); }
  };
  function position(e) {
    const rect = canvas.getBoundingClientRect();
    return {x: e.clientX - rect.left, y: e.clientY - rect.top};
  }
  canvas.onwheel = e => {
    e.preventDefault();
    const {x,y} = position(e);
    // a mouse wheel turns in notches, a trackpad sends many small steps
    zoom(Math.exp(clamp(-e.deltaY * (e.deltaMode ? .04 : .003), -.7, .7)), x, y, e.deltaMode || Math.abs(e.deltaY) >= 50 ? 150 : 0);
  };
  canvas.ondblclick = e => {
    if (e.target.closest("button")) return;
    const {x,y} = position(e);
    zoom(2, x, y, GLIDE);
  };
  canvas.onkeydown = e => {
    const steps = {ArrowLeft: [60,0], ArrowRight: [-60,0], ArrowUp: [0,60], ArrowDown: [0,-60]};
    if (Object.hasOwn(steps,e.key)) pan(...steps[e.key], 120);
    else if (e.key === "+" || e.key === "=") zoom(2, undefined, undefined, GLIDE);
    else if (e.key === "-") zoom(.5, undefined, undefined, GLIDE);
    else return;
    e.preventDefault();
  };
  // The pin or count nearest to a point on the screen, also while the scene is still on its way there.
  function nearest(list, x, y, a = 23, b = 0) {
    if (!shown) return;
    const {view} = shown, factor = at.scale / view.scale;
    const left = view.w / 2 + ((x - width / 2) - (view.cx - at.cx) * at.scale) / factor, top = view.h / 2 + ((y - height / 2) - (view.cy - at.cy) * at.scale) / factor;
    let best, distance = Infinity;
    for (const p of list) {
      const dx = Math.abs(p.px - left) * factor, dy = Math.abs(p.py - top) * factor, d = Math.hypot(dx, dy);
      if ((b ? dx <= a && dy <= b : d < a) && d < distance) { best = p; distance = d; }
    }
    return best;
  }
  const pointers = new Map();
  let dragged, start, hovered;
  function gesture() {
    const [a, b = a] = pointers.values();
    return {x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, span: Math.hypot(a.x - b.x, a.y - b.y)};
  }
  canvas.onpointerdown = e => {
    if (e.button !== 0) return;
    pointers.set(e.pointerId, position(e));
    start = gesture();
    if (flight) { flight = null; move(); }        // a finger stops a glide where it is
    dragged = pointers.size > 1;
    canvas.setPointerCapture(e.pointerId);
    tip.hidden = true;
  };
  canvas.onpointermove = e => {
    const {x, y} = position(e);
    if (!pointers.has(e.pointerId)) {
      if (!heat.checked || e.pointerType !== "mouse") return;
      const point = moving ? null : nearest(shown?.visible || [], x, y);
      if (hovered === point) return;
      hovered = point;
      if (point) showTip(point.town.label + " · " + countText(point.count), x, y);
      else tip.hidden = true;
      return;
    }
    const before = gesture();
    pointers.set(e.pointerId, {x, y});
    const after = gesture();
    if (!dragged && Math.hypot(start.x - after.x, start.y - after.y) < 4) return;
    dragged = true;
    if (before.span && after.span) zoom(after.span / before.span, before.x, before.y);
    pan(after.x - before.x, after.y - before.y);
  };
  canvas.onpointerup = e => {
    if (pointers.delete(e.pointerId) && !dragged) {
      const {x, y} = position(e);                 // the map itself gets every tap, so that dragging can start on a pin
      const box = nearest(shown?.counts || [], x, y, 33, 18), point = box ? null : nearest(shown?.visible || [], x, y);
      if (box) select(box.group);
      else if (point) explore(point);
    }
    if (!pointers.size && dragged) settle();
  };
  canvas.onpointercancel = e => { pointers.delete(e.pointerId); settle(); };
  canvas.onpointerleave = () => { tip.hidden = true; hovered = null; };

  function size() {
    if (width === canvas.clientWidth && height === canvas.clientHeight) return;
    const initial = !width;
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    if (initial) fit(towns);
    redraw();
  }
  const observer = new ResizeObserver(size);
  observer.observe(canvas);
  size();
  category(companies);
  modal.addEventListener("close", () => {
    disposed = true;
    painter.stop();
    for (const s of [shown, asked, held]) drop(s);
    observer.disconnect();
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    cancelAnimationFrame(coming);
    expand(false);
    modal.oncancel = null;
    $("mapSummary").hidden = true;
    for (const id of ["mapJobs","mapEmployers","mapBack","mapExpand","zoomIn","zoomOut","mapFit"]) $(id).onclick = null;
    find.oninput = heat.onchange = unsure.onchange = null;
    canvas.onpointerdown = canvas.onpointermove = canvas.onpointerup = canvas.onpointercancel = canvas.onpointerleave = null;
    canvas.onkeydown = canvas.onwheel = canvas.ondblclick = null;
    const ground = $("mapGround");
    ground.replaceWith(Object.assign(ground.cloneNode(), {width: 0, height: 0}));     // gives its memory back
    scene.style.transform = "";
    markers.replaceChildren();
    list.replaceChildren();
  }, {once: true});
}
