// Lazy-loaded Canadian hiring map. Both layers use the same projection and the same town groups.
// Lambert azimuthal equal-area, centred on Canada. Positions and distances here are in km.
function project(lat, lon) {
  const rad = Math.PI / 180, phi = lat * rad, delta = (lon + 96) * rad;
  const s = Math.sin(55 * rad), c = Math.cos(55 * rad);
  const a = Math.sin(phi), b = Math.cos(phi) * Math.cos(delta);
  const k = 6371 * Math.sqrt(2 / (1 + s * a + c * b));
  return {x: k * Math.cos(phi) * Math.sin(delta), y: k * (s * b - c * a)};
}

// One job can appear in many towns, but only once in each. Match Job Lens's grouping by employer name.
export async function locations(jobs, filter, coords, employerOf, soon, active) {
  const byTown = new Map();
  let mapped = 0, until = performance.now() + 8;
  for (const job of jobs) {
    if (performance.now() >= until) {
      await new Promise(soon);
      if (!active()) return;
      until = performance.now() + 8;
    }
    let included = false;
    for (const key of job._cities) {
      if (!coords[key]) continue;
      if (filter.nearby ? !(filter.nearby.map.get(key) <= filter.nearby.km)
          : filter.place ? filter.place !== key : filter.province && !key.startsWith(filter.province + "|")) continue;
      let town = byTown.get(key);
      if (!town) {
        const label = key.slice(3) + ", " + key.slice(0, 2);
        town = {...project(...coords[key]), label, jobs: [], employers: new Map()};
        byTown.set(key, town);
      }
      if (town.jobs.at(-1) === job) continue;
      town.jobs.push(job);
      const name = employerOf(job);
      if (!town.employers.has(name)) town.employers.set(name, []);
      town.employers.get(name).push(job);
      included = true;
    }
    if (included) mapped++;
  }
  return {towns: [...byTown.values()], mapped};
}

// ui/canada.json contains outer rings (alternating longitude, latitude rounded to .001°)
// from Natural Earth 1:50m Admin 1 and Lakes. Keep the projected paths between visits.
const paths = new WeakMap();
function outline(rings) {
  if (!paths.has(rings)) {
    const path = new Path2D();
    for (const ring of rings) {
      for (let i = 0; i < ring.length; i += 2) {
        const {x, y} = project(ring[i + 1], ring[i]);
        if (i) path.lineTo(x, y); else path.moveTo(x, y);
      }
      path.closePath();
    }
    paths.set(rings, path);
  }
  return paths.get(rings);
}

// Sum a smooth, distance-weighted contribution from every town on a coarse grid. Log colour
// scaling keeps smaller communities visible next to much larger urban centres.
const colours = [[33,138,181], [34,185,152], [255,218,88], [252,128,53], [204,34,66]];
function density(ctx, layer, points, width, height) {
  const step = 3, w = layer.width = Math.ceil(width / step), h = layer.height = Math.ceil(height / step);
  const grid = new Float32Array(w * h);
  let peak = 1;
  for (const {px, py, count} of points) {
    const x = px / step, y = py / step, r = Math.min(9, Math.max(5, width / 80));
    for (let j = Math.max(0, Math.ceil(y - r)); j <= Math.min(h - 1, y + r); j++) {
      for (let i = Math.max(0, Math.ceil(x - r)); i <= Math.min(w - 1, x + r); i++) {
        const d = 1 - ((i - x) ** 2 + (j - y) ** 2) / (r * r);
        if (d > 0) peak = Math.max(peak, grid[j * w + i] += count * d ** 3);
      }
    }
  }
  const surface = layer.getContext("2d"), img = surface.createImageData(w, h);
  const scale = 4 / Math.log1p(peak);
  grid.forEach((value, i) => {
    if (!value) return;
    const t = Math.log1p(value) * scale, index = Math.min(3, Math.floor(t)), mix = t - index;
    for (let k = 0; k < 3; k++) img.data[i * 4 + k] = colours[index][k] * (1 - mix) + colours[index + 1][k] * mix;
    img.data[i * 4 + 3] = 230 * Math.min(1, value * 1.2, .55 + t);
  });
  surface.putImageData(img, 0, 0);
  ctx.drawImage(layer, -step / 2, -step / 2, w * step, h * step);
}

const provinces = [
  ["BC",54,-125], ["AB",56,-115], ["SK",55,-106], ["MB",55,-98], ["ON",51,-86],
  ["QC",52,-71], ["NL",54,-61], ["NB",46.7,-66.5], ["NS",45,-62.7], ["PE",46.4,-63.3],
  ["YT",64,-136], ["NT",64,-118], ["NU",65,-96]
];

export function showMap({$, el, plain, number, employerOf, places, shapes, total}) {
  const {towns, mapped} = places, modal = $("jobMap"), canvas = $("mapCanvas"), ctx = canvas.getContext("2d");
  const layer = document.createElement("canvas"), tip = $("mapTip"), heat = $("mapHeat");
  const find = $("mapSearch"), list = $("mapList"), back = $("mapBack");
  let companies = $("mapEmployers").getAttribute("aria-pressed") === "true";
  let selected, company, width, height, scale, cx, cy, frame, visible = [], labels = [];
  const unit = (n, word) => number(n) + " " + word + (n === 1 ? "" : "s");
  const countText = n => unit(n, companies ? "employer" : "job");
  const labelOf = t => t.label + " · " + countText(t.count);
  const gap = total - mapped;
  $("mapOmitted").textContent = gap ? unit(gap, "job") + " without a confirmed town in this area." : "";
  find.value = "";
  tip.hidden = true;

  function select(town, name = null) {
    selected = town;
    company = name;
    if (town) {
      cx = town.x;
      cy = town.y;
      scale = Math.max(scale, Math.min(width, height) / 125);
    } else fit();
    results();
    (town ? $("mapTown") : $("mapTitle")).focus({preventScroll: true});
    redraw();
  }
  function results() {
    const query = plain(find.value.trim());
    find.hidden = !!selected;
    $("mapDetail").hidden = !selected;
    back.setAttribute("aria-label", company ? "Back to employers" : "Back to towns");
    $("mapTown").textContent = company || selected?.label || "";
    let items, row;
    if (!selected) {
      items = query ? towns.filter(t => plain(t.label).includes(query)) : towns;
      $("mapCount").textContent = unit(items.length, "town") + " · " + (companies ? "Employers" : "Job postings");
      row = t => el("button", {onclick: () => select(t), "aria-label": labelOf(t)},
        t.label, el("b", null, number(t.count)));
    } else if (companies && !company) {
      items = [...selected.employers].sort(([a], [b]) => a.localeCompare(b));
      $("mapCount").textContent = countText(items.length) + " · " + unit(selected.jobs.length, "job");
      row = ([name, jobs]) => el("button", {onclick: () => select(selected, name)}, name, el("b", null, unit(jobs.length, "job")));
    } else {
      items = company ? selected.employers.get(company) : selected.jobs;
      $("mapCount").textContent = (company ? selected.label + " · " : "") + unit(items.length, "job");
      row = j => el("a", {href: "#/job/" + encodeURIComponent(j.key), onclick: () => modal.close()},
        j.title, el("small", null, employerOf(j)));
    }
    list.replaceChildren();
    list.scrollTop = 0;
    let start = 0;
    function more() {
      const first = start;
      start += 50;
      list.append(...items.slice(first, start).map(row));
      if (start < items.length) list.append(el("button", {onclick: e => { e.currentTarget.remove(); more(); }}, "Show more"));
      if (first) list.children[first].focus();
    }
    more();
  }
  function category(employers) {
    companies = employers;
    company = null;
    $("mapJobs").setAttribute("aria-pressed", String(!companies));
    $("mapEmployers").setAttribute("aria-pressed", String(companies));
    for (const t of towns) t.count = companies ? t.employers.size : t.jobs.length;
    towns.sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));
    results();
    redraw();
  }
  $("mapJobs").onclick = () => category(false);
  $("mapEmployers").onclick = () => category(true);
  back.onclick = () => select(company ? selected : null);
  find.oninput = results;
  heat.onchange = redraw;

  const minX = Math.min(...towns.map(t => t.x)), maxX = Math.max(...towns.map(t => t.x));
  const minY = Math.min(...towns.map(t => t.y)), maxY = Math.max(...towns.map(t => t.y));
  function fit() {
    cx = (minX + maxX) / 2;
    cy = (minY + maxY) / 2;
    scale = Math.min((width - 64) / Math.max(125, maxX - minX), (height - 64) / Math.max(125, maxY - minY));
    redraw();
  }
  function redraw() {
    tip.hidden = true;
    if (!frame) frame = requestAnimationFrame(paint);
  }
  function paint() {
    frame = null;
    const dark = document.documentElement.classList.contains("dark");
    const water = dark ? "#163942" : "#cce6ec", land = dark ? "#304b43" : "#f5f5e9";
    const ratio = Math.min(devicePixelRatio, 2);
    const x = v => (v - cx) * scale + width / 2, y = v => (v - cy) * scale + height / 2;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    ctx.scale(ratio, ratio);
    ctx.fillStyle = water;
    ctx.fillRect(0, 0, width, height);
    ctx.save();
    ctx.translate(x(0), y(0));
    ctx.scale(scale, scale);
    ctx.lineWidth = .9 / scale;
    ctx.lineJoin = "round";
    ctx.fillStyle = dark ? "#223836" : "#dee6de";
    ctx.fill(outline(shapes.neighbours));
    ctx.fillStyle = land;
    ctx.fill(outline(shapes.canada));
    ctx.strokeStyle = dark ? "#749186" : "#96afa6";
    ctx.stroke(outline(shapes.canada));
    ctx.fillStyle = water;
    ctx.fill(outline(shapes.lakes));
    ctx.restore();
    ctx.font = "600 12px dm-sans, sans-serif";
    ctx.textAlign = "center";
    ctx.fillStyle = dark ? "#bed5cd" : "#526f68";
    for (const [name, lat, lon] of provinces) {
      if (scale < .35 && ["NS","NB","PE"].includes(name)) continue;
      const p = project(lat, lon);
      ctx.fillText(name, x(p.x), y(p.y));
    }
    const size = Math.min(1, .33 + scale * 1.8);
    visible = towns.filter(t => {
      t.px = x(t.x);
      t.py = y(t.y);
      t.radius = (3 + Math.log1p(t.count) * 1.25) * size;
      return t.px > -32 && t.py > -32 && t.px < width + 32 && t.py < height + 32;
    });
    $("mapScale").hidden = !heat.checked;
    if (heat.checked) density(ctx, layer, visible, width, height);
    function dot(t, r, fill, stroke, line) {
      ctx.beginPath();
      ctx.arc(t.px, t.py, r, 0, 2 * Math.PI);
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.lineWidth = line;
      ctx.strokeStyle = stroke;
      ctx.stroke();
    }
    if (!heat.checked) {
      for (let i = visible.length - 1; i >= 0; i--) {
        const t = visible[i];
        dot(t, t.radius, companies ? (dark ? "#9aaaff" : "#4655a2") : (dark ? "#69d9b4" : "#08715e"),
          dark ? "#183b36" : "#fff", 1.3 * size);
      }
    }
    if (selected) dot(selected, selected.radius + 2, "#faae49", dark ? "#fff" : "#1b302e", 2.5);
    // Label the busiest visible towns first. Keep room for other labels and the zoom controls.
    labels = [];
    const boxes = [[width - 62, 0, width, 154]];
    if (heat.checked) boxes.push([0, height - 50, 190, height]);
    ctx.font = "bold 13px dm-sans, sans-serif";
    ctx.lineJoin = "round";
    ctx.lineWidth = 3.5;
    ctx.strokeStyle = dark ? "#172929" : "#fffffa";
    ctx.fillStyle = dark ? "#fff" : "#153d36";
    for (const t of selected ? [selected, ...visible] : visible) {
      if (t.px < 0 || t.px > width || t.py < 0 || t.py > height) continue;
      const label = t.label.slice(0, -4) + " · " + number(t.count);
      const half = ctx.measureText(label).width / 2 + 5;
      const left = Math.max(half, Math.min(width - half, t.px));
      const top = t.py < 36 ? t.py + t.radius + 20 : t.py - t.radius - 7;
      if (boxes.some(([a,b,c,d]) => left + half > a && left - half < c && top + 6 > b && top - 16 < d)) continue;
      labels.push({town: t, left, top, half});
      boxes.push([left - half - 5, top - 24, left + half + 5, top + 14]);
      ctx.strokeText(label, left, top);
      ctx.fillText(label, left, top);
      if (labels.length >= Math.max(4, width * height / 47000)) break;
    }
  }

  function zoom(factor, x = width / 2, y = height / 2) {
    const next = Math.min(100, Math.max(width / 9000, scale * factor));
    cx += (x - width / 2) * (1 / scale - 1 / next);
    cy += (y - height / 2) * (1 / scale - 1 / next);
    scale = next;
    redraw();
  }
  function pan(dx, dy) {
    cx -= dx / scale;
    cy -= dy / scale;
    redraw();
  }
  $("zoomIn").onclick = () => zoom(2);
  $("zoomOut").onclick = () => zoom(.5);
  $("mapFit").onclick = () => { find.value = ""; select(null); };
  canvas.onwheel = e => {
    e.preventDefault();
    zoom(Math.exp(Math.max(-.7, Math.min(.7, -e.deltaY * .003))), e.offsetX, e.offsetY);
  };
  canvas.onkeydown = e => {
    const move = {ArrowLeft: [60,0], ArrowRight: [-60,0], ArrowUp: [0,60], ArrowDown: [0,-60]};
    if (move[e.key]) pan(...move[e.key]);
    else if (e.key === "+" || e.key === "=") zoom(2);
    else if (e.key === "-") zoom(.5);
    else return;
    e.preventDefault();
  };
  function nearest(x, y) {
    const label = labels.find(l => Math.abs(l.left - x) <= l.half && Math.abs(l.top - 5 - y) <= 9);
    if (label) return label.town;
    let best, distance = 17;
    for (const t of visible) {
      const d = Math.hypot(t.px - x, t.py - y);
      if (!heat.checked && d <= t.radius) return t;
      if (d < distance) { best = t; distance = d; }
    }
    return best;
  }
  const pointers = new Map();
  let dragged, start;
  const position = e => ({x: e.offsetX, y: e.offsetY});
  function gesture() {
    const [a, b = a] = pointers.values();
    return {x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, span: Math.hypot(a.x - b.x, a.y - b.y)};
  }
  canvas.onpointerdown = e => {
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, position(e));
    start = gesture();
    dragged = pointers.size > 1;
    tip.hidden = true;
  };
  canvas.onpointermove = e => {
    const {x, y} = position(e);
    if (!pointers.has(e.pointerId)) {
      if (e.pointerType !== "mouse") return;
      const t = nearest(x, y);
      canvas.style.cursor = t ? "pointer" : "grab";
      tip.hidden = !t;
      if (t) {
        tip.textContent = labelOf(t);
        tip.style.left = Math.max(4, Math.min(x + 10, width - tip.offsetWidth - 4)) + "px";
        tip.style.top = Math.max(4, y - tip.offsetHeight - 16) + "px";
      }
      return;
    }
    const before = gesture();
    pointers.set(e.pointerId, {x, y});
    const after = gesture();
    if (!dragged && Math.hypot(start.x - after.x, start.y - after.y) < 5) return;
    dragged = true;
    if (before.span && after.span) zoom(after.span / before.span, before.x, before.y);
    pan(after.x - before.x, after.y - before.y);
  };
  canvas.onpointerup = e => {
    if (pointers.delete(e.pointerId) && !dragged) {
      const t = nearest(e.offsetX, e.offsetY);
      if (t) select(t);
    }
  };
  canvas.onpointercancel = e => pointers.delete(e.pointerId);
  canvas.onpointerleave = () => { tip.hidden = true; };

  function size() {
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    if (!selected) fit(); else redraw();
  }
  const observer = new ResizeObserver(size);
  observer.observe(canvas);
  size();
  category(companies);
  modal.addEventListener("close", () => {
    observer.disconnect();
    cancelAnimationFrame(frame);
    // Release the previous search's town and employer lists while the map is closed.
    for (const id of ["mapJobs", "mapEmployers", "mapBack", "zoomIn", "zoomOut", "mapFit"]) $(id).onclick = null;
    find.oninput = heat.onchange = null;
    canvas.onpointerdown = canvas.onpointermove = canvas.onpointerup = canvas.onpointercancel = canvas.onpointerleave = null;
    canvas.onkeydown = canvas.onwheel = null;
    canvas.width = canvas.height = 0;
    list.replaceChildren();
  }, {once: true});
}
