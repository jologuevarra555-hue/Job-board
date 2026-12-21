// Living sky behind the glass design (ui/glass.css). The drawn range keeps its mountains, trees and lake; its painted
// sky, sun, clouds and stars are taken out and drawn here instead, so they can move: drifting cloud wisps and a
// breathing sun by day; aurora curtains, twinkling stars and the odd shooting star by night. It draws at most 30 times
// a second, pauses when the tab is hidden or the sky is scrolled away, and draws one still frame for reduced motion.
(() => {
  "use strict";
  const root = document.documentElement;
  const still = matchMedia("(prefers-reduced-motion: reduce)");

  // The range without its sky layer. If this fails the CSS keeps using range.svg as it is.
  fetch("/ui/range.svg").then(r => r.ok ? r.text() : Promise.reject()).then(svg => {
    const land = svg
      .replace(/<path fill="url\(#sky\)"[^>]*\/>/, "")
      .replace(/<circle cx="681" cy="92"[^>]*\/>/g, "")
      .replace(/<path [^>]*class="cloud"[^>]*\/>/g, "")
      .replace(/<g class="skyStars">[\s\S]*?<\/g>/, "");
    const url = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(land);
    const img = new Image();
    img.onload = () => { root.style.setProperty("--range-img", `url("${url}")`); start(); };
    img.src = url;
  }).catch(() => {});

  function start() {
    const canvas = document.createElement("canvas");
    canvas.className = "sky";
    canvas.setAttribute("aria-hidden", "true");
    document.body.prepend(canvas);
    const ctx = canvas.getContext("2d");
    const glow = document.createElement("canvas"); // the aurora, drawn small and scaled up soft
    const gctx = glow.getContext("2d");

    let W = 0, H = 0, box = { x: 0, y: 0, w: 1, h: 1 }, dark = false, stars = [], wisps = [], shoot = null, nextShoot = 0;
    const rnd = (a, b) => a + Math.random() * (b - a);
    const sx = v => box.x + v * box.w / 1080; // range.svg units to page pixels
    const sy = v => box.y + v * box.h / 280;

    // one soft vertical stroke per aurora colour, stamped many times along each curtain
    const strip = (rgb) => {
      const c = document.createElement("canvas"); c.width = 1; c.height = 64;
      const x = c.getContext("2d"), g = x.createLinearGradient(0, 64, 0, 0);
      g.addColorStop(0, `rgba(${rgb},0)`); g.addColorStop(.08, `rgba(${rgb},.9)`);
      g.addColorStop(.35, `rgba(${rgb},.35)`); g.addColorStop(1, `rgba(${rgb},0)`);
      x.fillStyle = g; x.fillRect(0, 0, 1, 64); return c;
    };
    const curtains = [
      { s: strip("90,240,190"), base: .3, amp: 34, f: .0031, sp: .22, tall: 1, a: .8, ph: 0 },
      { s: strip("120,255,160"), base: .4, amp: 24, f: .0047, sp: -.16, tall: .75, a: .6, ph: 2 },
      { s: strip("160,120,250"), base: .2, amp: 40, f: .0024, sp: .12, tall: .8, a: .45, ph: 4 },
    ];

    function layout() {
      const b = getComputedStyle(document.body, "::before");
      box = { w: parseFloat(b.width) || innerWidth, h: parseFloat(b.height) || 300, y: parseFloat(b.top) || 30 };
      box.x = (innerWidth - box.w) / 2;
      W = innerWidth; H = Math.ceil(box.y + box.h);
      const dpr = Math.min(devicePixelRatio || 1, 1.5);
      canvas.width = W * dpr; canvas.height = H * dpr;
      canvas.style.height = H + "px";
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      glow.width = Math.ceil(W / 6); glow.height = Math.ceil(H / 6);
      dark = root.classList.contains("dark");
      const top = sy(150);
      stars = Array.from({ length: Math.round(W * top / 5200) }, () => ({
        x: rnd(0, W), y: rnd(0, top) ** 1.15 / top ** .15, r: rnd(.4, 1.4), p: rnd(0, 6.3), v: rnd(.6, 2.2), a: rnd(.35, 1) }));
      wisps = Array.from({ length: 18 }, () => ({ x: rnd(-150, 1080), y: rnd(4, 112), k: rnd(.9, 2.2), v: rnd(4, 11) }));
      frame(performance.now(), true);
    }

    function sky() {
      const g = ctx.createLinearGradient(0, 0, 0, H);
      const at = y => Math.min(1, Math.max(0, y / H));
      const [top, a, b, c, lake] = dark ? ["#0a1a2b", "#183957", "#548494", "#f9be94", "#2b4d48"]
        : ["#9fcbc5", "#c6e0dc", "#ffebcb", "#ffcc87", "#4c928a"];
      g.addColorStop(0, top); g.addColorStop(at(box.y + 40), a);
      g.addColorStop(at(sy(151)), b); g.addColorStop(at(sy(200)), c); g.addColorStop(1, lake);
      ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    }

    function aurora(t) {
      gctx.clearRect(0, 0, glow.width, glow.height);
      gctx.globalCompositeOperation = "lighter";
      const q = 6, step = 1;
      for (const c of curtains) {
        for (let x = 0; x < glow.width; x += step) {
          const px = x * q;
          const y = (sy(280 * c.base) + Math.sin(px * c.f + t * c.sp + c.ph) * c.amp
            + Math.sin(px * c.f * 2.7 - t * c.sp * 1.6) * c.amp * .45) / q;
          const pulse = .5 + .5 * Math.sin(px * .006 + t * .5 + c.ph) * Math.sin(px * .0021 - t * .19);
          const h = (90 + 230 * c.tall * (.4 + pulse)) / q;
          gctx.globalAlpha = c.a * (.35 + .65 * pulse) * Math.min(1, px / (W * .25) + .25);
          gctx.drawImage(c.s, x, y - h, step + 1, h);
        }
      }
      gctx.globalAlpha = 1; gctx.globalCompositeOperation = "source-over";
      ctx.save(); ctx.globalCompositeOperation = "screen"; ctx.imageSmoothingQuality = "high"; ctx.filter = "blur(5px)";
      ctx.drawImage(glow, 0, 0, W, H); ctx.restore();
    }

    function orb(t) {
      const x = sx(681), y = sy(92), r = 41 * box.w / 1080, breath = 1 + .045 * Math.sin(t * .9);
      const halo = dark ? "rgba(214,232,255," : "rgba(255,186,101,";
      for (const [k, a] of [[2.6 * breath, .1], [1.75 * breath, .16], [1.35, .2]]) {
        ctx.fillStyle = halo + a + ")"; ctx.beginPath(); ctx.arc(x, y, r * k, 0, 7); ctx.fill();
      }
      const g = ctx.createRadialGradient(x - r * .3, y - r * .3, r * .1, x, y, r);
      if (dark) { g.addColorStop(0, "#fffdf2"); g.addColorStop(1, "#f6eccb"); }
      else { g.addColorStop(0, "#ffd08c"); g.addColorStop(1, "#ffb25a"); }
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill();
    }

    function beams(t) {
      const x = sx(681), y = sy(92), R = Math.max(W, H) * .9;
      ctx.save(); ctx.translate(x, y); ctx.rotate(t * .018); ctx.globalCompositeOperation = "screen";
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
      ctx.fillStyle = dark ? "rgba(255,249,230,.1)" : "rgba(255,251,238,.75)";
      for (const w of wisps) {
        const u = ((w.x + t * w.v + 150) % 1330) - 150, k = w.k * box.w / 1080;
        const x = sx(u), y = sy(w.y);
        ctx.beginPath(); ctx.moveTo(x, y);
        ctx.quadraticCurveTo(x + 55 * k, y - 6 * k, x + 125 * k, y);
        ctx.lineTo(x + 27 * k, y + 2 * k); ctx.closePath(); ctx.fill();
      }
    }

    function night(t, now) {
      for (const s of stars) {
        ctx.globalAlpha = s.a * (.55 + .45 * Math.sin(t * s.v + s.p));
        ctx.fillStyle = "#fff6d9"; ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, 7); ctx.fill();
      }
      ctx.globalAlpha = 1;
      if (!shoot && now > nextShoot && !still.matches) {
        shoot = { x: rnd(W * .15, W * .85), y: rnd(10, box.y + box.h * .2), t0: now, ang: rnd(2.55, 2.8), len: rnd(110, 200) };
      }
      if (shoot) {
        const p = (now - shoot.t0) / 900;
        if (p >= 1) { shoot = null; nextShoot = now + rnd(6000, 13000); return; }
        const d = p * 420, hx = shoot.x + Math.cos(shoot.ang) * d, hy = shoot.y + Math.sin(shoot.ang) * d;
        const tx = hx - Math.cos(shoot.ang) * shoot.len, ty = hy - Math.sin(shoot.ang) * shoot.len;
        const g = ctx.createLinearGradient(hx, hy, tx, ty);
        const a = Math.sin(p * Math.PI);
        g.addColorStop(0, `rgba(255,252,235,${a})`); g.addColorStop(1, "rgba(255,252,235,0)");
        ctx.strokeStyle = g; ctx.lineWidth = 1.6; ctx.lineCap = "round";
        ctx.beginPath(); ctx.moveTo(hx, hy); ctx.lineTo(tx, ty); ctx.stroke();
      }
    }

    let last = 0, raf = 0;
    function frame(now, force) {
      raf = 0;
      if (!force && now - last < 33) return loop();
      last = now;
      const t = now / 1000;
      sky();
      if (dark) { night(t, now); aurora(t); } else beams(t);
      cloudWisps(t);
      orb(t);
      loop();
    }
    function loop() {
      if (raf || still.matches || document.hidden || scrollY > H + 400) return;
      raf = requestAnimationFrame(frame);
    }

    nextShoot = performance.now() + 2500;
    layout();
    addEventListener("resize", () => { clearTimeout(layout.t); layout.t = setTimeout(layout, 120); });
    addEventListener("scroll", loop, { passive: true });
    document.addEventListener("visibilitychange", loop);
    still.addEventListener("change", () => frame(performance.now(), true));
    new MutationObserver(() => { if (dark !== root.classList.contains("dark")) layout(); })
      .observe(root, { attributes: true, attributeFilter: ["class"] });
  }
})();
