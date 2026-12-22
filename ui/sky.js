// The living sky and lake behind the glass look (ui/glass.css): drifting cloud wisps, a breathing sun and slow sunbeams
// by day; aurora curtains, twinkling stars and the odd shooting star by night; the sun or moon glittering on the water
// either way. It draws at most 30 times a second, holds still while the page is being scrolled (so every frame of the
// scroll goes to the page), pauses when the tab is hidden or the sky is scrolled away, and draws one still frame for
// people who ask for reduced motion.
(() => {
  "use strict";
  const root = document.documentElement;
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const canvas = document.createElement("canvas");
  canvas.className = "sky";
  canvas.setAttribute("aria-hidden", "true");
  document.body.prepend(canvas);
  const ctx = canvas.getContext("2d");
  const glow = document.createElement("canvas"); // the aurora, drawn small and scaled up soft
  const gctx = glow.getContext("2d");

  let W = 0, H = 0, sea = 0, dark = false, scrolling = false, stars = [], wisps = [], glints = [], shoot = null, nextShoot = 0;
  let orbSpot = { x: 0, y: 0, r: 26 };
  const rnd = (a, b) => a + Math.random() * (b - a);
  const orbAt = () => orbSpot;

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

  // one soft vertical stroke per aurora colour, stamped many times along each curtain
  const strip = (rgb) => {
    const c = document.createElement("canvas"); c.width = 1; c.height = 64;
    const x = c.getContext("2d"), g = x.createLinearGradient(0, 64, 0, 0);
    g.addColorStop(0, `rgba(${rgb},0)`); g.addColorStop(.08, `rgba(${rgb},.9)`);
    g.addColorStop(.35, `rgba(${rgb},.35)`); g.addColorStop(1, `rgba(${rgb},0)`);
    x.fillStyle = g; x.fillRect(0, 0, 1, 64); return c;
  };
  const curtains = [
    { s: strip("90,240,190"), base: .5, amp: 34, f: .0031, sp: .22, tall: 1, a: .8, ph: 0 },
    { s: strip("120,255,160"), base: .62, amp: 24, f: .0047, sp: -.16, tall: .75, a: .6, ph: 2 },
    { s: strip("160,120,250"), base: .38, amp: 40, f: .0024, sp: .12, tall: .8, a: .45, ph: 4 },
  ];

  // The canvas's drawing is made at exactly the size it is shown, and redone whenever that size changes for any reason:
  // the window resized, snapped to half the screen, zoomed, a phone turned, or the stylesheet arriving after this script
  // first ran (which used to leave a 150px-tall drawing stretched over the whole sky, with an oval moon).
  const size = () => { const r = canvas.getBoundingClientRect(); return { w: Math.round(r.width) || innerWidth, h: Math.round(r.height) || 560 }; };
  function layout() {
    ({ w: W, h: H } = size()); sea = Math.max(H - 150, H * .6);
    const dpr = Math.min(devicePixelRatio || 1, 1.5);
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    glow.width = Math.ceil(W / 6); glow.height = Math.ceil(sea / 6);
    dark = root.classList.contains("dark");
    stars = Array.from({ length: Math.round(W * sea / 4200) }, () => ({
      x: rnd(0, W), y: sea * rnd(0, 1) ** 1.6, r: rnd(.4, 1.4), p: rnd(0, 6.3), v: rnd(.6, 2.2), a: rnd(.35, 1) }));
    wisps = Array.from({ length: 18 }, () => ({ x: rnd(-200, W), y: sea * rnd(.06, .8), k: rnd(.9, 2.4), v: rnd(5, 14) }));
    glints = Array.from({ length: Math.round(W / 9) }, () => ({ x: rnd(0, W), y: rnd(0, 1), w: rnd(8, 40), p: rnd(0, 6.3), v: rnd(.8, 2.4) }));
    place();
    frame(performance.now(), true);
  }

  function sky() {
    const g = ctx.createLinearGradient(0, 0, 0, sea);
    const [top, mid, low] = dark ? ["#0a1a2b", "#183957", "#5d7f95"] : ["#9fcbc5", "#c6e0dc", "#ffe2b4"];
    g.addColorStop(0, top); g.addColorStop(.45, mid); g.addColorStop(1, low);
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, sea);
    const w = ctx.createLinearGradient(0, sea, 0, H);
    w.addColorStop(0, dark ? "#e9b48e" : "#ffd59a"); w.addColorStop(.06, dark ? "#3c5c63" : "#a9d2c6");
    w.addColorStop(1, dark ? "#22423f" : "#4c928a");
    ctx.fillStyle = w; ctx.fillRect(0, sea, W, H - sea);
  }

  function aurora(t) {
    gctx.clearRect(0, 0, glow.width, glow.height);
    gctx.globalCompositeOperation = "lighter";
    const q = 6;
    for (const c of curtains) {
      for (let x = 0; x < glow.width; x++) {
        const px = x * q;
        const y = (sea * c.base + Math.sin(px * c.f + t * c.sp + c.ph) * c.amp
          + Math.sin(px * c.f * 2.7 - t * c.sp * 1.6) * c.amp * .45) / q;
        const pulse = .5 + .5 * Math.sin(px * .006 + t * .5 + c.ph) * Math.sin(px * .0021 - t * .19);
        const h = (90 + 230 * c.tall * (.4 + pulse)) / q;
        gctx.globalAlpha = c.a * (.35 + .65 * pulse);
        gctx.drawImage(c.s, x, y - h, 2, h);
      }
    }
    gctx.globalAlpha = 1; gctx.globalCompositeOperation = "source-over";
    ctx.save(); ctx.globalCompositeOperation = "screen"; ctx.filter = "blur(5px)";
    ctx.drawImage(glow, 0, 0, W, sea);
    ctx.globalAlpha = .35; ctx.filter = "blur(10px)";             // its reflection on the water
    ctx.translate(0, sea * 2); ctx.scale(1, -1);
    ctx.drawImage(glow, 0, sea - (H - sea), W, H - sea);
    ctx.restore();
  }

  function orb(t) {
    const { x, y, r } = orbAt(), breath = 1 + .045 * Math.sin(t * .9);
    const halo = dark ? "rgba(214,232,255," : "rgba(255,186,101,";
    for (const [k, a] of [[2.6 * breath, .1], [1.75 * breath, .16], [1.35, .2]]) {
      ctx.fillStyle = halo + a + ")"; ctx.beginPath(); ctx.arc(x, y, r * k, 0, 7); ctx.fill();
    }
    const g = ctx.createRadialGradient(x - r * .3, y - r * .3, r * .1, x, y, r);
    if (dark) { g.addColorStop(0, "#fffdf2"); g.addColorStop(1, "#f6eccb"); }
    else { g.addColorStop(0, "#ffd08c"); g.addColorStop(1, "#ffb25a"); }
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill();
  }

  function water(t) {
    const { x } = orbAt(), lake = H - sea;
    ctx.save(); ctx.globalCompositeOperation = "screen";
    for (const g of glints) {                       // the glitter path under the sun or moon, and a few stray sparkles
      const d = Math.abs(g.x - x) / (W * .16);
      const a = (Math.max(0, 1 - d) * .9 + .12) * (.5 + .5 * Math.sin(t * g.v + g.p));
      if (a < .05) continue;
      const y = sea + 4 + g.y ** 1.4 * (lake - 8), w = g.w * (.4 + g.y);
      ctx.fillStyle = dark ? `rgba(255,246,220,${a * .7})` : `rgba(255,248,226,${a})`;
      ctx.fillRect(g.x - w / 2 + Math.sin(t * .6 + g.p) * 6, y, w, 1.5 + g.y * 1.5);
    }
    ctx.restore();
  }

  function beams(t) {
    const { x, y } = orbAt(), R = Math.max(W, H) * .9;
    ctx.save(); ctx.beginPath(); ctx.rect(0, 0, W, sea); ctx.clip();
    ctx.translate(x, y); ctx.rotate(t * .018); ctx.globalCompositeOperation = "screen";
    const g = ctx.createRadialGradient(0, 0, 0, 0, 0, R);
    g.addColorStop(0, "rgba(255,236,200,.34)"); g.addColorStop(.35, "rgba(255,236,200,.1)"); g.addColorStop(1, "rgba(255,236,200,0)");
    ctx.fillStyle = g;
    for (let i = 0; i < 14; i++) {
      const a = i / 14 * Math.PI * 2, w = .05 + .035 * Math.sin(i * 2.3 + t * .35);
      ctx.beginPath(); ctx.moveTo(0, 0); ctx.arc(0, 0, R, a - w, a + w); ctx.closePath(); ctx.fill();
    }
    ctx.restore();
  }

  function cloudWisps(t) {
    ctx.fillStyle = dark ? "rgba(255,249,230,.08)" : "rgba(255,251,238,.7)";
    for (const w of wisps) {
      const x = ((w.x + t * w.v + 300) % (W + 600)) - 300, y = w.y, k = w.k;
      ctx.beginPath(); ctx.moveTo(x, y);
      ctx.quadraticCurveTo(x + 55 * k, y - 6 * k, x + 125 * k, y);
      ctx.lineTo(x + 27 * k, y + 2 * k); ctx.closePath(); ctx.fill();
    }
  }

  function night(t, now) {
    ctx.fillStyle = "#fff6d9";
    for (const s of stars) {
      ctx.globalAlpha = s.a * (.55 + .45 * Math.sin(t * s.v + s.p));
      ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, 7); ctx.fill();
    }
    ctx.globalAlpha = 1;
    if (!shoot && now > nextShoot && !still.matches) {
      shoot = { x: rnd(W * .15, W * .85), y: rnd(10, sea * .35), t0: now, ang: rnd(2.55, 2.8), len: rnd(110, 200) };
    }
    if (shoot) {
      const p = (now - shoot.t0) / 900;
      if (p >= 1) { shoot = null; nextShoot = now + rnd(6000, 13000); return; }
      const d = p * 420, hx = shoot.x + Math.cos(shoot.ang) * d, hy = shoot.y + Math.sin(shoot.ang) * d;
      const tx = hx - Math.cos(shoot.ang) * shoot.len, ty = hy - Math.sin(shoot.ang) * shoot.len;
      const g = ctx.createLinearGradient(hx, hy, tx, ty);
      g.addColorStop(0, `rgba(255,252,235,${Math.sin(p * Math.PI)})`); g.addColorStop(1, "rgba(255,252,235,0)");
      ctx.strokeStyle = g; ctx.lineWidth = 1.6; ctx.lineCap = "round";
      ctx.beginPath(); ctx.moveTo(hx, hy); ctx.lineTo(tx, ty); ctx.stroke();
    }
  }

  let last = 0, raf = 0;
  function frame(now, force) {
    if (force && raf) cancelAnimationFrame(raf);  // a forced redraw replaces the one already waiting, never doubles it
    raf = 0;
    if (!force && now - last < 33) return loop();
    last = now;
    const t = now / 1000;
    sky();
    if (dark) night(t, now); else beams(t);
    cloudWisps(t);
    orb(t);
    if (dark) aurora(t);
    water(t);
    loop();
  }
  function loop() {
    if (raf || scrolling || still.matches || document.hidden || scrollY > H + 300) return;
    raf = requestAnimationFrame(frame);
  }
  // While a finger or wheel moves the page the sky holds its last frame, then carries on a moment after it stops.
  function scrolled() {
    scrolling = true;
    if (raf) { cancelAnimationFrame(raf); raf = 0; }
    clearTimeout(scrolled.t);
    scrolled.t = setTimeout(() => { scrolling = false; loop(); }, 180);
  }

  nextShoot = performance.now() + 2500;
  layout();
  // A phone's toolbar sliding in or out also fires "resize"; only a real change of the canvas's size redraws the scene.
  const resized = () => {
    clearTimeout(layout.t);
    layout.t = setTimeout(() => { const s = size(); if (s.w !== W || Math.abs(s.h - H) > 1) layout(); }, 80);
  };
  addEventListener("resize", resized);
  // The headline, the "Canada at work" card (it arrives a moment after the page) and the fonts move the open patch of
  // sky; the sun or moon follows them there without redrawing the stars and clouds.
  const moved = () => {
    clearTimeout(place.t);
    place.t = setTimeout(() => { const o = orbSpot; place(); if (o.x !== orbSpot.x || o.y !== orbSpot.y || o.r !== orbSpot.r) frame(performance.now(), true); }, 80);
  };
  if (window.ResizeObserver) {
    new ResizeObserver(resized).observe(canvas);
    const watch = new ResizeObserver(moved);
    for (const sel of [".hero .intro", ".hero h1", ".top", ".controls"]) { const e = document.querySelector(sel); if (e) watch.observe(e); }
    const intro = document.querySelector(".hero .intro");
    if (intro) new MutationObserver(() => { const c = intro.querySelector(".pulse"); if (c) watch.observe(c); moved(); })
      .observe(intro, { childList: true });
  }
  if (document.fonts) document.fonts.ready.then(moved);
  addEventListener("scroll", scrolled, { passive: true });
  document.addEventListener("visibilitychange", loop);
  still.addEventListener("change", () => frame(performance.now(), true));
  new MutationObserver(() => { if (dark !== root.classList.contains("dark")) layout(); })
    .observe(root, { attributes: true, attributeFilter: ["class"] });
})();
