// The living sky and lake behind the glass look (ui/glass.css): drifting cloud wisps, a breathing sun and slow sunbeams
// by day; aurora curtains, twinkling stars and the odd shooting star by night; the sun or moon glittering on the water
// either way.
// Built to cost the page almost nothing. Every piece is drawn once and then only moved, turned or faded (glass.css,
// "The sky's motion"), which the graphics chip does by itself, at the screen's own pace and without the page's help; so
// the sky stays smooth while the board is busy, and the board stays smooth under it. The one thing drawn again and again
// is the aurora: a picture 1/6 of the size, 10 times a second, which holds still while the page is being scrolled.
// Reduced motion shows the same scene, still. A computer too slow for even this gets a still sky and plain glass (pace).
(() => {
  "use strict";
  const root = document.documentElement;
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const SVG = "http://www.w3.org/2000/svg";
  const make = (tag, cls, parent) => {
    const e = document.createElement(tag);
    e.className = cls;
    parent?.append(e);
    return e;
  };
  const scene = make("div", "sky");
  scene.setAttribute("aria-hidden", "true");
  const air = make("div", "sky-air", scene), lake = make("div", "sky-lake", scene);
  document.body.prepend(scene);

  const LAKE = 150;                                       // how much of the lake moves, in px (glass.css has the same)
  let W = 0, sea = 0, dark = false, sharp = 1, orbSpot = { x: 0, y: 0, r: 26 };
  let orb = null, beams = null, path = null;
  const rnd = (a, b) => a + Math.random() * (b - a);
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(v, hi));

  // The sun or moon sits in the widest patch of open sky, whatever the size or shape of the window: beside
  // "Find your future." when the headline leaves room, in the empty sky at the sides of a wide screen (where its
  // glitter path falls on the lake beside the job list), or else glowing through the frosted header in its emptiest
  // gap. Measured from the page itself (as laid out at the top of the page, since the sky is fixed), so it is never
  // stuck behind the search bar or the job list, and it moves whenever the layout does.
  const box = (e) => { if (typeof e === "string") e = document.querySelector(e); const r = e && e.getBoundingClientRect();
    return r && r.width && r.height ? { l: r.left, r: r.right, t: r.top + scrollY, b: r.bottom + scrollY } : null; };
  function inHeader(base) {
    const head = box(".top");
    const parts = [".brand", ".top nav", ".tools"].map(box).filter(Boolean).sort((a, b) => a.l - b.l);
    let best = null;
    for (const a of parts) for (const b of parts) {
      if (a === b || b.l < a.r || a.b <= b.t || b.b <= a.t) continue;   // b must be to the right of a, on the same row
      if (parts.some(c => c !== a && c !== b && c.l >= a.r && c.r <= b.l && c.t < a.b && c.b > a.t)) continue;
      const gap = b.l - a.r;
      if (!best || gap > best.gap) best = { gap, x: (a.r + b.l) / 2, y: (Math.max(a.t, b.t) + Math.min(a.b, b.b)) / 2 };
    }
    const nav = box(".top nav"), brand = box(".brand");
    const stacked = nav && brand && nav.t >= brand.b - 2;          // a phone's header: the tabs on a row of their own
    if (best && best.gap > 40 && !stacked) return { x: best.x, y: best.y, r: Math.max(16, Math.min(base, best.gap * .4)) };
    // on a phone, rising from under the header's bottom edge into the gap above the headline
    return { x: W * .8, y: head ? head.b + 2 : Math.max(base * 1.4, sea * .14), r: base };
  }
  function place() {
    const base = Math.max(20, Math.min(W, 1500) * .034);
    const intro = box(".hero .intro"), h1 = document.querySelector(".hero h1");
    const head = box(".top"), card = box(".hero .pulse"), slab = box(".controls");
    const spots = [];
    if (intro && h1) {
      const range = document.createRange(); range.selectNodeContents(h1);
      const lines = [...range.getClientRects()].filter(q => q.width > 1);
      const top = head ? head.b : intro.t, floor = Math.min(slab ? slab.t : intro.b, sea - 10);
      if (lines.length) {
        const text = { r: Math.max(...lines.map(q => q.right)), b: Math.max(...lines.map(q => q.bottom)) + scrollY };
        const beside = card && card.t < text.b && card.l > text.r;   // the card stands to the right of the headline
        spots.push({ l: text.r, r: beside ? card.l : intro.r, t: top, b: beside ? floor : Math.min(card ? card.t : floor, floor) });
        if (beside) spots.push({ l: card.l, r: card.r, t: top, b: card.t });
      }
      const inner = Math.max(intro.r, head ? head.r : 0), outer = Math.min(intro.l, head ? head.l : W);
      spots.push({ l: inner + 6, r: W, t: 0, b: sea - 10 }, { l: 0, r: outer - 6, t: 0, b: sea - 10 });
    }
    let best = null, room = 0;
    for (const s of spots) {
      const fit = Math.min(s.r - s.l, s.b - s.t);
      if (fit > room) { room = fit; best = s; }
    }
    if (!best || room < 90) { orbSpot = inHeader(base); return; }
    const r = Math.max(16, Math.min(base * 1.25, room * .26));
    // in a tall strip at the side, hang it in the upper sky rather than the middle
    const y = best.b - best.t > (best.r - best.l) * 1.6 ? best.t + (best.b - best.t) * .3 : (best.t + best.b) / 2;
    orbSpot = { x: (best.l + best.r) / 2, y: Math.max(r * 1.3, y), r };
  }

  // ---------- the pieces ----------
  function picture(cls, parent, w, h, scale) {            // a canvas drawn once, at the size it is shown
    const c = make("canvas", cls, parent);
    c.width = Math.max(1, Math.round(w * scale)); c.height = Math.max(1, Math.round(h * scale));
    const x = c.getContext("2d");
    x.scale(scale, scale);
    return { c, x };
  }
  // Something that moves to and fro or drifts for ever: how long one pass takes, begun at a random point of it.
  // Nothing in the sky moves more than about a pixel in a 20th of a second, so in Chrome and Edge every piece takes its steps on the
  // same 20 beats a second and the graphics chip rests in between. (Safari would hand stepped motion back to the page,
  // so there, as in Firefox, it glides.) `parts`: how many stretches the motion has in glass.css.
  const BEAT = .05, stepped = "userAgentData" in navigator;
  function going(e, ...moves) {
    const whole = moves.map(([s, parts]) => Math.max(1, Math.round(s / parts / BEAT)));     // beats in each stretch
    e.style.animationDuration = moves.map(([, parts], i) => (whole[i] * parts * BEAT).toFixed(2) + "s").join();
    e.style.animationDelay = moves.map(([, parts], i) => (-Math.floor(Math.random() * whole[i] * parts * 2) * BEAT).toFixed(2) + "s").join();
    if (stepped) e.style.animationTimingFunction = whole.map(n => `steps(${n})`).join();
  }

  function clouds() {
    const n = clamp(Math.round(W / 120), 6, 14);
    for (let i = 0; i < n; i++) {
      const k = rnd(.9, 2.4), e = make("i", "sky-wisp", air), art = document.createElementNS(SVG, "svg"), d = document.createElementNS(SVG, "path");
      art.setAttribute("viewBox", "0 -4 125 7"); art.setAttribute("width", 125 * k); art.setAttribute("height", 7 * k);
      d.setAttribute("d", "M0 0Q55 -6 125 0L27 2Z");
      art.append(d); e.append(art);
      e.style.top = `${(sea * rnd(.06, .8)).toFixed(1)}px`;
      going(e, [(W + 320) / rnd(5, 14), 1]);
    }
  }

  function sunbeams() {                                   // drawn small and scaled up, which also makes them soft
    const { c, x } = picture("sky-beams", air, 512, 512, 1);
    const g = x.createRadialGradient(256, 256, 0, 256, 256, 256);
    g.addColorStop(0, "rgba(255,243,222,.34)"); g.addColorStop(.35, "rgba(255,243,222,.11)"); g.addColorStop(1, "rgba(255,243,222,0)");
    x.fillStyle = g;
    for (let i = 0; i < 14; i++) {
      const a = i / 14 * Math.PI * 2, w = .05 + .035 * Math.sin(i * 2.3);
      x.beginPath(); x.moveTo(256, 256); x.arc(256, 256, 256, a - w, a + w); x.closePath(); x.fill();
    }
    going(c, [350, 1]);
    return c;
  }

  function stars() {                                      // most of them still, the brightest twinkling each in its own time
    const { x } = picture("sky-stars", air, W, sea, sharp);
    x.fillStyle = "#fff6d9";
    const all = Array.from({ length: Math.min(420, Math.round(W * sea / 4200)) }, () => (
      { x: rnd(0, W), y: sea * rnd(0, 1) ** 1.6, r: rnd(.4, 1.4), a: rnd(.35, 1) })).sort((a, b) => b.a * b.r - a.a * a.r);
    const bright = all.splice(0, clamp(Math.round(W / 64), 10, 26));
    for (const s of all) { x.globalAlpha = s.a * .72; x.beginPath(); x.arc(s.x, s.y, s.r, 0, 7); x.fill(); }
    for (const s of bright) {
      const e = make("i", "sky-star", air);
      e.style.left = `${s.x.toFixed(1)}px`; e.style.top = `${s.y.toFixed(1)}px`;
      e.style.width = e.style.height = `${(s.r * 2.2).toFixed(1)}px`;
      going(e, [rnd(1.4, 4.6), 4]);
    }
  }

  // The glitter on the water: a path under the sun or moon, in four pictures that fade in and out of step with each
  // other and go wherever it goes, and one of stray sparkles over the whole lake.
  function glitter() {
    const paint = (x, n, wide, strong) => {
      for (let i = 0; i < n; i++) {
        const at = rnd(0, wide), y = rnd(0, 1), w = rnd(8, 40) * (.4 + y), a = strong(at) * (dark ? .7 : 1);
        x.fillStyle = dark ? `rgba(255,248,228,${a})` : `rgba(255,250,234,${a})`;
        x.fillRect(at - w / 2, 4 + y ** 1.4 * (LAKE - 8), w, 1.5 + y * 1.5);
      }
    };
    const scale = Math.min(sharp, 1.5), far = Math.max(90, W * .16), wide = far * 2 + 40;
    const strays = picture("sky-strays", lake, W, LAKE, scale);
    paint(strays.x, W / 14, W, () => .12);
    going(strays.c, [5, 4]);
    path = make("div", "sky-path", lake);
    for (let i = 0; i < 4; i++) {
      const p = picture("sky-glint", path, wide, LAKE, scale);
      p.c.style.width = `${wide}px`; p.c.style.marginLeft = `${-wide / 2}px`;
      paint(p.x, wide / 36, wide, x => Math.max(0, 1 - Math.abs(x - wide / 2) / far) * .9 + .1);
      going(p.c, [rnd(1.3, 3.6), 4], [5, 4]);
    }
  }

  function shine() {                                      // puts the sun or moon, its beams and its glitter where it belongs
    const { x, y, r } = orbSpot, at = `translate3d(${x.toFixed(1)}px,${y.toFixed(1)}px,0)`;
    orb.style.setProperty("--r", `${r.toFixed(1)}px`);
    orb.style.transform = at;
    if (beams) beams.parentNode.style.transform = at;
    path.style.transform = `translate3d(${x.toFixed(1)}px,0,0)`;
  }

  function shootingStar() {
    clearTimeout(shootingStar.t);
    if (!dark) return;
    shootingStar.t = setTimeout(() => {
      shootingStar();
      if (!moving()) return;
      const e = make("i", "sky-shoot", air), turn = rnd(146, 160), far = 420;
      const from = `translate3d(${rnd(W * .15, W * .85).toFixed()}px,${rnd(10, sea * .35).toFixed()}px,0) rotate(${turn.toFixed(1)}deg)`;
      e.style.width = `${rnd(110, 200).toFixed()}px`;
      e.animate([{ transform: `${from} translateX(0)`, opacity: 0 }, { transform: `${from} translateX(${far / 2}px)`, opacity: 1 },
        { transform: `${from} translateX(${far}px)`, opacity: 0 }], { duration: 900 }).finished.catch(() => {}).finally(() => e.remove());
    }, rnd(6000, 13000));
  }

  // ---------- the aurora ----------
  // one soft vertical stroke per colour, stamped many times along each curtain
  const strip = (rgb) => {
    const c = document.createElement("canvas"); c.width = 1; c.height = 64;
    const x = c.getContext("2d"), g = x.createLinearGradient(0, 64, 0, 0);
    g.addColorStop(0, `rgba(${rgb},0)`); g.addColorStop(.08, `rgba(${rgb},.9)`);
    g.addColorStop(.35, `rgba(${rgb},.35)`); g.addColorStop(1, `rgba(${rgb},0)`);
    x.fillStyle = g; x.fillRect(0, 0, 1, 64); return c;
  };
  const aurora = { timer: 0, frame: 0, quiet: 0 };
  function northernLights() {
    const w = Math.ceil(W / 6), h = Math.ceil(sea / 6);
    aurora.curtains ||= [
      { s: strip("90,240,190"), base: .5, amp: 34, f: .0031, sp: .22, tall: 1, a: .8, ph: 0 },
      { s: strip("120,255,160"), base: .62, amp: 24, f: .0047, sp: -.16, tall: .75, a: .6, ph: 2 },
      { s: strip("160,120,250"), base: .38, amp: 40, f: .0024, sp: .12, tall: .8, a: .45, ph: 4 },
    ];
    aurora.glow = document.createElement("canvas"); aurora.glow.width = w + 8; aurora.glow.height = h;   // 4 over each side
    aurora.g = aurora.glow.getContext("2d");
    aurora.up = picture("sky-aurora", air, w, h, 1).x;    // the night sky with the curtains in it...
    aurora.down = picture("sky-aurora", lake, w, 25, 1).x; // ...and their reflection on the water
    const night = aurora.night = aurora.up.createLinearGradient(0, 0, 0, h);
    night.addColorStop(0, "#0a1a2b"); night.addColorStop(.45, "#183957"); night.addColorStop(1, "#5d7f95");
    const fade = aurora.fade = aurora.down.createLinearGradient(0, 0, 0, 25);
    fade.addColorStop(0, "#000"); fade.addColorStop(.5, "#000"); fade.addColorStop(1, "transparent");
  }
  function drawAurora(now) {
    const { g, glow, up, down } = aurora, t = now / 1000, q = 6, wide = glow.width, w = wide - 8, h = glow.height;
    g.globalCompositeOperation = "source-over"; g.globalAlpha = 1;
    g.clearRect(0, 0, wide, h);
    g.globalCompositeOperation = "lighter";
    for (const c of aurora.curtains) {
      for (let x = 0; x < wide; x += 2) {
        const px = (x - 4) * q;
        const y = (sea * c.base + Math.sin(px * c.f + t * c.sp + c.ph) * c.amp
          + Math.sin(px * c.f * 2.7 - t * c.sp * 1.6) * c.amp * .45) / q;
        const pulse = .5 + .5 * Math.sin(px * .006 + t * .5 + c.ph) * Math.sin(px * .0021 - t * .19);
        const tall = (90 + 230 * c.tall * (.4 + pulse)) / q;
        g.globalAlpha = c.a * (.35 + .65 * pulse);
        g.drawImage(c.s, x, y - tall, 4, tall);
      }
    }
    up.globalCompositeOperation = "source-over"; up.filter = "none";
    up.fillStyle = aurora.night; up.fillRect(0, 0, w, h);
    up.globalCompositeOperation = "screen"; up.filter = "blur(.9px)";
    up.drawImage(glow, -4, 0);
    down.globalCompositeOperation = "source-over";
    down.clearRect(0, 0, w, 25);
    down.save(); down.globalAlpha = .42; down.filter = "blur(1.2px)"; down.translate(0, 25); down.scale(1, -1);
    down.drawImage(glow, -4, 0, wide, 25);
    down.restore();
    down.globalCompositeOperation = "destination-in";     // fading out toward the shore
    down.fillStyle = aurora.fade; down.fillRect(0, 0, w, 25);
  }
  const moving = () => !still.matches && !document.hidden && !root.classList.contains("lite");
  function runAurora() {
    clearTimeout(aurora.timer); cancelAnimationFrame(aurora.frame);
    if (!dark || !moving()) return;
    aurora.timer = setTimeout(() => {
      // while a finger or wheel moves the page, and under an open dialog, the curtains hold still
      if (performance.now() < aurora.quiet || document.querySelector("dialog[open]")) return runAurora();
      aurora.frame = requestAnimationFrame(now => { drawAurora(now); runAurora(); });
    }, 80);
  }

  // ---------- putting the scene together ----------
  // Made again only when the sky's size or the theme changes. A phone's toolbar sliding in or out also fires "resize"
  // but leaves the sky's size alone, so nothing happens then.
  const size = () => { const r = scene.getBoundingClientRect(); return { w: Math.round(r.width) || innerWidth, h: Math.round(r.height) || 560 }; };
  function build() {
    const s = size();
    W = s.w; sea = Math.max(s.h - LAKE, 1); sharp = Math.min(devicePixelRatio || 1, 2);
    dark = root.classList.contains("dark");
    air.replaceChildren(); lake.replaceChildren();
    beams = null;
    if (dark) { northernLights(); drawAurora(performance.now()); stars(); }
    else beams = sunbeams();
    if (beams) make("div", "sky-turning", air).append(beams);
    clouds();
    orb = make("div", "sky-orb", air);
    going(make("i", "sky-halo", orb), [3.4, 4]); make("i", "sky-disc", orb);
    if (beams) { const R = Math.max(W, sea + LAKE) * .9; beams.style.width = beams.style.height = `${2 * R}px`; beams.style.margin = `${-R}px`; }
    glitter();
    place(); shine();
    shootingStar(); runAurora();
  }

  build();
  const resized = () => {
    clearTimeout(resized.t);
    resized.t = setTimeout(() => { const s = size(); if (s.w !== W || Math.abs(s.h - LAKE - sea) > 1) build(); }, 80);
  };
  addEventListener("resize", resized);
  // The headline, the "Canada at work" card (it arrives a moment after the page) and the fonts move the open patch of
  // sky; the sun or moon glides there.
  const moved = () => {
    clearTimeout(moved.t);
    moved.t = setTimeout(() => {
      const o = orbSpot;
      place();
      if (Math.abs(o.x - orbSpot.x) + Math.abs(o.y - orbSpot.y) + Math.abs(o.r - orbSpot.r) > .5) shine();
    }, 80);
  };
  if (window.ResizeObserver) {
    new ResizeObserver(resized).observe(scene);
    const watch = new ResizeObserver(moved);
    for (const sel of [".hero .intro", ".hero h1", ".top", ".controls"]) { const e = document.querySelector(sel); if (e) watch.observe(e); }
    const intro = document.querySelector(".hero .intro");
    if (intro) new MutationObserver(() => { const c = intro.querySelector(".pulse"); if (c) watch.observe(c); moved(); })
      .observe(intro, { childList: true });
  }
  if (document.fonts) document.fonts.ready.then(moved);
  addEventListener("scroll", () => { aurora.quiet = performance.now() + 180; }, { passive: true });
  document.addEventListener("visibilitychange", runAurora);
  still.addEventListener("change", runAurora);
  new MutationObserver(() => { if (dark !== root.classList.contains("dark")) { build(); pace(); } })
    .observe(root, { attributes: true, attributeFilter: ["class"] });

  // ---------- a slow computer ----------
  // A few seconds after the page is in, look at how fast it really draws. If two looks in a row find it under about 40
  // pictures a second, the sky holds still and the header's glass stops blurring (".lite" in glass.css) for the rest of
  // the visit, so that all the strength there is goes to scrolling and opening jobs. The helpers then never keep a tap
  // waiting either (critters.js).
  const lite = () => { root.classList.add("lite"); runAurora(); };
  const store = { get: () => { try { return sessionStorage.getItem("lite"); } catch { return null; } },
                  set: () => { try { sessionStorage.setItem("lite", "1"); } catch { /* storage off */ } } };
  function look(next) {                                   // the usual time between two pictures, over 45 of them
    const gaps = [];
    let last = 0;
    const f = t => {
      if (document.hidden) return next(0);
      if (last) gaps.push(t - last);
      last = t;
      gaps.length < 45 ? requestAnimationFrame(f) : next(gaps.sort((a, b) => a - b)[22]);
    };
    requestAnimationFrame(f);
  }
  function pace(looks = 0) {
    clearTimeout(pace.t);
    if (still.matches || root.classList.contains("lite")) return;
    pace.t = setTimeout(() => {
      if (document.hidden || document.querySelector(".boot")) return pace(looks);
      look(gap => {
        if (!gap) return pace(looks);                     // the tab was put away meanwhile: look again later
        if (gap <= 25) return;
        if (looks) { store.set(); lite(); } else pace(1);
      });
    }, looks ? 1500 : 3000);
  }
  if (store.get()) lite(); else pace();
})();
