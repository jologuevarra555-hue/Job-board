// Lazy-loaded Canadian hiring map. Both layers use the same projection and the same town groups.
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
// the groups of towns at each level (as Supercluster's own load does, one level at a time), what they add up to, and the coasts.
export async function prepare(places, shapes, Supercluster, soon, active) {
  const pause = slices(soon, active);
  for (const name of ["neighbours", "canada", "lakes"]) await outlines(shapes[name], true, pause);
  if (!active()) return;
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

// Keep paths in map coordinates. Cull whole features before rasterizing at city scale.
const paths = new WeakMap();
function feature(line, closed) {
  const path = new Path2D();
  let west = Infinity, east = -Infinity, north = Infinity, south = -Infinity;
  for (let i = 0; i < line.length; i += 2) {
    const {x, y} = project(line[i + 1], line[i]);
    west = Math.min(x, west); east = Math.max(x, east);
    north = Math.min(y, north); south = Math.max(y, south);
    if (i) path.lineTo(x, y); else path.moveTo(x, y);
  }
  if (closed) path.closePath();
  return {path, west, east, north, south};
}
function features(lines, closed) {
  if (!paths.has(lines)) paths.set(lines, lines.map(line => feature(line, closed)));
  return paths.get(lines);
}

// The same, a few outlines at a time.
async function outlines(lines, closed, pause) {
  if (!lines || paths.has(lines)) return;
  const made = [];
  for (const line of lines) { made.push(feature(line, closed)); if (!await pause()) return; }
  paths.set(lines, made);
}

// Natural Earth 1:50m Admin 1, lakes and rivers, 1:10m mountain ranges, roads and urban areas.
// Only the initial geography is required. Extra layers arrive after the map opens.
function basemap(ctx, shapes, detail, view, dark) {
  const {cx, cy, scale, w, h} = view, dx = w / (2 * scale), dy = h / (2 * scale);
  const water = dark ? "#103442" : "#c4e1eb";
  ctx.fillStyle = water;
  ctx.fillRect(0, 0, w, h);
  ctx.save();
  ctx.translate(w / 2 - cx * scale, h / 2 - cy * scale);
  ctx.scale(scale, scale);
  ctx.lineJoin = ctx.lineCap = "round";
  function layer(lines, fill, stroke, width = 1) {
    if (!lines) return;
    ctx.lineWidth = width / scale;
    if (fill) ctx.fillStyle = fill;
    if (stroke) ctx.strokeStyle = stroke;
    for (const f of features(lines, !!fill)) {
      if (f.east < cx - dx || f.west > cx + dx || f.south < cy - dy || f.north > cy + dy) continue;
      if (fill) ctx.fill(f.path);
      if (stroke) ctx.stroke(f.path);
    }
  }
  layer(shapes.neighbours, dark ? "#213338" : "#e5e9e1");
  layer(shapes.canada, dark ? "#2d4947" : "#f6f6eb", dark ? "#67867d" : "#a2baad");
  layer(detail?.ranges, dark ? "#335945" : "#d7e8d1");
  if (scale > .4) layer(detail?.urban, dark ? "#465857" : "#e3e3dc");
  layer(shapes.lakes, water);
  layer(detail?.rivers, null, dark ? "#366677" : "#a6d4e7", scale > 1 ? 1.4 : .75);
  if (scale > .35) {
    if (scale > 1) layer(detail?.roads, null, dark ? "#64726a" : "#d8ceba", 1.1);
    layer(detail?.highways, null, dark ? "#a59674" : "#edbc75", scale > 1 ? 2 : 1);
    if (scale > 2) layer(detail?.highways, null, dark ? "#514f43" : "#fff7da", 1);
  }
  ctx.restore();
}

// Sequential indigo to yellow ramp. The heat field always uses individual towns, never cluster centres.
const colours = [[65,48,132], [45,104,161], [26,159,148], [121,206,98], [255,228,80]];
function density(ctx, layer, points, width, height) {
  const step = 3, w = Math.ceil(width / step), h = Math.ceil(height / step);
  if (layer.width !== w || layer.height !== h) {
    layer.width = w; layer.height = h;
  }
  const grid = new Float32Array(w * h);
  let peak = 1;
  const r = Math.min(15, Math.max(8, width / 85));
  for (const {px, py, count} of points) {
    const x = px / step, y = py / step;
    for (let j = Math.max(0, Math.ceil(y - r)); j <= Math.min(h - 1, y + r); j++) {
      const base = 1 - ((j - y) / r) ** 2;
      for (let i = Math.max(0, Math.ceil(x - r)); i <= Math.min(w - 1, x + r); i++) {
        const d = base - ((i - x) / r) ** 2;
        if (d <= 0) continue;
        const v = grid[j * w + i] += count * d * d * d * d;
        peak = Math.max(peak, v);
      }
    }
  }
  const surface = layer.getContext("2d"), img = surface.createImageData(w, h);
  const scale = 4 / Math.log1p(peak);
  for (let i = 0; i < grid.length; i++) {
    const value = grid[i];
    if (!value) continue;
    const t = Math.log1p(value) * scale, index = Math.min(3, Math.floor(t)), mix = t - index;
    for (let k = 0; k < 3; k++) img.data[i * 4 + k] = colours[index][k] * (1 - mix) + colours[index + 1][k] * mix;
    img.data[i * 4 + 3] = Math.min(245, 245 * value, 45 + t * 70);
  }
  surface.putImageData(img, 0, 0);
  ctx.drawImage(layer, -step / 2, -step / 2, w * step, h * step);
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

const REMEMBERED = "jf-map-unconfirmed";
export function showMap({$, el, icon, plain, number, employerOf, places, open, shapes, Supercluster, loadDetail, soon}) {
  const modal = $("jobMap"), canvas = $("mapCanvas"), scene = $("mapScene");
  const {towns, mapped} = places, unsure = $("mapUnsure");
  const surface = $("mapSurface"), ctx = surface.getContext("2d");
  const ground = $("mapGround"), base = ground.getContext("2d",{alpha:false});
  const layer = document.createElement("canvas"), tip = $("mapTip"), heat = $("mapHeat");
  const find = $("mapSearch"), list = $("mapList"), back = $("mapBack"), markers = $("mapMarkers");
  const unit = (n, word) => number(n) + " " + word + (n === 1 ? "" : "s");
  const countText = n => unit(n, companies ? "employer" : "job");
  let companies = $("mapEmployers").getAttribute("aria-pressed") === "true";
  let selected, company, region, detail, width, height, scale, cx, cy, frame, timer, snapshot, disposed = false;
  let visible = [], data = [], previousView;
  let worker, streets, streetTimer, pendingView, request = 0, drawStreetNames;
  const local = $("mapLocal"), levelText = $("mapLevel");
  function stopStreets() {
    clearTimeout(streetTimer);
    worker?.terminate();
    worker = pendingView = null;
    streets?.bitmap.close();
    streets = null;
    request++;
  }
  function unavailable() {
    stopStreets();
    levelText.textContent = "Street detail unavailable";
    $("mapSources").hidden = true;
    if (snapshot) basemap(base, shapes, detail, snapshot, snapshot.dark);
  }
  function background(view) {
    const {cx,cy,w,h,scale,dark} = view;
    const same = a => a && ["cx","cy","scale","w","h","dark","ratio"].every(k => a[k] === view[k]);
    const area = scale >= 1.1 && streetTiles(view).length;
    local.hidden = !area;
    $("mapSources").hidden = !area;
    if (!area) {
      if (worker || pendingView) stopStreets();
      basemap(base,shapes,detail,view,dark);
      return;
    }
    const [lat,lon] = coordinates(cx,cy);
    const north = project(lat+.001,lon);
    $("mapCompass").style.transform = "rotate("+Math.atan2(north.x-cx,cy-north.y)+"rad)";
    const exact = same(streets);
    if (!exact) basemap(base,shapes,detail,view,dark);
    if (streets && streets.dark === dark) {
      // Hold the previous detail in place under the new markers until sharper tiles arrive.
      const factor = scale/streets.scale, dx = (streets.cx-cx)*scale, dy = (streets.cy-cy)*scale;
      if (factor > .45 && factor < 4) {
        base.drawImage(streets.bitmap,dx+(w-streets.w*factor)/2,dy+(h-streets.h*factor)/2,
          streets.w*factor,streets.h*factor);
      }
    }
    if (same(pendingView)) return;
    clearTimeout(streetTimer);
    const id = ++request;
    pendingView = null;
    if (exact) {
      drawStreetNames(streets.labels);
      levelText.textContent = scale >= 160 ? "Streets" : scale >= 12 ? "Neighbourhoods" : "Region";
      return;
    }
    pendingView = {...view,id};
    levelText.textContent = "Loading detail…";
    streetTimer = setTimeout(() => {
      try {
        worker ??= new Worker(new URL("./streets.js",import.meta.url),{type:"module"});
        worker.onerror = unavailable;
        worker.onmessage = ({data}) => {
          if (disposed || request !== data.id) { data.bitmap?.close(); return; }
          if (data.failed) return unavailable();
          streets?.bitmap.close();
          streets = {...pendingView,...data};
          pendingView = null;
          background(snapshot);
        };
        worker.postMessage(pendingView);
      } catch { unavailable(); }
    }, 90);
  }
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
    for (const point of visible) point.button?.classList.toggle("highlight", !!town && point.members.includes(town));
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
  function redraw() {
    tip.hidden = true;
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(paint);
  }

  // Keep the last scene on its own composited layer. During gestures move that layer once per
  // frame. Repaint only when we run out of the extra margin, or after the gesture settles.
  function move() {
    tip.hidden = true;
    clearTimeout(timer);
    timer = setTimeout(redraw, 115);
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = null;
      if (!snapshot) return paint();
      const factor = scale / snapshot.scale;
      const dx = (snapshot.cx - cx) * scale, dy = (snapshot.cy - cy) * scale;
      if (Math.abs(dx) * 2 + width > snapshot.w * factor ||
          Math.abs(dy) * 2 + height > snapshot.h * factor || factor > 1.85) return paint();
      scene.style.transform = "translate3d(" + dx + "px," + dy + "px,0) scale(" + factor + ")";
    });
  }
  function paint() {
    frame = null;
    if (disposed || !width || !height) return;
    tip.hidden = true;
    hovered = null;
    const dark = document.documentElement.classList.contains("dark");
    const ratio = Math.min(devicePixelRatio, 2, Math.sqrt(3500000 / (width * height * 2)));
    const px = Math.min(210, Math.round(width * .32)), py = Math.min(170, Math.round(height * .32));
    const w = width + 2 * px, h = height + 2 * py;
    const x = v => (v - cx) * scale + w / 2, y = v => (v - cy) * scale + h / 2;
    snapshot = {cx, cy, scale, w, h, ratio, dark};
    Object.assign(scene.style, {transform: "", left: -px + "px", top: -py + "px", width: w + "px", height: h + "px"});
    if (surface.width !== Math.round(w * ratio) || surface.height !== Math.round(h * ratio)) {
      surface.width = Math.round(w * ratio);
      surface.height = Math.round(h * ratio);
      ground.width = surface.width;
      ground.height = surface.height;
    }
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0,0,w+1,h+1);
    base.setTransform(ratio, 0, 0, ratio, 0, 0);
    const dense = heat.checked;
    $("mapScale").hidden = !dense;
    $("mapKey").hidden = dense;
    $("mapKeyText").textContent = (companies ? "Employers" : "Jobs") + (scale >= 12 ? " by town" : " per group");
    const step = distanceStep(scale);
    $("mapDistance").textContent = step.km < 1 ? number(step.km*1000)+" m" : number(step.km)+" km";
    $("mapDistance").style.width = step.width + "px";
    $("zoomIn").disabled = scale >= maxScale;
    $("zoomOut").disabled = scale <= Math.min(width / 8500, height / 6000);
    const points = [];
    for (const town of data) {
      const tx = x(town.x), ty = y(town.y);
      if (tx < -50 || ty < -50 || tx > w + 50 || ty > h + 50) continue;
      points.push({town, px: tx, py: ty, count: town.count});
    }
    if (dense) density(ctx, layer, points, w, h);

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
    const focused = markers.contains(document.activeElement);
    markers.replaceChildren();
    if (focused) canvas.focus({preventScroll: true});
    visible = [];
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
      const group = p.members.length > 1, active = selected && p.members.includes(selected);
      if (p.joined) p.count = totals(p.members)[companies ? "employers" : "jobs"];
      // A selected town can still belong to a cluster at this zoom. Show its own
      // location and total, while keeping the group available to explore on click.
      if (active) {
        p.px = x(selected.x);
        p.py = y(selected.y);
        p.count = selected.count;
      }
      const where = active ? selected.label : group ? unit(p.members.length, "town") : p.members[0].label;
      const description = where + " · " + countText(p.count);
      const button = el("button", {class: "map-point" + (group ? " cluster" : "") + (active ? " picked" : ""),
        "aria-label": description + (group ? " · Explore " + unit(p.members.length,"town") : ""), onclick: () => explore(p)},
        el("span", null, !active && p.count >= 1000 ? compact.format(p.count) : number(p.count)));
      button.style.left = p.px + "px";
      button.style.top = p.py + "px";
      if (p.px < px || p.px > px + width || p.py < py || p.py > py + height) button.tabIndex = -1;
      button.onfocus = button.onpointerenter = () => showTip(description, p.px - px, p.py - py);
      button.onblur = button.onpointerleave = () => { tip.hidden = true; };
      p.button = button;
      markers.append(button);
      reserve(p.px, p.py, active ? 37 : 25, 25);
    }
    // Not a place on the map: a count for the whole province, with its letters and a dashed outline, never merged with the town pins.
    // On a map so small that they would stand in a neighbouring province, they are in the list only until you zoom in.
    const counted = unsure.checked && !dense && scale >= .1 && scale < 2.5;
    const written = new Set();
    provinceBoxes = [];
    for (const [code, lat, lon] of counted ? provinces : []) {
      const group = open.groups.find(g => g.code === code), at = project(lat, lon);
      if (!group) continue;
      const spot = AROUND.map(([a,b]) => [x(at.x) + a, y(at.y) + b]).find(([a,b]) => free(a, b, 33, 15) &&
        a > px + 33 && a < px + width - 33 && b > py + 15 && b < py + height - 15);
      if (!spot) continue;
      const description = group.label + " · " + countText(group.count) + " with an unconfirmed location";
      const button = el("button", {class: "map-point unsure" + (group === selected ? " picked" : ""), "aria-label": description, onclick: () => select(group)},
        el("span", null, code + " " + (group.count >= 1000 ? compact.format(group.count) : number(group.count))));
      written.add(code);
      button.style.left = spot[0] + "px";
      button.style.top = spot[1] + "px";
      button.onfocus = button.onpointerenter = () => showTip(description, spot[0] - px, spot[1] - py);
      button.onblur = button.onpointerleave = () => { tip.hidden = true; };
      markers.append(button);
      reserve(spot[0], spot[1], 33, 15);
      provinceBoxes.push({group, x: spot[0] - px, y: spot[1] - py});
    }
    $("mapKeyUnsure").hidden = !written.size;

    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.lineJoin = "round";
    function label(text, tx, ty, colour, font) {
      ctx.font = font;
      const half = ctx.measureText(text).width / 2 + 4;
      if (!free(tx, ty, half, 10)) return false;
      if (tx > px && tx < w - px && (tx - half < px || tx + half > w - px)) return false;
      ctx.lineWidth = 3.5;
      ctx.strokeStyle = dark ? "#193339" : "#fffffa";
      ctx.fillStyle = colour;
      ctx.strokeText(text, tx, ty);
      ctx.fillText(text, tx, ty);
      reserve(tx, ty, half + 4, 14);
      return true;
    }
    const ink = dark ? "#f1faf5" : "#203f40";
    if (selected && !selected.unsure && !label(selected.label, x(selected.x), y(selected.y) - 39, ink, "bold 14px dm-sans, sans-serif")) {
      label(selected.label, x(selected.x), y(selected.y) + 39, ink, "bold 14px dm-sans, sans-serif");
    }
    for (const [name, lat, lon] of scale < 2 ? provinces : []) {
      if (written.has(name) || scale < .35 && ["NS","NB","PE"].includes(name)) continue;
      const p = project(lat, lon);
      label(name, x(p.x), y(p.y), dark ? "#b8d4ce" : "#577771", "bold 12px dm-sans, sans-serif");
    }
    let budget = Math.max(4, Math.floor(width * height / 38500));
    const labels = dense ? points : visible.map(p => ({
      ...p, town: p.members.reduce((a,b) => a.count > b.count ? a : b)
    }));
    for (const p of labels) {
      if (p.px < px || p.py < py || p.px > px + width || p.py > py + height) continue;
      if (p.town === selected) continue;
      const name = p.town.label.slice(0,-4);
      const text = dense ? name + " · " + number(p.count) : name;
      const font = "600 13px dm-sans, sans-serif";
      const offset = dense ? 12 : 37;
      if (label(text, p.px, p.py - offset, ink, font) || label(text, p.px, p.py + offset, ink, font)) {
        if (--budget <= 0) break;
      }
    }
    if (dense) visible = points.map(p => ({...p, members:[p.town]}));
    // Label the detailed layer last, so the job counts and selected town always have priority.
    drawStreetNames = names => {
      const used = new Set(selected && !selected.unsure ? [selected.label.slice(0,-4)] : []);
      for (const p of labels) if (p.town) used.add(p.town.label.slice(0,-4));
      let left = Math.max(6, Math.floor(width*height/(dense ? 21000 : 9000)));
      for (const {x:mapX,y:mapY,type,text,angle,span} of names) {
        if (used.has(text)) continue;
        const tx = x(mapX), ty = y(mapY), place = type === "place", road = type === "road";
        if (tx < px || tx > w-px || ty < py || ty > h-py) continue;
        const name = place && scale >= 12 ? text.toUpperCase() : text;
        base.font = (place ? "650 12px" : road ? "500 12px" : "italic 600 12px")+" dm-sans, sans-serif";
        const half = base.measureText(name).width/2 + 5;
        if (half*2 > span*scale) continue;
        const a = Math.abs(Math.cos(angle))*half + 8, b = Math.abs(Math.sin(angle))*half + 11;
        if (tx-a < px || tx+a > w-px || ty-b < py || ty+b > h-py || !free(tx,ty,a,b)) continue;
        base.save();
        base.translate(tx,ty);
        base.rotate(angle);
        base.textAlign = "center";
        base.textBaseline = "middle";
        base.lineWidth = 3;
        base.lineJoin = "round";
        base.strokeStyle = dark ? "#1c2c36dd" : "#fffffbea";
        base.fillStyle = dark ? (type==="water" ? "#9ddae9" : "#d9e5e8") :
          type==="water" ? "#30758e" : type==="landmark" ? "#43745a" : place ? "#485f63" : "#5e646e";
        base.strokeText(name,0,0);
        base.fillText(name,0,0);
        base.restore();
        used.add(text);
        reserve(tx,ty,a+6,b+4);
        if (!--left) break;
      }
    };
    background(snapshot);
  }
  function showTip(description, x, y) {
    if (pointers.size || scene.style.transform) return;
    tip.textContent = description;
    tip.hidden = false;
    tip.style.left = clamp(x, 110, width - 110) + "px";
    tip.style.top = (y < 75 ? y + 48 : y - 48) + "px";
  }
  function zoom(factor, x = width / 2, y = height / 2) {
    const next = clamp(scale * factor, Math.min(width / 8500, height / 6000), maxScale);
    cx += (x - width / 2) * (1 / scale - 1 / next);
    cy += (y - height / 2) * (1 / scale - 1 / next);
    scale = next;
    move();
  }
  function pan(dx, dy) {
    cx -= dx / scale;
    cy -= dy / scale;
    move();
  }
  $("zoomIn").onclick = () => { zoom(2); redraw(); };
  $("zoomOut").onclick = () => { zoom(.5); redraw(); };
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
    zoom(Math.exp(clamp(-e.deltaY * (e.deltaMode ? .04 : .003), -.7, .7)), x, y);
  };
  canvas.ondblclick = e => {
    if (e.target.closest("button")) return;
    const {x,y} = position(e);
    zoom(2,x,y);
  };
  canvas.onkeydown = e => {
    const steps = {ArrowLeft: [60,0], ArrowRight: [-60,0], ArrowUp: [0,60], ArrowDown: [0,-60]};
    if (Object.hasOwn(steps,e.key)) pan(...steps[e.key]);
    else if (e.key === "+" || e.key === "=") zoom(2);
    else if (e.key === "-") zoom(.5);
    else return;
    e.preventDefault();
  };
  function nearest(x, y) {
    if (!snapshot || scene.style.transform) return;
    let best, distance = 23;
    for (const p of visible) {
      const d = Math.hypot(p.px - x - (snapshot.w - width) / 2, p.py - y - (snapshot.h - height) / 2);
      if (d < distance) { best = p; distance = d; }
    }
    return best;
  }
  const pointers = new Map();
  let dragged, start, hovered, provinceBoxes = [];
  function gesture() {
    const [a, b = a] = pointers.values();
    return {x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, span: Math.hypot(a.x - b.x, a.y - b.y)};
  }
  canvas.onpointerdown = e => {
    if (e.button !== 0) return;
    pointers.set(e.pointerId, position(e));
    start = gesture();
    dragged = pointers.size > 1;
    canvas.setPointerCapture(e.pointerId);
    tip.hidden = true;
  };
  canvas.onpointermove = e => {
    const {x, y} = position(e);
    if (!pointers.has(e.pointerId)) {
      if (!heat.checked || e.pointerType !== "mouse") return;
      const point = nearest(x, y);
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
      const box = provinceBoxes.find(b => Math.abs(b.x - x) <= 33 && Math.abs(b.y - y) <= 18), point = box ? null : nearest(x, y);
      if (box) select(box.group);
      else if (point) explore(point);
    }
    if (!pointers.size && dragged) redraw();
  };
  canvas.onpointercancel = e => { pointers.delete(e.pointerId); redraw(); };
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
  loadDetail().then(async extra => {
    if (disposed || !extra) return;
    const pause = slices(soon, () => !disposed);
    for (const name of ["ranges", "urban", "rivers", "roads", "highways"]) await outlines(extra[name], name === "ranges" || name === "urban", pause);
    if (!disposed) { detail = extra; redraw(); }
  });
  modal.addEventListener("close", () => {
    disposed = true;
    stopStreets();
    observer.disconnect();
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    expand(false);
    modal.oncancel = null;
    $("mapSummary").hidden = true;
    for (const id of ["mapJobs","mapEmployers","mapBack","mapExpand","zoomIn","zoomOut","mapFit"]) $(id).onclick = null;
    find.oninput = heat.onchange = unsure.onchange = null;
    canvas.onpointerdown = canvas.onpointermove = canvas.onpointerup = canvas.onpointercancel = canvas.onpointerleave = null;
    canvas.onkeydown = canvas.onwheel = canvas.ondblclick = null;
    ground.width = ground.height = 0;
    surface.width = surface.height = 0;
    markers.replaceChildren();
    list.replaceChildren();
  }, {once: true});
}
