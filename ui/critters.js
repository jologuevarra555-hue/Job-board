// The new look's two helpers, a fox and a beaver, and the loading scene they star in.
//  * Loading: while the jobs load, the pair haul job cards onto a growing stack; when the board is ready the scene
//    shrinks away into the corner and the two bound in along the bottom of the screen.
//  * They live on the bottom edge of the screen, so scrolling (and a phone's toolbar sliding away) never drags them.
//    Left alone they play there: a play bow and a chase, the fox's mousing pounce, leapfrog over the beaver, a nuzzle,
//    the odd burst of zoomies, a beaver tail slap; after a quiet spell they curl up and doze until you come back.
//  * When you act, they do it for you: open a job and the fox carries it to the reading pane (on a phone it bounds onto
//    the page you opened); star one and the beaver hauls it up to Starred; move a job along in the Tracker and the
//    beaver carries it to its new stage; anything else gets a pounce and a press of the paw from the fox.
// Their movement is simulated rather than keyframed: they speed up, cruise and brake; gather themselves and leap in
// real arcs under gravity, steering to land on their target even while the page scrolls; squash on landing and stretch
// on take-off; legs keep time with their speed (a trot that breaks into a gallop, a beaver's waddle), heads stay level
// while bodies rock, and tails and carried loads swing behind and settle.
// They are decoration: aria-hidden, never in the way of the pointer, switched off in Settings (remembered), and still
// for people who ask for reduced motion.
(() => {
  "use strict";
  const root = document.documentElement;
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const NS = "http://www.w3.org/2000/svg";
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const store = { get: k => { try { return localStorage.getItem(k); } catch { return null; } },
                  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* storage off */ } } };
  const clamp = (v, lo, hi) => v < lo ? lo : v > hi ? hi : v;
  const lerp = (a, b, t) => a + (b - a) * t;
  const rnd = (a, b) => a + Math.random() * (b - a);
  const sign = v => v < 0 ? -1 : 1;

  // ---------- the drawings ----------
  const FOX = [   // [tag, attributes, children]: drawn with DOM calls, never parsed from text
    ["g",{"class":"cr-tail"},[["path",{"d":"M18 30C6 32 1 20 6 11c3 9 9 13 17 14Z","fill":"#e8722c"}],
    ["path",{"d":"M6 11c-3 4-3 9-1 12 1-5 2-8 1-12Z","fill":"#fff6ea"}]]],
    ["g",{"class":"cr-legs cr-hind"},[["rect",{"class":"cr-leg cr-a","x":"21","y":"34","width":"4","height":"11","rx":"2"}],
    ["rect",{"class":"cr-leg cr-b","x":"26","y":"34","width":"4","height":"11","rx":"2"}]]],
    ["ellipse",{"cx":"31","cy":"30","rx":"14","ry":"9","fill":"#f08238"}],
    ["ellipse",{"cx":"34","cy":"33","rx":"9","ry":"5","fill":"#fff0de"}],
    ["g",{"class":"cr-legs cr-fore"},[["rect",{"class":"cr-leg cr-b","x":"36","y":"34","width":"4","height":"11","rx":"2"}],
    ["rect",{"class":"cr-leg cr-a","x":"41","y":"34","width":"4","height":"11","rx":"2"}]]],
    ["g",{"class":"cr-head"},[["path",{"d":"M39 17 41 4l7 9Z","fill":"#f08238"}],
    ["path",{"d":"M41 15l1-7 4 6Z","fill":"#5a3324"}],
    ["path",{"d":"M45 13 50 2l4 11Z","fill":"#e8722c"}],
    ["path",{"d":"M47 12l3-6 2 6Z","fill":"#5a3324"}],
    ["circle",{"cx":"46","cy":"21","r":"9","fill":"#f08238"}],
    ["path",{"d":"M48 19c5 1 9 3 12 6-4 3-8 4-12 3Z","fill":"#fff0de"}],
    ["circle",{"cx":"60","cy":"25","r":"1.8","fill":"#2b1d16"}],
    ["g",{"class":"cr-eye"},[["circle",{"cx":"49.5","cy":"19","r":"1.7","fill":"#2b1d16"}],
    ["circle",{"cx":"50","cy":"18.4","r":".55","fill":"#fff"}]]],
    ["ellipse",{"cx":"47","cy":"24","rx":"2","ry":"1.2","fill":"#ff9e8a","opacity":".55"}]]]];
  const BEAVER = [   // [tag, attributes, children]: drawn with DOM calls, never parsed from text
    ["g",{"class":"cr-tail"},[["ellipse",{"cx":"9","cy":"37","rx":"10","ry":"4.5","fill":"#5a4332","transform":"rotate(-18 9 37)"}],
    ["path",{"d":"M3 37l12-3M4 40l12-3","stroke":"#3e2d21","stroke-width":".8","opacity":".6"}]]],
    ["g",{"class":"cr-legs cr-hind"},[["rect",{"class":"cr-leg cr-a","x":"19","y":"36","width":"5","height":"9","rx":"2.5"}],
    ["rect",{"class":"cr-leg cr-b","x":"25","y":"36","width":"5","height":"9","rx":"2.5"}]]],
    ["ellipse",{"cx":"31","cy":"30","rx":"15","ry":"11","fill":"#8b5a35"}],
    ["ellipse",{"cx":"35","cy":"33","rx":"9","ry":"7","fill":"#c08a5c"}],
    ["g",{"class":"cr-legs cr-fore"},[["rect",{"class":"cr-leg cr-b","x":"35","y":"36","width":"5","height":"9","rx":"2.5"}],
    ["rect",{"class":"cr-leg cr-a","x":"41","y":"36","width":"5","height":"9","rx":"2.5"}]]],
    ["g",{"class":"cr-head"},[["circle",{"cx":"40","cy":"13.5","r":"3","fill":"#6b4328"}],
    ["circle",{"cx":"46","cy":"21","r":"9.5","fill":"#8b5a35"}],
    ["ellipse",{"cx":"53","cy":"25","rx":"5.5","ry":"4.2","fill":"#c99a6e"}],
    ["ellipse",{"cx":"57","cy":"23","rx":"2.2","ry":"1.6","fill":"#2b1d14"}],
    ["rect",{"x":"52.5","y":"28","width":"3.4","height":"3.6","rx":".6","fill":"#fffaf0"}],
    ["path",{"d":"M54.2 28v3.6","stroke":"#d9cbb5","stroke-width":".5"}],
    ["g",{"class":"cr-eye"},[["circle",{"cx":"49","cy":"18.6","r":"1.7","fill":"#2b1d14"}],
    ["circle",{"cx":"49.5","cy":"18","r":".55","fill":"#fff"}]]],
    ["ellipse",{"cx":"48","cy":"23","rx":"1.8","ry":"1.1","fill":"#ff9e8a","opacity":".45"}]]]];
  function drawing(kind) {
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 64 48");
    svg.setAttribute("aria-hidden", "true");
    const build = ([tag, attrs, kids = []]) => {
      const e = document.createElementNS(NS, tag);
      for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
      for (const k of kids) e.append(build(k));
      return e;
    };
    for (const shape of kind === "fox" ? FOX : BEAVER) svg.append(build(shape));
    return svg;
  }
  const div = (cls, text) => { const d = document.createElement("div"); d.className = cls; if (text) d.textContent = text; return d; };

  // ---------- how they move ----------
  // A damped spring: v follows `to`; k is stiffness, z the damping ratio (under 1 overshoots and settles).
  class Spring {
    constructor(v, k, z) { this.v = v; this.to = v; this.s = 0; this.k = k; this.c = 2 * Math.sqrt(k) * z; }
    step(h) { this.s += (this.k * (this.to - this.v) - this.c * this.s) * h; this.v += this.s * h; }
    kick(s) { this.s += s; }
    rest(v) { this.v = this.to = v; this.s = 0; }
  }
  // Each animal's build, for a 64px-wide helper (scaled down with it on phones). Speeds in px/s, angles in degrees.
  //  fox: light and springy; trots, breaks into a gallop when it hurries, leaps high and dives nose-first.
  //  beaver: heavy and low; waddles, hops flat and short, lands hard, and slaps its tail.
  const KINDS = {
    fox: { run: 560, play: 300, walk: 110, accel: 2600, cycle: 62, reach: 220, arc: .2, gravity: 3000, legs: 36,
           bob: 2.4, rock: 5, waddle: 0, squash: 1, tail: [-26, 150, .42], prep: 1 },
    beaver: { run: 340, play: 190, walk: 80, accel: 1500, cycle: 34, reach: 140, arc: .12, gravity: 3600, legs: 30,
              bob: 1.4, rock: 0, waddle: 4, squash: 1.35, tail: [-9, 90, .3], prep: 1.45 },
  };
  const TURN = Math.PI * 2;

  // The bottom of the screen they stand on, measured once a frame (it moves when a phone's toolbar slides).
  let floorProbe = null, floorY = 0, floorFrame = -1, frameNo = 0;
  const floorTop = () => {
    if (floorFrame !== frameNo) { floorY = floorProbe.getBoundingClientRect().top; floorFrame = frameNo; }
    return floorY;
  };
  // The bottom of the sticky header, also once a frame: nothing they work on should have them standing over it.
  let headY = 0, headFrame = -1;
  const headBottom = () => {
    if (headFrame !== frameNo) { const h = document.querySelector("header.top"); headY = h ? Math.max(0, h.getBoundingClientRect().bottom) : 0; headFrame = frameNo; }
    return headY;
  };
  // A place to go is a function giving {x, y} (x across the screen, y up from the floor) each frame, or null when
  // it is gone; re-read every frame, so they home in on things that move or scroll.
  const floorAt = x => () => ({ x: clamp(x, 28, innerWidth - 28), y: 0 });
  // where a helper stands to work on an element: on its top edge, or just under it when that edge is up by the header;
  // for the header's own buttons and tabs, just under the header
  const spot = (target, rel) => () => {
    const el = typeof target === "function" ? target() : target;
    if (!el || !el.isConnected) return null;
    const r = el.getBoundingClientRect();
    if (!r.width || r.bottom < 8 || r.top > innerHeight - 8) return null;
    const hb = headBottom(), fl = floorTop();
    const edge = el.closest("header.top") ? hb + 2 : r.top > Math.max(70, hb) ? r.top : Math.max(r.bottom, hb) + 2;
    const x = rel == null ? r.left + Math.min(r.width / 2, 44) : r.left + clamp(rel, 14, Math.max(14, r.width - 14));
    return { x, y: clamp(fl - edge, 0, fl - 56) };
  };
  const playMax = () => clamp(innerWidth * .5, 200, 400);

  class Critter {
    constructor(kind, layer) {
      this.kind = kind; this.m = KINDS[kind];
      this.el = div("critter " + kind);
      this.shadow = div("critter-shadow");
      this.body = div("critter-body");
      const svg = drawing(kind);
      this.body.append(svg);
      this.el.append(this.shadow, this.body);
      layer.append(this.el);
      const q = s => svg.querySelector(s);
      this.headEl = q(".cr-head"); this.tailEl = q(".cr-tail"); this.eyeEl = q(".cr-eye");
      this.legEls = [q(".cr-hind .cr-a"), q(".cr-hind .cr-b"), q(".cr-fore .cr-a"), q(".cr-fore .cr-b")];
      this.x = 0; this.y = 0; this.vx = 0; this.vy = 0; this.ax = 0; this.bob = 0;
      this.ground = true; this.perch = null; this.perchX = 0; this.flight = null; this.prep = null;
      this.goal = null; this.pose = null; this.load = null;
      this.gv = null; this.fv = null; this.pv = null;
      this.face = 1; this.gaze = 0; this.wagging = 0; this.phase = Math.random() * TURN; this.gallop = 0;
      this.seed = Math.random() * 9; this.blinkAt = performance.now() + rnd(600, 2600); this.blinkT = -1e9;
      this.turn = new Spring(1, 1100, .9);         // facing: a quick swing round, with a little hop of the body
      this.crouch = new Spring(0, 420, .5);        // squashed toward the ground
      this.stretch = new Spring(0, 380, .45);      // drawn out along the body
      this.pitch = new Spring(0, 240, .62);        // nose down is positive
      this.head = new Spring(0, 260, .55);
      this.tail = new Spring(0, this.m.tail[1], this.m.tail[2]);
      this.legs = [0, 1, 2, 3].map(() => new Spring(0, 1100, .7));
      this.lag = new Spring(0, 140, .4);           // how far a carried load swings behind
      this.lying = new Spring(0, 40, 1);
      this.springs = [this.turn, this.crouch, this.stretch, this.pitch, this.head, this.tail, this.lag, this.lying, ...this.legs];
      this.k = 1; this.hw = 32; this.memo = new Map();
      this.queue = Promise.resolve(); this.pending = 0; this.token = 0; this.hurry = false; this.scene = false; this.asleep = false;
    }
    size() { const w = this.el.offsetWidth || 64; this.hw = w / 2; this.k = w / 64; }
    free() { return !this.pending && !this.scene && !this.goal && !this.pose && !this.asleep && this.ground && !this.perch && !this.prep; }
    faceTo(x) { if (Math.abs(x - this.x) > 6) this.face = sign(x - this.x); }
    set face(f) { if (f !== this._face && this.crouch) this.crouch.kick(.9); this._face = f; }
    get face() { return this._face; }
    wag(v) { this.wagging = Math.max(this.wagging, v); }
    speed(name) { const m = this.m; return { walk: m.walk, play: m.play, chase: m.play * 1.18, run: m.run, errand: m.run }[name] * this.k; }
    // On an errand for the visitor they hurry over long distances, so even a trip across a wide screen takes about a
    // second; at play they keep their own pace.
    cruise(pace, adx) {
      const v = this.speed(pace);
      return pace === "errand" ? clamp(adx / 1.05, v, v * (this.kind === "fox" ? 1.7 : 2.1)) : v;
    }

    // Head for a place; resolves true on arrival, false if it went away or another errand took over.
    go(at, o = {}) {
      this.arrive(false);
      if (this.hurry) return Promise.resolve(false);       // dropped for something more pressing (see do)
      return new Promise(resolve => {
        this.goal = { at, resolve, pace: o.speed || "errand", lift: o.lift, reach: o.reach, quick: o.quick,
                      jump: o.lift != null, lost: 0 };
        crew.start();
      });
    }
    arrive(ok) { const g = this.goal; if (g) { this.goal = null; this.gv = null; g.resolve(ok); } }
    // A short movement of the body (a paw, a nod, a play bow…); resolves when it ends.
    act(name, ms) {
      this.endPose(false);
      if (this.hurry) return Promise.resolve(false);
      return new Promise(resolve => {
        this.pose = { name, t0: performance.now(), dur: still.matches ? 1 : ms, resolve, done: false };
        if (name === "cheer" || name === "startle") this.hop((name === "cheer" ? 28 : 20) * this.k);
        if (name === "cheer" || name === "bow" || name === "nuzzle") this.wag(1);
        crew.start();
      });
    }
    endPose(ok) { const p = this.pose; if (p) { this.pose = null; p.resolve(ok); } }
    hop(lift) {
      if (!this.ground || this.prep) return;
      const at = this.perch || floorAt(this.x), t = this.perch ? this.pv : { x: this.x, y: 0 };
      if (t) this.launch(at, lift, { x: this.x, y: t.y });
    }
    // Take off on a ballistic arc that lands on `t`: high enough to clear the way, quick enough to look athletic.
    // `most`: the longest the flight may take (a quick errand dashes there in one snappy leap, under stronger gravity)
    launch(at, lift, t, most = .82) {
      const m = this.m, k = this.k, x0 = this.x, y0 = this.y, dx = t.x - x0;
      const rise = lift ?? (16 * k + Math.abs(dx) * m.arc + Math.abs(t.y - y0) * .06);
      const high = Math.max(y0, t.y) + 8 * k;              // the arc tops out below the top of the screen
      const top = clamp(Math.max(y0, t.y) + rise, high, Math.max(high, floorTop() - 54 * k));
      let G = m.gravity;
      const T = Math.sqrt(2 * (top - y0) / G) + Math.sqrt(2 * (top - t.y) / G), dur = clamp(T, Math.min(.26, most), most);
      G *= (T / dur) ** 2;
      this.vy = Math.sqrt(2 * G * (top - y0)); this.vx = dx / dur;
      this.flight = { at, g: G, y0, t: 0, T: dur };
      this.fv = t; this.perch = null; this.ground = false; this.prep = null;
      if (Math.abs(dx) > 6) this.face = sign(dx);
      this.crouch.kick(-4.2); this.stretch.kick(3);
    }
    fall() {
      const x = this.x;
      this.perch = null; this.ground = false; this.vy = 60;
      this.flight = { at: floorAt(x), g: this.m.gravity, y0: this.y, t: 0, T: .45 };
      this.fv = { x, y: 0 };
    }
    land(impact, t) {
      const f = this.flight;
      this.flight = null; this.ground = true; this.vy = 0;
      this.perch = t.y > .5 ? f.at : null; this.perchX = t.x; this.pv = this.perch ? t : null;
      this.vx *= this.perch ? 0 : .35;
      this.crouch.kick(Math.min(6, impact * .0026 * this.m.squash));
      this.stretch.kick(-1.5);
      this.pitch.kick(impact * .018);
      if (impact > 950) dust(this.x, floorTop() - this.y, this.k);
      if (this.goal && this.goal.at === f.at && Math.abs(t.x - this.x) < 12 * this.k) this.arrive(true);
    }
    // what it is heading for, flying to and standing on, read from the page once a frame
    sense() {
      const g = this.goal;
      this.gv = g ? g.at() : null;
      if (this.flight) this.fv = g && this.flight.at === g.at ? this.gv : this.flight.at();
      if (this.perch) this.pv = g && this.perch === g.at ? this.gv : this.perch();
    }
    // physics for one small time step
    step(h) {
      for (const s of this.springs) s.step(h);
      const m = this.m, k = this.k, g = this.goal;
      if (g) { if (this.gv) g.lost = 0; else if ((g.lost += h) > .35) this.arrive(false); }
      if (this.flight) {                             // the visitor is waiting: turn round in the air, never finish a leap first
        if (g?.quick && this.gv && this.flight.at !== g.at) this.launch(g.at, g.lift, this.gv, g.quick);
        return this.fly(h);
      }
      if (this.perch) {                              // ride along with what it stands on; fall if it goes away
        const p = this.pv;
        if (!p) { this.fall(); return this.fly(h); }
        this.x += p.x - this.perchX; this.perchX = p.x; this.y = p.y;
      } else this.y = 0;
      let want = 0, steer = false, near = false;
      const t = this.goal && this.gv;
      if (t) {
        const same = !g.jump && (this.perch ? this.perch === g.at : t.y < 1), dx = t.x - this.x, adx = Math.abs(dx);
        if (same) {
          if (adx < 5 * k && Math.abs(this.vx) < 45 * k) this.arrive(true);
          else {                                       // arrive: cruise, brake in time, ease onto the spot
            want = sign(dx) * Math.min(this.cruise(g.pace, adx), Math.sqrt(2 * m.accel * k * .6 * adx), adx * 5);
            steer = true; near = adx < 16 * k;
          }
        } else if (!this.perch && adx > (g.reach ?? m.reach) * k) { want = sign(dx) * this.cruise(g.pace, adx); steer = true; }
        else if (!this.prep) {                         // gather itself, then jump: a beat when running, longer from a stand
          this.prep = { at: g.at, lift: g.lift, most: g.quick,
                        left: g.quick ? .03 : (Math.abs(this.vx) > m.play * k * .45 ? .07 : .15) * m.prep };
        }
      }
      if (this.prep) {
        const p = this.prep;
        this.vx *= Math.exp(-h * 6);
        if ((p.left -= h) <= 0) {
          this.prep = null;
          if (this.goal && this.goal.at === p.at && this.gv) this.launch(p.at, p.lift, this.gv, p.most);
        }
      } else {
        let a = steer ? clamp((want - this.vx) * 12, -m.accel * k, m.accel * k) : -this.vx * 10;
        // turn round to go somewhere behind it (a small correction is just a step back), and finish turning first
        if (steer && !near && Math.abs(want) > 5 && sign(want) !== this.face && Math.abs(this.vx) < 60 * k) this.face = sign(want);
        if (Math.abs(this.turn.v - this.face) > .5 && Math.abs(want) > 60 * k) a *= .3;
        this.vx += a * h;
        this.ax += (a - this.ax) * Math.min(1, h * 12);
      }
      this.x += this.vx * h;
      this.phase += TURN * Math.abs(this.vx) * h / (m.cycle * k);
    }
    // in the air: gravity pulls, and the arc is steered so it still comes down on its target if that moves
    fly(h) {
      const f = this.flight;
      let t = this.fv;
      if (!t) { f.at = floorAt(this.x + this.vx * .15); t = this.fv = f.at(); }
      const G = f.g;
      f.t += h;
      let d = this.vy * this.vy + 2 * G * (this.y - t.y);
      if (d < 0 || (this.vy < 0 && t.y > this.y + 4)) {
        this.vy = Math.sqrt(2 * G * (Math.max(0, t.y - this.y) + 12));
        d = this.vy * this.vy + 2 * G * (this.y - t.y);
      }
      const left = Math.max(.035, (this.vy + Math.sqrt(Math.max(0, d))) / G);
      this.vx += ((t.x - this.x) / left - this.vx) * Math.min(1, h * 9);
      this.vy -= G * h;
      this.x += this.vx * h; this.y += this.vy * h;
      if (this.vy <= 0 && this.y <= t.y) { this.y = t.y; this.land(-this.vy, t); }
    }
    // where every part of the body is reaching for this frame: gait, lean, flight pose, play movements, sleep
    plan(now, dt) {
      const m = this.m, k = this.k, f = this.flight, s = now / 1000, sp = Math.abs(this.vx);
      const legs = [0, 0, 0, 0];
      let crouch = 0, pitch = 0, head = 0, tail = 0, bob = 0;
      const fast = this.kind === "fox" ? clamp((sp / k - m.play * .9) / (m.run - m.play * .9), 0, 1) : 0;
      this.gallop += (fast - this.gallop) * Math.min(1, dt * 6);
      const gf = this.gallop;
      if (f) {                                        // stretched out rising, tucked at the top, reaching down to land
        const r = clamp(this.vy / 700, -1, 1);
        pitch = clamp(-Math.atan2(this.vy, Math.abs(this.vx) + 60) * 57.3 * .55, -38, 42);
        if (r > 0) { legs[0] = legs[1] = lerp(-4, 46, r); legs[2] = legs[3] = lerp(-18, -52, r); }
        else { legs[0] = legs[1] = lerp(-4, 14, -r); legs[2] = legs[3] = lerp(-18, -42, -r); }
        legs[1] += 6; legs[3] -= 6;
        tail = clamp(-this.vy * .022, -24, 24);
        head = -pitch * .25;
        this.stretch.to = clamp(Math.hypot(this.vx, this.vy) / 3200, 0, .12);
      } else {
        this.stretch.to = 0;
        if (this.prep) { crouch = .2; legs[0] = legs[1] = 18; legs[2] = legs[3] = -14; pitch = 4; tail = -8; }
        else if (sp > 8 * k) {                          // trot (diagonal pairs) blending into a gallop (pairs together)
          const off = [0, lerp(Math.PI, .55, gf), Math.PI, lerp(0, Math.PI + .55, gf)];
          const amp = m.legs * clamp(sp / (m.play * k * .85), .35, 1.15), sf = Math.min(1, sp / (m.play * k));
          for (let i = 0; i < 4; i++) legs[i] = amp * Math.sin(this.phase + off[i]);
          bob = -m.bob * k * Math.abs(Math.sin(this.phase)) * sf * (1 - gf) - m.bob * k * .8 * gf * (1 - Math.cos(this.phase));
          pitch = m.rock * gf * Math.sin(this.phase + .6) + m.waddle * Math.sin(this.phase) * sf;
          tail = m.tail[0] * Math.min(1, sp / (m.run * k)) + 4 * Math.sin(this.phase * .5);
        } else {                                        // standing: breathing, a slow sway of the tail
          crouch = .012 * Math.sin(s * 2.6 + this.seed);
          head = 3 * Math.sin(s * .7 + this.seed);
          tail = 5 * Math.sin(s * 1.4 + this.seed);
        }
        pitch += clamp(this.ax * this.face / k * .0032, -9, 9);   // leans into speeding up, sits back to brake
        head -= pitch * .6;                                        // the head stays level while the body rocks
      }
      head += this.gaze + clamp(-scrollV * .005, -14, 10);
      tail += this.wagging * 11 * Math.sin(s * 15);
      this.wagging = Math.max(0, this.wagging - dt * .45);
      const p = this.pose;
      if (p) {
        const u = clamp((now - p.t0) / p.dur, 0, 1), env = Math.sin(Math.PI * u), hold = Math.min(1, u / .18, (1 - u) / .22);
        const jit = Math.sin(s * 50);
        switch (p.name) {
          case "tap": head += 18 * env; legs[2] = lerp(legs[2], -72, env); crouch += .06 * env; break;
          case "pick": head += 24 * env; crouch += .08 * env; legs[2] -= 10 * env; legs[3] -= 10 * env; break;
          case "nod": head += 15 * env; break;
          case "sniff": head += 12 * hold + 4 * jit * hold; crouch += .03 * hold; break;
          case "bow":                                      // the play bow: chest down, rump up, tail high
            pitch += 18 * hold; legs[2] = legs[3] = lerp(legs[2], -55, hold); legs[0] = legs[1] = lerp(legs[0], 6, hold);
            crouch += .05 * hold; head -= 10 * hold; tail += 20 * hold; break;
          case "wiggle":                                   // the rump wiggle before a pounce
            crouch += .17 * hold; pitch += 6 * hold; legs[0] += 12 * Math.sin(s * 52) * hold; legs[1] -= 12 * Math.sin(s * 52) * hold;
            legs[2] = legs[3] = -10 * hold; tail += (12 * Math.sin(s * 24) - 6) * hold; head += 4 * hold; break;
          case "slap":                                     // a beaver's tail slap: up, then down hard
            if (u < .38) tail += 38 * Math.sin(u / .38 * Math.PI / 2);
            else {
              tail -= 16 * (1 - (u - .38) / .62);
              if (!p.done) { p.done = true; this.tail.kick(-520); this.crouch.kick(1.6); dust(this.x - this.face * 26 * k, floorTop() - this.y, this.k * .8); }
            }
            break;
          case "groom": head += 16 * hold + 6 * Math.sin(s * 26) * hold; legs[2] = -58 * hold + 12 * Math.sin(s * 26) * hold; pitch += 4 * hold; break;
          case "stretch": {                                // after a nap: front legs out, then back legs
            const a = Math.sin(Math.PI * clamp(u / .55, 0, 1)), b = Math.sin(Math.PI * clamp((u - .45) / .55, 0, 1));
            pitch += 16 * a - 10 * b; legs[2] = legs[3] = lerp(legs[2], -50, a); legs[0] = legs[1] = lerp(legs[0], 36, b);
            head -= 8 * a; break;
          }
          case "nuzzle": head += 9 * hold + 5 * Math.sin(s * 9) * hold; pitch += 3 * hold; break;
          case "duck": crouch += .16 * env; head += 10 * env; break;
          case "startle": head -= 14 * env; tail += 18 * env; break;
          case "cheer": head -= 10 * env; tail += 16 * env; break;
        }
      }
      const L = this.lying;                            // curled up asleep: legs folded, chin down, breathing slowly
      L.to = this.asleep ? 1 : 0;
      if (L.v > .001) {
        const l = clamp(L.v, 0, 1);
        crouch += (.2 + .02 * Math.sin(s * 1.7)) * l; pitch *= 1 - l; head += 14 * l; tail = lerp(tail, -22, l);
        legs[0] = lerp(legs[0], 76, l); legs[1] = lerp(legs[1], 70, l); legs[2] = lerp(legs[2], -76, l); legs[3] = lerp(legs[3], -70, l);
        bob += 4.6 * k * l;
      }
      this.crouch.to = crouch; this.pitch.to = pitch; this.head.to = head; this.tail.to = tail; this.bob = bob;
      for (let i = 0; i < 4; i++) this.legs[i].to = legs[i];
      this.turn.to = this.face;
      this.lag.to = clamp(-this.vx * .028, -15, 15);
      if (now > this.blinkAt) { this.blinkT = now; this.blinkAt = now + (Math.random() < .2 ? 220 : rnd(1800, 5200)); }
    }
    css(el, v) { if (this.memo.get(el) !== v) { this.memo.set(el, v); el.style.transform = v; } }
    draw(now) {
      const k = this.k, c = this.crouch.v, st = this.stretch.v;
      const sx = (1 + c * .5) * (1 + st), sy = (1 - c) * (1 - st * .55);
      this.css(this.el, `translate3d(${(this.x - this.hw).toFixed(1)}px,${(-this.y).toFixed(1)}px,0)`);
      const tv = this.turn.v, turnX = sign(tv) * Math.max(.3, Math.abs(tv)), turnY = 1 + .1 * (1 - Math.min(1, Math.abs(tv)));
      this.css(this.body, `translateY(${this.bob.toFixed(2)}px) scale(${(turnX * sx).toFixed(3)},${(sy * turnY).toFixed(3)}) rotate(${this.pitch.v.toFixed(1)}deg)`);
      this.css(this.headEl, `rotate(${this.head.v.toFixed(1)}deg)`);
      this.css(this.tailEl, `rotate(${this.tail.v.toFixed(1)}deg)`);
      for (let i = 0; i < 4; i++) this.css(this.legEls[i], `rotate(${this.legs[i].v.toFixed(1)}deg)`);
      const b = (now - this.blinkT) / 130;
      const eye = this.asleep && this.lying.v > .5 ? .12 : b >= 0 && b < 1 ? 1 - .9 * Math.sin(Math.PI * b) : 1;
      this.css(this.eyeEl, `scale(1,${eye.toFixed(2)})`);
      const f = this.flight;                           // the shadow stays on the ground and shrinks as it rises
      if (f) {
        const gy = lerp(f.y0, this.fv ? this.fv.y : 0, clamp(f.t / f.T, 0, 1)), d = Math.max(0, this.y - gy);
        const sc = 1 / (1 + d / (70 * k));
        this.css(this.shadow, `translateY(${d.toFixed(1)}px) scale(${sc.toFixed(3)})`);
      } else this.css(this.shadow, `scale(${(1 + c * .35).toFixed(3)},1)`);
      if (this.load) {
        const lag = this.lag.v;
        this.css(this.load, `translate(${(this.turn.v * 10 * k + lag).toFixed(1)}px,${(this.bob - c * 18 * k).toFixed(1)}px) rotate(${(lag * 1.4 + this.pitch.v * .35).toFixed(1)}deg)`);
      }
    }
    // just standing about: breathing and a slow sway of the tail
    calm() { return this.ground && !this.goal && !this.pose && !this.prep && !this.perch && !this.load && Math.abs(this.vx) < 4 && Math.abs(this.turn.v - this.face) < .02; }
    settled() { return this.asleep && this.lying.v > .97 && !this.flight && !this.goal && !this.pose && Math.abs(this.vx) < 1; }
    hold(label) {
      this.drop();
      const c = div("critter-chip", label.length > 26 ? label.slice(0, 25) + "…" : label);
      this.el.append(c);
      this.load = c; this.lag.rest(0);
    }
    drop() {
      const c = this.load;
      if (!c) return;
      this.load = null; this.memo.delete(c);
      if (still.matches) return c.remove();
      c.animate([{ opacity: 1 }, { opacity: 0, translate: "-50% 14px" }], { duration: 220, easing: "ease-in" }).finished
        .catch(() => {}).finally(() => c.remove());
    }
    // throw the load in an arc into the target, which gives a little bounce as it lands
    async toss(target) {
      const c = this.load;
      if (!c) return;
      this.load = null; this.memo.delete(c);
      const a = c.getBoundingClientRect(), r = visible(target);
      c.remove();
      if (!r || still.matches) return;
      c.classList.add("flying");
      layer.append(c);
      const x0 = a.left, y0 = a.top, x1 = r.left + r.width / 2 - a.width / 2, y1 = r.top + r.height / 2 - a.height / 2;
      const arc = 46 + Math.abs(x1 - x0) * .12, frames = [];
      for (let i = 0; i <= 10; i++) {
        const u = i / 10;
        frames.push({ transform: `translate(${lerp(x0, x1, u).toFixed(1)}px,${(lerp(y0, y1, u) - 4 * arc * u * (1 - u)).toFixed(1)}px) rotate(${(u * 16 * sign(x1 - x0)).toFixed(1)}deg) scale(${(1 - .7 * u * u).toFixed(3)})`,
                      opacity: u < .8 ? 1 : 1 - (u - .8) / .2 });
      }
      await c.animate(frames, { duration: 440, easing: "linear" }).finished.catch(() => {});
      c.remove();
      ripple(r.left + r.width / 2, r.top + r.height / 2);
      bump(target);
    }
    // errands from the visitor run one after another; if clicks come faster than it can run, extra ones are skipped.
    // An `urgent` one (the visitor is waiting on it) is never skipped: whatever it is doing is cut short, every step
    // still to come of earlier errands ends at once, and it starts as soon as they have.
    do(task, urgent) {
      if (this.pending > 1 && !urgent) return;
      this.pending++;
      this.token++; this.scene = false;
      if (urgent) { this.hurry = true; this.arrive(false); this.endPose(false); }
      clearTimeout(this.homeT);
      if (this.asleep) wakeAll();
      crew.start();
      this.queue = this.queue.then(() => { if (urgent) this.hurry = false; return crew.can() ? task() : null; }).catch(() => {})
        .finally(() => { this.pending--; this.homeSoon(); });
    }
    // back down to the bottom of the screen, near its friend, once nothing else is asked of it
    homeSoon() {
      clearTimeout(this.homeT);
      this.homeT = setTimeout(() => {
        if (this.pending || this.goal || !crew.can()) return;
        this.drop();
        if (!this.perch && this.ground && this.x < playMax() + 20) return;
        const o = others(this);
        const x = clamp(o.x + (this.kind === "fox" ? -1 : 1) * rnd(56, 90) * this.k, 34, playMax());
        this.go(floorAt(x), { speed: "play" }).then(ok => { if (ok) this.faceTo(o.x); });
      }, 900);
    }
  }

  // ---------- the layer they live in, and the clock that moves them ----------
  const layer = div("critters");
  layer.setAttribute("aria-hidden", "true");
  floorProbe = div("critter-floor");
  layer.append(floorProbe);
  // The choice made with the Settings switch. An earlier version had a small "hide" button by the helpers that was
  // easy to tap by accident, so what it remembered ("helpers") is forgotten once and they come back.
  const helpersOn = () => store.get("helpers-shown") !== "off" && !root.classList.contains("gone-helpers");
  try { localStorage.removeItem("helpers"); } catch { /* storage off */ }
  let booting = root.classList.contains("booting"), scrollV = 0;
  let covered = root.classList.contains("covered");      // under an open dialog (smooth.js) they hold still
  new MutationObserver(() => {
    if (covered === root.classList.contains("covered")) return;
    covered = !covered;
    crew.start();
  }).observe(root, { attributes: true, attributeFilter: ["class"] });
  const crew = {
    list: [], raf: 0, pause: 0, last: 0,
    can() { return !still.matches && !document.hidden && !booting && !covered && helpersOn(); },
    start() {
      if (this.raf || !this.can()) return;
      for (const c of this.list) c.el.classList.remove("dozing");
      if (this.pause) { clearTimeout(this.pause); this.pause = 0; } else this.last = performance.now();
      this.raf = requestAnimationFrame(t => this.tick(t));
    },
    tick(now) {
      this.raf = 0;
      if (!this.can()) return;
      const dt = clamp((now - this.last) / 1000, .001, .05);
      this.last = now; frameNo++;
      scrollV *= Math.exp(-dt * 5);
      for (const c of this.list) { c.sense(); c.plan(now, dt); }
      const n = Math.ceil(dt * 120), h = dt / n;      // small steps keep the springs steady on slow frames
      for (let i = 0; i < n; i++) for (const c of this.list) c.step(h);
      for (const c of this.list) {
        if (c.pose && now >= c.pose.t0 + c.pose.dur) c.endPose(true);
        c.draw(now);
      }
      // both curled up asleep and still: hand the breathing to CSS and let the page rest
      if (this.list.every(c => c.settled())) { for (const c of this.list) c.el.classList.add("dozing"); return; }
      // both only standing about: 20 pictures a second are plenty (whatever makes them move calls start, and they are off)
      if (this.list.every(c => c.calm())) this.pause = setTimeout(() => { if (this.pause) this.start(); }, root.classList.contains("save-helpers") ? 110 : 34);
      else this.raf = requestAnimationFrame(t => this.tick(t));
    },
  };
  const fox = new Critter("fox", layer), beaver = new Critter("beaver", layer);
  crew.list.push(fox, beaver);
  const others = c => c === fox ? beaver : fox;
  document.body.append(layer);

  function placeStill() {          // reduced motion, or switched back on: sitting side by side at the bottom
    for (const c of crew.list) {
      c.size(); c.arrive(false); c.endPose(false); c.drop();
      c.flight = c.prep = c.perch = null; c.ground = true; c.vx = c.vy = c.ax = c.bob = 0;
      c.x = (c.kind === "fox" ? 56 : 112) * c.k; c.y = 0; c.face = 1;
      for (const s of c.springs) s.rest(0);
      c.turn.rest(1);
      c.el.style.opacity = "";
      c.draw(performance.now());
    }
  }
  function setHelpers(on) {
    store.set("helpers-shown", on ? "on" : "off");
    root.classList.toggle("helpers-off", !on);
    if (on) { for (const c of crew.list) c.size(); crew.start(); }
    else for (const c of crew.list) { c.arrive(false); c.endPose(false); c.drop(); }
  }
  // the on/off switch lives in Settings
  const prefs = document.getElementById("preferences");
  if (prefs) {
    const sec = document.createElement("section"), h3 = document.createElement("h3");
    const label = document.createElement("label"), text = document.createElement("span"), box = document.createElement("input");
    sec.className = "helpers-pref"; sec.setAttribute("aria-labelledby", "helpersTitle");
    h3.id = "helpersTitle"; h3.textContent = "Helpers";
    label.className = "switch";
    text.textContent = "Show the fox and the beaver";
    box.type = "checkbox"; box.setAttribute("role", "switch"); box.checked = helpersOn();
    box.addEventListener("change", () => setHelpers(box.checked));
    label.append(text, box);
    sec.append(h3, label);
    const support = prefs.querySelector("[aria-labelledby=supportTitle]");
    support ? support.before(sec) : prefs.append(sec);
  }
  root.classList.toggle("helpers-off", !helpersOn());
  for (const c of crew.list) c.size();
  placeStill();

  addEventListener("resize", () => {
    floorFrame = -1;
    for (const c of crew.list) { c.size(); if (!c.goal && !c.flight && !c.perch && c.x > innerWidth - c.hw) c.x = innerWidth - c.hw; }
    if (!crew.raf) { for (const c of crew.list) c.draw(performance.now()); crew.start(); }
  });
  document.addEventListener("visibilitychange", () => crew.start());
  still.addEventListener("change", () => { if (still.matches) placeStill(); else { crew.start(); director(); } });

  // ---------- life at the bottom of the screen: play, watch, and doze off when nothing happens ----------
  let lastInput = performance.now(), napping = false, directing = false;
  function poke() { lastInput = performance.now(); if (napping) wakeAll(); }
  let lastSY = scrollY, lastST = performance.now();
  addEventListener("scroll", () => {      // they glance along with the page as it moves past them
    const now = performance.now(), dt = Math.max(8, now - lastST);
    scrollV += ((scrollY - lastSY) / dt * 1000 - scrollV) * .3;
    lastSY = scrollY; lastST = now;
    poke();
  }, { passive: true });
  addEventListener("pointermove", () => { lastInput = performance.now(); }, { passive: true });
  addEventListener("pointerdown", poke, { passive: true });
  addEventListener("keydown", poke);

  function claim(cs) { const toks = cs.map(c => { c.scene = true; return c.token; }); return () => cs.every((c, i) => c.token === toks[i]); }
  function release(cs) { for (const c of cs) c.scene = false; }
  const both = () => [fox, beaver];
  const scenes = {
    async rest(cs) {                       // sit, look about, glance at each other, a groom or a sniff
      const ok = claim(cs);
      try {
        for (const c of cs) { c.faceTo(Math.random() < .65 ? others(c).x : c.x + rnd(-80, 80)); c.gaze = rnd(-9, 3); }
        await wait(rnd(1400, 2800));
        if (!ok()) return;
        const c = cs[Math.floor(Math.random() * cs.length)];
        if (Math.random() < .55) await c.act(c.kind === "beaver" ? "groom" : "sniff", c.kind === "beaver" ? 1300 : 900);
        else if (cs.length > 1) { cs[0].faceTo(cs[1].x); cs[1].faceTo(cs[0].x); await Promise.all(cs.map(o => o.act("nod", 420))); }
      } finally { for (const c of cs) c.gaze = 0; release(cs); }
    },
    async wander(cs) {                     // amble somewhere nearby and sniff about
      const ok = claim(cs);
      try {
        await Promise.all(cs.map(async (c, i) => {
          await wait(i * rnd(150, 600));
          if (!ok()) return;
          const x = clamp(c.x + rnd(60, 150) * c.k * (Math.random() < .5 ? -1 : 1), 34, playMax());
          if (await c.go(floorAt(x), { speed: "walk" }) && ok()) await c.act("sniff", 800);
        }));
      } finally { release(cs); }
    },
    async chase([a, b]) {                  // a play bow, a startled hop, a chase and a tag (sometimes back again)
      if (Math.random() < .5) [a, b] = [b, a];
      const ok = claim([a, b]);
      try {
        a.faceTo(b.x);
        await a.act("bow", 750); if (!ok()) return;
        for (let round = 0; round < 2; round++) {
          b.faceTo(a.x);
          await b.act("startle", 380); if (!ok()) return;
          const lo = 34, hi = playMax(), far = b.x < (lo + hi) / 2 ? hi - rnd(0, 30) : lo + rnd(0, 30), dir = sign(far - b.x);
          await Promise.all([b.go(floorAt(far), { speed: "play" }),
            wait(160).then(() => ok() && a.go(() => ({ x: clamp(b.x - dir * 42 * a.k, lo, hi), y: 0 }), { speed: "chase" }))]);
          if (!ok()) return;
          a.faceTo(b.x); b.faceTo(a.x);
          await Promise.all([a.act("cheer", 520), wait(120).then(() => b.act("startle", 380))]);
          if (!ok() || Math.random() < .55) return;
          [a, b] = [b, a];
        }
      } finally { release([a, b]); }
    },
    async pounce() {                       // the fox stalks, wiggles, and mouse-pounces next to the beaver
      const cs = both(), ok = claim(cs), k = fox.k, lo = 34, hi = playMax();
      try {
        let side = sign(fox.x - beaver.x), stand = beaver.x + side * 150 * k;
        if (stand < lo || stand > hi) { side = -side; stand = beaver.x + side * 150 * k; }
        if (stand < lo || stand > hi) return;
        if (Math.abs(fox.x - stand) > 20 * k && (!await fox.go(floorAt(stand), { speed: "walk" }) || !ok())) return;
        fox.faceTo(beaver.x);
        await fox.act("wiggle", 620); if (!ok()) return;
        if (!await fox.go(floorAt(beaver.x + side * 50 * k), { lift: 96 * k, reach: 400 }) || !ok()) return;
        beaver.faceTo(fox.x);
        await beaver.act("startle", 400); if (!ok()) return;
        await Promise.all([beaver.act("slap", 560), fox.act("bow", 800)]);
      } finally { release(cs); }
    },
    async leapfrog() {                     // the fox runs up and sails over the beaver, who ducks
      const cs = both(), ok = claim(cs), k = fox.k, lo = 34, hi = playMax();
      try {
        let dir = sign(beaver.x - fox.x), to = beaver.x + dir * 80 * k;
        if (to < lo || to > hi) { dir = -dir; to = beaver.x + dir * 80 * k; }
        const from = beaver.x - dir * 150 * k;
        if (to < lo || to > hi || from < lo - 10 || from > hi + 10) return;
        if (!await fox.go(floorAt(from), { speed: "play" }) || !ok()) return;
        fox.faceTo(beaver.x); beaver.faceTo(fox.x);
        await wait(260); if (!ok()) return;
        const jump = fox.go(floorAt(to), { speed: "play", lift: 64 * k, reach: 175 * k });
        while (ok() && fox.goal && !fox.flight) await wait(30);
        if (ok() && fox.flight) beaver.act("duck", 520);
        if (!await jump || !ok()) return;
        fox.faceTo(beaver.x); beaver.faceTo(fox.x);
        await fox.act("bow", 700);
      } finally { release(cs); }
    },
    async nuzzle([a, b]) {                 // meet in the middle and touch noses
      const ok = claim([a, b]);
      try {
        const [l, r] = a.x < b.x ? [a, b] : [b, a], mid = clamp((l.x + r.x) / 2, 60, playMax() - 30);
        const met = await Promise.all([l.go(floorAt(mid - 22 * l.k), { speed: "walk" }), r.go(floorAt(mid + 22 * r.k), { speed: "walk" })]);
        if (!met.every(Boolean) || !ok()) return;
        l.faceTo(r.x); r.faceTo(l.x);
        await Promise.all([l.act("nuzzle", 1300), wait(150).then(() => r.act("nuzzle", 1150))]);
      } finally { release([a, b]); }
    },
    async zoomies() {                      // a burst of fox zoomies across the bottom of the screen
      const ok = claim([fox]), lo = 34, hi = playMax();
      try {
        for (let i = 0; i < 3; i++) {
          const to = fox.x - lo > hi - fox.x ? lo + rnd(0, 20) : hi - rnd(0, 20);
          if (!await fox.go(floorAt(to), { speed: "run" }) || !ok()) return;
        }
        fox.faceTo(beaver.x);
        await fox.act("bow", 650);
      } finally { release([fox]); }
    },
  };
  const choose = list => { let r = Math.random() * list.reduce((t, [, w]) => t + w, 0); for (const [f, w] of list) if ((r -= w) <= 0) return f; return list[0][0]; };
  async function nap() {                   // after a quiet spell they settle side by side and doze off
    napping = true;
    const cs = both(), ok = claim(cs);
    try {
      const met = await Promise.all([fox.go(floorAt(50 * fox.k), { speed: "walk" }), beaver.go(floorAt(104 * beaver.k), { speed: "walk" })]);
      if (!napping || !ok() || !met.every(Boolean)) { napping = false; return; }
      fox.faceTo(beaver.x); beaver.faceTo(fox.x);
      for (const c of cs) { c.asleep = true; c.el.classList.add("sleeping"); }
    } finally { release(cs); }
  }
  function wakeAll() {
    napping = false;
    for (const c of crew.list) {
      if (!c.asleep) continue;
      c.asleep = false; c.blinkAt = 0;
      c.el.classList.remove("sleeping", "dozing");
      setTimeout(() => { if (c.free()) c.act("stretch", 1100); }, rnd(120, 520));
    }
    crew.start();
  }
  async function director() {
    if (directing) return;
    directing = true;
    for (;;) {
      await wait(rnd(700, 1800));
      if (!crew.can()) { if (still.matches) break; continue; }
      if (performance.now() - lastInput > 25000) { if (!napping && fox.free() && beaver.free()) await nap(); continue; }
      const free = crew.list.filter(c => c.free());
      if (!free.length) continue;
      crew.start();
      const play = free.length === 2
        ? [[scenes.rest, 3], [scenes.wander, 2], [scenes.chase, 2.2], [scenes.pounce, 1.6], [scenes.nuzzle, 1.3], [scenes.leapfrog, 1.3], [scenes.zoomies, .6]]
        : [[scenes.rest, 3], [scenes.wander, 2]];
      try { await choose(play)(free); } catch { /* a scene that cannot finish simply ends */ }
    }
    directing = false;
  }
  function enter() {                       // after loading they bound in from the left edge to their spots
    for (const c of crew.list) c.size();
    if (still.matches) return placeStill();
    fox.x = -40 * fox.k; beaver.x = -100 * beaver.k;
    for (const c of crew.list) { c.y = 0; c.el.style.opacity = ""; c.draw(performance.now()); }
    crew.start();
    fox.go(floorAt(64 * fox.k), { speed: "play" }).then(ok => { if (ok) fox.faceTo(beaver.x); });
    setTimeout(() => beaver.go(floorAt(120 * beaver.k), { speed: "play" }).then(ok => { if (ok) beaver.faceTo(fox.x); }), 220);
    director();
  }

  // ---------- little props ----------
  function ripple(x, y) {
    if (still.matches) return;
    const r = div("critter-ripple");
    r.style.translate = `${x}px ${y}px`;
    layer.append(r);
    r.addEventListener("animationend", () => r.remove());
  }
  function dust(x, y, k = 1) {             // a puff where a heavy landing or a tail slap hits the ground
    if (still.matches) return;
    const d = div("critter-dust");
    d.style.translate = `${x.toFixed(1)}px ${y.toFixed(1)}px`;
    d.style.scale = String(k);
    for (let i = 0; i < 3; i++) d.append(document.createElement("i"));
    layer.append(d);
    setTimeout(() => d.remove(), 650);
  }
  function bump(target) {                  // a little button bounces; something big (a job card) gives under the paw
    if (!target || still.matches) return;
    const how = target.offsetWidth > 160 || target.offsetHeight > 60 ? "critter-press" : "critter-bump";
    target.classList.remove("critter-bump", "critter-press");
    void target.offsetWidth;
    target.classList.add(how);
    setTimeout(() => target.classList.remove(how), 700);
  }
  const visible = el => { if (!el || !el.isConnected) return null; const r = el.getBoundingClientRect(); return r.width && r.bottom > 0 && r.top < innerHeight ? r : null; };

  // ---------- what they do for you ----------
  const element = t => typeof t === "function" ? t() : t;
  // bound up onto it and press it with a paw; `contact` runs the moment the paw comes down
  async function tap(c, target, rel, contact, how) {
    if (!await c.go(spot(target, rel), how)) return false;
    const done = c.act("tap", how?.quick ? 230 : 380);
    await wait(still.matches ? 0 : how?.quick ? 55 : 150);
    ripple(c.x, floorTop() - c.y);
    bump(element(target));
    contact?.();
    await done;
    return true;
  }
  async function carry(c, from, to, label, rel) {   // pick it up (where it stands, without `from`), carry it over, throw it in
    if (from && !await c.go(spot(from, rel))) return;
    await c.act("pick", 280);
    c.hold(label);
    c.wag(.6);
    if (!await c.go(spot(to))) return c.drop();
    await c.toss(element(to));
    await c.act("cheer", 560);
  }
  const titleNear = el => (el.closest("li")?.querySelector(".t") || el.closest(".post")?.querySelector("h2")
    || document.querySelector("#pane h2"))?.textContent?.trim() || "Job";

  document.addEventListener("click", e => {
    if (!helpersOn() || booting || still.matches) return;
    const t = e.target.closest("button, a, select, input, summary");
    if (!t || t.closest("dialog")) return;
    const at = e.clientX || e.clientY ? e.clientX : null;
    setTimeout(() => react(t, at), 0);      // after the board has done its part, so its new state can be read
  }, true);

  function react(t, at) {
    const rel = el => at == null ? null : at - el.getBoundingClientRect().left;
    if (t.matches(".star")) {
      if (performance.now() - starAsked < 400) return;     // the board asked for this one (below)
      return beaver.do(() => tap(beaver, t));            // signed out: the sign-in comes up, the beaver pats the star
    }
    if (t.matches("a.row")) {
      if (performance.now() - openAsked < 400) return;     // the board asked for this one (below)
      const pane = document.getElementById("pane");
      const wide = innerWidth > 859 && pane && getComputedStyle(pane).display !== "none";
      const label = titleNear(t.querySelector(".t") || t), r = rel(t), href = t.getAttribute("href");
      // opening a job redraws the list, so the row is found again by its link
      const row = () => t.isConnected ? t : [...document.querySelectorAll("a.row")].find(a => a.getAttribute("href") === href);
      // wide screens: carry the job to the reading pane; phones: bound onto the page that opened
      return fox.do(() => wide ? carry(fox, row, pane, label, r) : tap(fox, () => document.querySelector(".reading .post h2")));
    }
    if (t.matches(".go")) {
      if (performance.now() - moveAsked < 400) return;     // the board asked for this one (below)
      const stage = (t.dataset.f || "").split("|").pop();
      const tab = document.querySelector(`.tk-tabs .stage-${CSS.escape(stage)}`);
      const label = t.closest(".tk-card")?.querySelector(".t")?.textContent?.trim() || "Job";
      return beaver.do(() => tab ? carry(beaver, t, tab, label) : tap(beaver, t));
    }
    if (t.matches(".actions a")) return fox.do(async () => { if (await tap(fox, t, rel(t))) await fox.act("cheer", 560); });
    if (t.matches("input[type=search], input[type=text]")) return;          // typing is handled below
    fox.do(() => tap(fox, t, rel(t)));
  }
  // A tap the visitor makes that waits for a paw (a star, a job card, a step on the Tracker): the board asks, holding
  // the change, and sets nothing if no helper comes (they are off, still, or the thing is off screen), so it happens at
  // once. Otherwise the helper drops whatever it is doing, dashes over in one quick leap (shorter the closer it is) and
  // presses it, and `ask.show` makes the change under its paw; then `after` runs. The visitor is waiting, so all of it
  // takes about a third of a second (the tap still feels answered at once), and the board never waits longer than `wait`.
  function press(c, ask, target, rel, after) {
    ask.wait = 650;
    c.do(async () => {
      const at = spot(target, rel)(), far = at ? Math.hypot(at.x - c.x, at.y - c.y) : 0;
      const how = { reach: 4000, quick: clamp(.13 + far / 5200, .15, .26) };
      if (!await tap(c, target, rel, () => ask.show(element(target)), how)) return ask.show();
      await after?.();
    }, true);
  }
  const ready = el => helpersOn() && !booting && !still.matches && visible(el);
  // On a device that needs it to stay smooth ("save-helpers", smooth.js) nothing waits for them: the change comes first and
  // they come after it (react).
  const slow = () => root.classList.contains("save-helpers");

  // A star (the board's "jobstar"): the beaver presses it, the star turns on (or off) under its paw, and a job starred
  // is hauled up to Starred. The list may be redrawn meanwhile, so the star is found again by its job key.
  let starAsked = 0;
  document.addEventListener("jobstar", e => {
    if (slow()) return;
    const ask = e.detail, key = ask.key;
    starAsked = performance.now();
    if (ask.cancel || !ready(ask.button)) return;   // a second tap before the paw came down: the trip ends in a pat
    const live = () => (ask.button.isConnected && ask.button.getClientRects().length ? ask.button : null)
      || [...document.querySelectorAll(".star")].find(b => b.dataset.key === key && b.getClientRects().length);
    press(beaver, ask, live, null, async () => {
      if (ask.on && ask.isOn()) await carry(beaver, live, document.getElementById("library"), "★ " + ask.title);
    });
  });

  // A job opened (the board's "jobopen"): the fox presses its card where it was tapped, the posting opens under its
  // paw, and the fox hops onto the posting's title.
  let openAsked = 0;
  document.addEventListener("jobopen", e => {
    if (slow()) return;
    const ask = e.detail, href = ask.link.getAttribute("href"), r0 = visible(ask.link);
    openAsked = performance.now();
    if (!ready(ask.link)) return;
    const row = () => (ask.link.isConnected && ask.link.getClientRects().length ? ask.link : null)
      || [...document.querySelectorAll("a.row")].find(a => a.getAttribute("href") === href && a.getClientRects().length);
    press(fox, ask, row, ask.at ? ask.at - r0.left : null, async () => {
      await wait(160);                       // the posting rises into place
      await tap(fox, () => [...document.querySelectorAll(".post h2")].find(h => visible(h)));
    });
  });

  // A step on the Tracker (the board's "jobmove": applied, an interview, an outcome): the beaver presses the button,
  // the card glides to its new stage under its paw, and the beaver picks the job up and hauls it into that stage's tab;
  // with the tabs scrolled away, after the card to its new place; if the card stayed put, it gives a little cheer.
  let moveAsked = 0;
  document.addEventListener("jobmove", e => {
    if (slow()) return;
    const ask = e.detail;
    moveAsked = performance.now();
    if (!ready(ask.button)) return;
    const live = () => ask.button.isConnected ? ask.button : document.querySelector(`[data-f="${CSS.escape(ask.f)}"]`);
    const tab = () => document.querySelector(`.tk-tabs .stage-${CSS.escape(ask.stage)}`);   // redrawn with the board
    // on screen and clear of the sticky header (where a tab can be tucked away)
    const shows = el => { const r = visible(el); return r && r.bottom > headBottom() + 8 ? r : null; };
    const card = () => document.getElementById(ask.card), top = r => r ? r.top + scrollY : null, was = top(shows(card()));
    press(beaver, ask, live, null, async () => {
      await wait(140);                       // the card is on its way to its new place
      const now = top(shows(card()));
      const to = shows(tab()) ? tab : now != null && was != null && Math.abs(now - was) > 30 ? card : null;
      if (to) await carry(beaver, null, to, ask.title);
      else await beaver.act("cheer", 560);
    });
  });

  let typingT;
  document.addEventListener("input", e => {
    if (!helpersOn() || booting || still.matches || !e.target.matches("#q")) return;
    clearTimeout(typingT);
    typingT = setTimeout(() => fox.do(async () => { if (await tap(fox, e.target)) await fox.act("sniff", 900); }), 350);
  });
  document.addEventListener("change", e => {
    if (!helpersOn() || booting || still.matches || !e.target.matches("#region, #sort, #pulseArea")) return;
    fox.do(() => tap(fox, e.target));
  });

  // ---------- the loading scene ----------
  if (booting) boot(); else enter();

  async function boot() {
    const made = document.getElementById("made");
    const ready = () => made && !/^Loading/.test(made.textContent.trim());
    const scene = div("boot");
    scene.setAttribute("role", "status");
    const title = div("boot-title", "Gathering today’s jobs");
    const line = div("boot-line");
    const stack = div("boot-stack");
    const count = div("boot-count", "");   // filled with the real number once the jobs arrive
    const msg = div("boot-msg", "Visiting employers’ career sites…");
    const stage = div("boot-stage");
    const bf = div("critter fox running"), bb = div("critter beaver running");
    const bfb = div("critter-body"), bbb = div("critter-body");
    bfb.append(drawing("fox")); bbb.append(drawing("beaver"));
    bf.append(bfb, div("critter-chip", "Nurse")); bb.append(bbb, div("critter-chip", "Analyst"));
    stage.append(line, stack, bf, bb);
    scene.append(div("boot-glow"), title, stage, count, msg);
    document.body.append(scene);
    root.classList.remove("booting");
    for (const c of [fox, beaver]) c.el.style.opacity = "0";

    const words = ["Nurse", "Analyst", "Planner", "Clerk", "Engineer", "Teacher", "Driver", "Officer", "Designer",
                   "Assistant", "Manager", "Technician", "Coordinator", "Advisor", "Paramedic", "Librarian"];
    const lines = ["Visiting employers’ career sites…", "Reading every posting…", "Sorting by closing date…",
                   "Checking Canada’s latest job numbers…", "Almost there…"];
    let n = 0, i = 0;
    const tick = setInterval(() => {
      n++;
      const card = div("boot-card");
      card.style.setProperty("--tilt", (Math.random() * 10 - 5).toFixed(1) + "deg");
      stack.append(card);
      if (stack.children.length > 7) stack.firstChild.remove();
      bf.lastChild.textContent = words[(n * 2) % words.length];
      bb.lastChild.textContent = words[(n * 2 + 1) % words.length];
      if (n % 3 === 0) msg.textContent = lines[Math.min(lines.length - 1, ++i)];
    }, still.matches ? 900 : 260);

    const t0 = performance.now();
    await new Promise(resolve => {
      if (ready()) return resolve();
      const mo = new MutationObserver(() => { if (ready()) { mo.disconnect(); resolve(); } });
      if (made) mo.observe(made, { childList: true, characterData: true, subtree: true });
      setTimeout(resolve, 5000);     // never hold the page back for long
    });
    const left = (still.matches ? 200 : 480) - (performance.now() - t0);   // long enough not to flash
    if (left > 0) await wait(left);
    clearInterval(tick);
    const jobs = +((made?.textContent.match(/\d[\d,]*/) || ["0"])[0].replace(/,/g, ""));
    msg.textContent = "Ready";
    if (jobs) {                                // count up to the real number of open jobs
      const t1 = performance.now(), span = still.matches ? 1 : 280;
      await new Promise(done => {
        const step = now => {
          const k = Math.min(1, (now - t1) / span);
          count.textContent = Math.round(jobs * (1 - (1 - k) ** 3)).toLocaleString("en-CA");
          k < 1 ? requestAnimationFrame(step) : done();
        };
        requestAnimationFrame(step);
      });
    }
    await wait(60);

    root.classList.add("revealing");
    scene.classList.add("leaving");
    booting = false;
    enter();
    await wait(still.matches ? 50 : 650);
    scene.remove();
    setTimeout(() => root.classList.remove("revealing"), 900);
  }
})();
