// Draws the hiring map away from the page (a worker), so that dragging and zooming never wait for it: ui/map.js says what to
// draw (planned there), this sends the picture back. With streets it answers twice: first with what is at hand, then in full.
// The only information leaving this worker is the public tile path.
// Tiles are decoded once; their paths are kept in the same Lambert coordinates as the local hiring data.
import {PbfReader, VectorTile} from "./vector-tile.js";
import {project, streetTiles} from "./map.js";
import {picture} from "./mapart.js";

const source = "https://tiles.openfreemap.org/planet";
const cache = new Map(), pending = new Map();
let template, current;
async function download(url) {
  const response = await fetch(url, {credentials:"omit", referrerPolicy:"no-referrer", redirect:"error",
    signal: AbortSignal.timeout(12000)});
  if (!response.ok) throw Error("Tile service unavailable");
  return response;
}
async function catalogue() {
  const {tiles} = await (await download(source)).json();
  // Only accept the provider's versioned planet paths. No remote scripts, styles or redirects.
  if (!/^https:\/\/tiles\.openfreemap\.org\/planet\/[\w-]+\/\{z\}\/\{x\}\/\{y\}\.pbf$/.test(tiles[0])) {
    throw Error("Unknown tile path");
  }
  return tiles[0].split("{z}")[0];
}

function category(layer, p, z) {
  const kind = p.class;
  switch (layer) {
    case "water": return "water";
    case "waterway": return kind === "river" || z >= 12 ? "stream" : null;
    case "park": return "green";
    case "landcover":
      if (["wood","forest"].includes(kind)) return "forest";
      if (["grass","wetland","meadow","scrub"].includes(kind)) return "green";
      if (kind === "sand") return "sand";
      break;
    case "landuse":
      if (["park","recreation_ground","cemetery","pitch","grass","golf_course"].includes(kind)) return "green";
      if (["residential","commercial","retail"].includes(kind)) return "urban";
      if (["industrial","railway"].includes(kind)) return "industry";
      if (["college","university","school","hospital"].includes(kind)) return "campus";
      break;
    case "building": return "building";
    case "aeroway": return kind === "runway" ? "runway" : null;
    case "boundary": return p.admin_level <= 4 ? "border" : null;
    case "transportation":
      if (["motorway","trunk"].includes(kind)) return "highway";
      if (["primary","secondary","tertiary"].includes(kind)) return "avenue";
      if (kind === "rail" || kind === "transit") return "rail";
      if (kind === "path" || kind === "track") return z >= 13 ? "path" : null;
      if (kind === "minor" || (kind === "service" && z >= 13)) return "street";
  }
}

function decode(buffer, z, col, row) {
  const {layers} = new VectorTile(new PbfReader(new Uint8Array(buffer)));
  const paths = {}, labels = [], n = 2 ** z;
  function position(x, y) {
    const lat = Math.atan(Math.sinh(Math.PI * (1 - 2 * (row + y) / n))) * 180 / Math.PI;
    return project(lat, (col + x) * 360 / n - 180);
  }
  // Sample the tile perimeter to follow curved meridians and parallels.
  const clip = new Path2D();
  for (let i = 0; i < 32; i++) {
    const t = (i % 8) / 8;
    const p = i < 8 ? position(t,0) : i < 16 ? position(1,t) : i < 24 ? position(1-t,1) : position(0,1-t);
    clip.lineTo(p.x,p.y);
  }
  clip.closePath();
  for (const name of ["landuse","park","landcover","water","waterway","building","boundary","aeroway",
    "transportation","place","transportation_name","water_name","poi","park_name"]) {
    const layer = layers[name];
    if (!layer) continue;
    for (let i = 0; i < layer.length; i++) {
      const f = layer.feature(i), props = f.properties;
      const at = p => position(p.x / f.extent, p.y / f.extent);
      const text = props.name || props["name:en"];
      if (name === "place" || name === "poi" || name.endsWith("_name")) {
        if (!text || typeof text !== "string" || text.length > 40) continue;
        if (name === "poi" && (z < 12 || !["hospital","college","university","park","stadium","railway","airport","library"].includes(props.class))) continue;
        if (name === "place" && ["country","state","province","continent"].includes(props.class)) continue;
        const road = name === "transportation_name";
        const major = road && ["motorway","primary","secondary","trunk"].includes(props.class);
        if (road && !major && z < 12) continue;
        const lines = f.loadGeometry();
        if (!lines[0]?.length) continue;
        let point = at(lines[0][0]), angle = 0, span = Infinity;
        if (f.type === 2) {
          // Choose a long, nearly straight section and keep the road name upright.
          span = 0;
          for (const line of lines) {
            if (line.length < 2) continue;
            let a = at(line[0]), lastAngle;
            for (let j = 1; j < line.length; j++) {
              const b = at(line[j]), prev = at(line[j-1]);
              const heading = Math.atan2(b.y-prev.y,b.x-prev.x);
              if (Math.abs(heading-lastAngle) > .24) a = prev;
              lastAngle = heading;
              const d = Math.hypot(b.x-a.x,b.y-a.y);
              if (d <= span) continue;
              span = d;
              angle = Math.atan2(b.y-a.y,b.x-a.x);
              if (Math.abs(angle) > Math.PI/2) angle -= Math.sign(angle)*Math.PI;
              point = {x:(a.x+b.x)/2,y:(a.y+b.y)/2};
            }
          }
        }
        const type = name === "place" ? "place" : road ? "road" : name === "water_name" ? "water" : "landmark";
        const rank = type === "place" ? Number(props.rank || 8) : major ? 16 : road ? 32 : 22;
        labels.push({...point, text, type, rank, angle, span});
        continue;
      }
      const key = category(name,props,z);
      if (!key || f.type < 2) continue;
      const path = paths[key] ??= new Path2D();
      for (const line of f.loadGeometry()) {
        for (let j=0; j<line.length; j++) {
          const p = at(line[j]);
          if (!j) path.moveTo(p.x,p.y);
          else path.lineTo(p.x,p.y);
        }
        if (f.type === 3) path.closePath();
      }
    }
  }
  return {paths, clip, labels};
}

// The tiles of a view, without names: {canvas, view, names}.
function render(view, tiles) {
  const {w,h,scale,cx,cy,ratio,dark} = view;
  const image = canvas(Math.round(w*ratio),Math.round(h*ratio));
  const ctx = image.getContext("2d",{alpha:false});
  const colour = (light,night) => dark ? night : light;
  ctx.fillStyle = colour("#f6f5ef","#1c2c36");
  ctx.fillRect(0,0,image.width,image.height);
  ctx.scale(ratio,ratio);
  ctx.translate(w/2-cx*scale,h/2-cy*scale);
  ctx.scale(scale,scale);
  ctx.lineJoin = ctx.lineCap = "round";
  const weights = Math.min(2.7,Math.max(.65,Math.pow(scale/60,.32)));
  const water = colour("#a2d6e6","#10212e");
  const labels = [];
  for (const {paths,clip,labels:names} of tiles) {
    ctx.save();
    ctx.clip(clip);
    function fill(key, paint) {
      if (!paths[key]) return;
      ctx.fillStyle = paint;
      ctx.fill(paths[key]);
    }
    function line(key, paint, width, dash=[]) {
      if (!paths[key]) return;
      ctx.strokeStyle = paint;
      ctx.lineWidth = width/scale;
      ctx.setLineDash(dash.map(d=>d/scale));
      ctx.stroke(paths[key]);
    }
    fill("urban",colour("#eaeae5","#263844"));
    fill("industry",colour("#dfdfe3","#35404e"));
    fill("campus",colour("#f2e3cd","#483d35"));
    fill("green",colour("#d1e8c9","#233f39"));
    fill("forest",colour("#b8ddbe","#184239"));
    fill("sand",colour("#f5e4b8","#514735"));
    fill("water",water);
    line("stream",water,1.5*weights);
    line("runway",colour("#c1c6c7","#566570"),5*weights);
    fill("building",colour("#d6d4ce","#40515b"));
    line("building",colour("#c3c0b9","#50616b"),.55);
    line("path",colour("#b8a68c","#968978"),1,[3,3]);
    line("rail",colour("#aab1b4","#677781"),1.2,[5,2]);
    const edges = colour("#cfcfc7","#17242e");
    line("street",edges,1.6*weights);
    line("avenue",edges,3.3*weights);
    line("highway",colour("#d8ac6f","#82684f"),4.4*weights);
    line("street",colour("#fff","#526370"),1.15*weights);
    line("avenue",colour("#fffdf6","#728495"),2.45*weights);
    line("highway",colour("#ffda92","#bd996a"),3.3*weights);
    line("border",colour("#828ba0","#a594aa"),1.35,[5,4]);
    ctx.restore();
    for (const label of names) {
      if (Math.abs(label.x-cx)*scale < w/2 && Math.abs(label.y-cy)*scale < h/2 &&
          label.span*scale > label.text.length*5) labels.push(label);
    }
  }
  labels.sort((a,b)=>a.rank-b.rank || b.span-a.span);
  return {image,view,names:labels.slice(0,1800)};
}

async function tile(key) {
  if (cache.has(key)) {
    const data = cache.get(key);
    cache.delete(key);
    cache.set(key,data);
    return data;
  }
  if (!pending.has(key)) {
    const task = download(template + key + ".pbf").then(r=>r.arrayBuffer()).then(buffer=>{
      const data = decode(buffer,...key.split('/').map(Number));
      cache.set(key,data);
      if (cache.size > 32) cache.delete(cache.keys().next().value);
      return data;
    }).finally(()=>pending.delete(key));
    pending.set(key,task);
  }
  return pending.get(key);
}

const canvas = (w, h) => new OffscreenCanvas(w, h);
const here = name => new URL(name, import.meta.url);
const file = async (name, waits=[]) => {
  try {
    const response = await fetch(here(name));
    if (!response.ok) throw Error(response.status);
    return await response.json();
  } catch (e) {
    if (!waits.length) throw e;
    await new Promise(done => setTimeout(done,waits[0]));
    return file(name,waits.slice(1));
  }
};
const land = {project};
const ready = Promise.all([
  file("canada.json",[800,2500]).then(shapes => { land.shapes = shapes; }),
  // the names look the same as on the page; without the font they are drawn in another one
  new FontFace("dm-sans",`url(${here("dm-sans.woff2")})`,{weight:"100 900"}).load().then(font => self.fonts.add(font)).catch(()=>{})
]);
ready.catch(()=>{});                               // told when a picture is asked for
let held, extra;

function send(view, streets, full=false) {
  const image = canvas(Math.round(view.w*view.ratio),Math.round(view.h*view.ratio));
  picture(image.getContext("2d",{alpha:false}),view,land,streets,canvas);
  const bitmap = image.transferToImageBitmap();
  self.postMessage({id:view.id,bitmap,full},[bitmap]);
}
// What was drawn in full before, held in place under the new pins until sharper tiles arrive.
function before(view) {
  if (!held || held.view.dark !== view.dark || view.scale < 1.1) return;
  const {image,view:was} = held, factor = view.scale/was.scale;
  if (factor <= .45 || factor >= 4) return;
  const dx = (was.cx-view.cx)*view.scale, dy = (was.cy-view.cy)*view.scale;
  return {draw: ctx => ctx.drawImage(image,dx+(view.w-was.w*factor)/2,dy+(view.h-was.h*factor)/2,was.w*factor,was.h*factor)};
}
function streets(view, tiles) {
  held = render(view,tiles);
  send(view,{names:held.names,draw:ctx => ctx.drawImage(held.image,0,0,view.w,view.h)},true);
}

self.onmessage = async ({data:view}) => {
  current = view.id;
  try { await ready; } catch { self.postMessage({id:view.id,unable:true}); return; }
  if (current !== view.id) return;
  try {
    // While a finger is still moving the map (`quick`), new streets would come too late.
    const keys = view.quick ? [] : streetTiles(view);
    if (keys.length && keys.every(key => cache.has(key))) return streets(view,await Promise.all(keys.map(tile)));
    send(view,before(view));
    // Mountains, rivers and roads come after the first picture.
    extra ??= file("map-detail.json").then(detail => { land.detail = detail; },() => { extra = null; });
    if (!land.detail) extra?.then(() => { if (current === view.id && land.detail && !(held?.view.id === view.id)) send(view,before(view)); });
    if (!keys.length) return;
    try {
      template ??= await catalogue();
      const tiles = [];
      // Limit downloads and stop scheduling stale work immediately after a camera change.
      async function next() {
        while (current === view.id && keys.length) tiles.push(await tile(keys.shift()));
      }
      await Promise.all(Array.from({length:4}, next));
      if (current !== view.id) return;
      if (!tiles.some(t=>Object.keys(t.paths).length)) throw Error("No street detail");
      streets(view,tiles);
    } catch {
      if (current === view.id) self.postMessage({id:view.id,failed:true});
    }
  } catch { self.postMessage({id:view.id,unable:true}); }
};
