// Draws the picture of the hiring map: the land, the heat field and the names. The pins on it are buttons (ui/map.js).
// ui/streets.js uses this away from the page, so that drawing never holds up a drag; ui/map.js only where a browser cannot do that.
// `project` (ui/map.js) is handed in, not imported: a browser that failed to load that file once never asks for the same address again.

// Paths are kept in map coordinates; whole features outside the view are skipped.
const paths = new WeakMap();
function feature(line, closed, project) {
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
function features(lines, closed, project) {
  if (!paths.has(lines)) paths.set(lines, lines.map(line => feature(line, closed, project)));
  return paths.get(lines);
}

// Natural Earth 1:50m Admin 1, lakes and rivers, 1:10m mountain ranges, roads and urban areas.
// Only the initial geography is required. Extra layers arrive after the map opens.
function basemap(ctx, {shapes, detail, project}, view) {
  const {cx, cy, scale, w, h, dark} = view, dx = w / (2 * scale), dy = h / (2 * scale);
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
    for (const f of features(lines, !!fill, project)) {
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
// `points`: x, y and count of each town, one after the other.
function density(ctx, points, width, height, canvas) {
  const step = 3, w = Math.ceil(width / step), h = Math.ceil(height / step), layer = canvas(w, h);
  const grid = new Float32Array(w * h);
  let peak = 1;
  const r = Math.min(15, Math.max(8, width / 85));
  for (let n = 0; n < points.length; n += 3) {
    const x = points[n] / step, y = points[n + 1] / step, count = points[n + 2];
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

// `view`: what ui/map.js planned. {cx, cy, scale, w, h, ratio, dark} is the piece of the map, `inner` the part of it on screen,
// `land`: {shapes, detail (may still be missing), project}. `boxes` what stands there already (pins, buttons), `texts` the names to try in order, `heat` the towns of the heat field.
// `streets`: {draw(ctx), names} from ui/streets.js, instead of the plain land or (without names) over it.
export function picture(ctx, view, land, streets, canvas) {
  const {cx, cy, scale, w, h, ratio, dark, heat, texts, inner: [left, top, right, bottom]} = view;
  const boxes = [...view.boxes], face = " dm-sans, sans-serif";
  const free = (x, y, a, b) => !boxes.some(([l, t, r, d]) => x + a > l && x - a < r && y + b > t && y - b < d);
  const reserve = (x, y, a, b) => boxes.push([x - a, y - b, x + a, y + b]);
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.lineJoin = "round";

  // Places for the names first: the counted towns come before the streets, though they are drawn above them.
  const placed = [];
  let budget = view.budget;
  for (const {text, x, ys, font, colour, counted} of texts) {
    if (counted && budget <= 0) break;
    ctx.font = font + face;
    const half = ctx.measureText(text).width / 2 + 4;
    const y = ys.find(y => free(x, y, half, 10) && !(x > left && x < w - left && (x - half < left || x + half > w - left)));
    if (y === undefined) continue;
    reserve(x, y, half + 4, 14);
    placed.push({text, x, y, font, colour});
    if (counted) budget--;
  }

  if (!streets?.names) basemap(ctx, land, view);
  if (streets) {
    ctx.save();
    streets.draw(ctx);
    ctx.restore();
  }
  if (streets?.names) {
    const used = new Set(view.used);
    let more = view.streetNames;
    for (const {x: mapX, y: mapY, type, text, angle, span} of streets.names) {
      if (used.has(text)) continue;
      const x = (mapX - cx) * scale + w / 2, y = (mapY - cy) * scale + h / 2, place = type === "place", road = type === "road";
      if (x < left || x > right || y < top || y > bottom) continue;
      const name = place && scale >= 12 ? text.toUpperCase() : text;
      ctx.font = (place ? "650 12px" : road ? "500 12px" : "italic 600 12px") + face;
      const half = ctx.measureText(name).width / 2 + 5;
      if (half * 2 > span * scale) continue;
      const a = Math.abs(Math.cos(angle)) * half + 8, b = Math.abs(Math.sin(angle)) * half + 11;
      if (x - a < left || x + a > right || y - b < top || y + b > bottom || !free(x, y, a, b)) continue;
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(angle);
      ctx.lineWidth = 3;
      ctx.strokeStyle = dark ? "#1c2c36dd" : "#fffffbea";
      ctx.fillStyle = dark ? (type === "water" ? "#9ddae9" : "#d9e5e8") :
        type === "water" ? "#30758e" : type === "landmark" ? "#43745a" : place ? "#485f63" : "#5e646e";
      ctx.strokeText(name, 0, 0);
      ctx.fillText(name, 0, 0);
      ctx.restore();
      used.add(text);
      reserve(x, y, a + 6, b + 4);
      if (!--more) break;
    }
  }
  if (heat) density(ctx, heat, w, h, canvas);
  ctx.lineWidth = 3.5;
  ctx.strokeStyle = dark ? "#193339" : "#fffffa";
  for (const {text, x, y, font, colour} of placed) {
    ctx.font = font + face;
    ctx.fillStyle = colour;
    ctx.strokeText(text, x, y);
    ctx.fillText(text, x, y);
  }
}
