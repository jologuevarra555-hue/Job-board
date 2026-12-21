// The new look's two helpers, a fox and a beaver, and the loading scene they star in.
//  * Loading: while the jobs load, the pair haul job cards onto a growing stack; when the board is ready the scene
//    shrinks into their den in the corner and the page rises into place.
//  * Afterwards they act out what you do: open a job and the fox carries the page to the reading pane; star one and the
//    beaver hauls it to Starred; move a job along in the Tracker and the beaver carries it to its new stage; pick a
//    province and the beaver plants a flag on it; any other button gets a tap from the fox.
// They are decoration: aria-hidden, never in the way of the pointer, off with one tap (remembered), and still for
// people who ask for reduced motion.
(() => {
  "use strict";
  const root = document.documentElement;
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const NS = "http://www.w3.org/2000/svg";
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const store = { get: k => { try { return localStorage.getItem(k); } catch { return null; } },
                  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* storage off */ } } };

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

  // ---------- a helper ----------
  class Critter {
    constructor(kind, layer) {
      this.kind = kind;
      this.el = div("critter " + kind);
      this.body = div("critter-body");
      this.body.append(drawing(kind));
      this.el.append(this.body);
      layer.append(this.el);
      this.x = 0; this.y = 0; this.face = 1; this.queue = Promise.resolve(); this.pending = 0;
    }
    place(x, y) { this.x = x; this.y = y; this.el.style.translate = `${x - 32}px ${y - 48}px`; }
    look(dir) { this.face = dir; this.body.style.scale = `${dir} 1`; }
    async run(x, y, speed = 1) {
      x = Math.max(24, Math.min(innerWidth - 24, x)); y = Math.max(56, Math.min(innerHeight - 4, y));
      const dist = Math.hypot(x - this.x, y - this.y);
      if (dist < 4) return;
      this.look(x < this.x ? -1 : 1);
      if (still.matches) { this.place(x, y); return; }
      const dur = Math.max(320, Math.min(1100, dist / (1.1 * speed)));
      const hop = Math.min(60, dist * .18);
      this.el.classList.add("running");
      const from = `${this.x - 32}px ${this.y - 48}px`, to = `${x - 32}px ${y - 48}px`;
      const mid = `${(this.x + x) / 2 - 32}px ${Math.min(this.y, y) - 48 - hop}px`;
      await this.el.animate([{ translate: from }, { translate: mid, offset: .5 }, { translate: to }],
        { duration: dur, easing: "cubic-bezier(.45,.05,.35,1)" }).finished.catch(() => {});
      this.place(x, y);
      this.el.classList.remove("running");
    }
    async act(cls, ms = 420) {
      this.el.classList.add(cls);
      await wait(still.matches ? 150 : ms);
      this.el.classList.remove(cls);
    }
    // jobs run one after another; if the visitor clicks faster than the helper can run, the oldest wait is skipped
    do(task) {
      if (this.pending > 1) return;
      this.pending++;
      this.el.classList.remove("sleeping");
      this.queue = this.queue.then(task).catch(() => {}).finally(() => { this.pending--; this.homeSoon(); });
    }
    homeSoon() {
      clearTimeout(this.homeT);
      this.homeT = setTimeout(() => { if (!this.pending) { this.pending++; this.queue = this.queue.then(() => this.home(.6)).finally(() => this.pending--); } }, 1400);
    }
    async home(speed = 1) {
      const [x, y] = den.spot(this.kind);
      await this.run(x, y, speed);
      this.look(1);
    }
  }

  // ---------- the den, where they wait ----------
  const layer = div("critters");
  layer.setAttribute("aria-hidden", "true");
  const den = {
    el: div("den"),
    spot: kind => [kind === "fox" ? 54 : 108, innerHeight - 14],
  };
  const toggle = document.createElement("button");
  toggle.type = "button";
  toggle.className = "den-toggle";
  const fox = new Critter("fox", layer), beaver = new Critter("beaver", layer);
  const helpersOn = () => store.get("helpers") !== "off";
  function setHelpers(on) {
    store.set("helpers", on ? "on" : "off");
    root.classList.toggle("helpers-off", !on);
    toggle.textContent = on ? "Hide helpers" : "Show helpers";
    toggle.setAttribute("aria-pressed", String(!on));
  }
  toggle.addEventListener("click", e => { e.stopPropagation(); setHelpers(!helpersOn()); });
  document.body.append(layer, toggle);
  setHelpers(helpersOn());
  for (const c of [fox, beaver]) c.place(...den.spot(c.kind));
  addEventListener("resize", () => { for (const c of [fox, beaver]) if (!c.pending) c.place(...den.spot(c.kind)); });

  // they nod off when nothing happens for a while
  let idleT;
  const wake = () => { clearTimeout(idleT); for (const c of [fox, beaver]) c.el.classList.remove("sleeping");
    idleT = setTimeout(() => { for (const c of [fox, beaver]) if (!c.pending) c.el.classList.add("sleeping"); }, 25000); };
  addEventListener("pointermove", wake, { passive: true });
  addEventListener("keydown", wake);
  wake();

  // ---------- little props ----------
  function ripple(x, y) {
    if (still.matches) return;
    const r = div("critter-ripple");
    r.style.translate = `${x}px ${y}px`;
    layer.append(r);
    r.addEventListener("animationend", () => r.remove());
  }
  function chip(label) {
    const c = div("critter-chip", label.length > 26 ? label.slice(0, 25) + "…" : label);
    return c;
  }
  function bump(target) {
    if (!target || still.matches) return;
    target.classList.remove("critter-bump");
    void target.offsetWidth;
    target.classList.add("critter-bump");
    setTimeout(() => target.classList.remove("critter-bump"), 700);
  }
  const center = r => [r.left + r.width / 2, r.top + r.height / 2];
  const feet = r => [r.left + Math.min(r.width / 2, 40), Math.min(innerHeight - 4, r.bottom + 6)];
  const visible = el => { if (!el) return null; const r = el.getBoundingClientRect(); return r.width && r.bottom > 0 && r.top < innerHeight ? r : null; };

  // ---------- what they do ----------
  async function tap(c, target, at) {
    const r = visible(target);
    if (!r) return;
    await c.run(...feet(r));
    c.act("tapping");
    ripple(...(at || center(r)));
    bump(target);
    await wait(380);
  }
  async function carry(c, fromEl, toEl, label) {
    const a = visible(fromEl);
    if (!a) return;
    await c.run(...feet(a));
    const load = chip(label);
    c.el.append(load);
    await c.act("lifting", 260);
    const b = visible(toEl);
    if (b) await c.run(...feet(b));
    load.classList.add("dropping");
    const [tx, ty] = b ? center(b) : [c.x, c.y - 40];
    if (!still.matches) await load.animate([{ translate: "0 0", scale: 1, opacity: 1 },
      { translate: `${tx - c.x}px ${ty - c.y + 30}px`, scale: .2, opacity: 0 }],
      { duration: 380, easing: "cubic-bezier(.5,0,.75,0)" }).finished.catch(() => {});
    load.remove();
    if (b) { ripple(tx, ty); bump(toEl); }
    c.act("cheer", 500);
    await wait(300);
  }
  async function plant(c, tile) {
    const r = visible(tile);
    if (!r) return;
    await c.run(...feet(r));
    layer.querySelector(".critter-flag")?.remove();
    const f = div("critter-flag");
    f.style.translate = `${r.left + r.width - 10}px ${r.top - 6}px`;
    layer.append(f);
    c.act("tapping");
    ripple(...center(r));
    await wait(400);
    clearTimeout(plant.t);
    plant.t = setTimeout(() => f.classList.add("gone"), 4000);
  }
  const titleNear = el => (el.closest("li")?.querySelector(".t") || el.closest(".post")?.querySelector("h2")
    || document.querySelector("#pane h2"))?.textContent?.trim() || "Job";

  document.addEventListener("click", e => {
    if (!helpersOn() || booting) return;
    const t = e.target.closest("button, a, select, input, summary");
    if (!t || t.closest("dialog") || t === toggle) return;
    const at = e.clientX || e.clientY ? [e.clientX, e.clientY] : null;
    if (t.matches(".star")) t.dataset.was = t.getAttribute("aria-pressed");
    setTimeout(() => react(t, at), 0);      // after the board has done its part, so its new state can be read
  }, true);

  function react(t, at) {
    if (t.matches(".star")) {
      // The star may change a moment later (after the account saves it), and the list may be redrawn,
      // so look for the button again by its job key and carry only once it really turned on.
      const key = t.dataset.key, was = t.dataset.was, label = titleNear(t);
      const live = () => [...document.querySelectorAll(".star")].find(b => b.dataset.key === key) || t;
      const started = Date.now();
      const settle = () => {
        const now = live().getAttribute("aria-pressed");
        if (now !== was || Date.now() - started > 900) {
          const b = live();
          beaver.do(() => now === "true" && was !== "true"
            ? carry(beaver, b, document.getElementById("library"), "★ " + label) : tap(beaver, b, at));
        } else setTimeout(settle, 120);
      };
      return settle();
    }
    if (t.matches("a.row")) {
      const pane = document.getElementById("pane");
      const wide = visible(pane) && getComputedStyle(pane).display !== "none" && innerWidth > 859;
      return fox.do(() => wide ? carry(fox, t, pane, titleNear(t.querySelector(".t") || t)) : tap(fox, t, at));
    }
    if (t.matches(".go")) {
      const stage = (t.dataset.f || "").split("|").pop();
      const tab = document.querySelector(`.tk-tabs .stage-${CSS.escape(stage)}`);
      const card = t.closest(".tk-card");
      const label = card?.querySelector(".t")?.textContent?.trim() || "Job";
      return beaver.do(() => tab ? carry(beaver, t, tab, label) : tap(beaver, t, at));
    }
    if (t.matches(".tile")) return beaver.do(() => plant(beaver, t));
    if (t.matches(".pulse-go")) return fox.do(() => carry(fox, t, document.getElementById("results"), t.textContent.replace("→", "").trim()));
    if (t.matches(".actions a")) return fox.do(async () => { await tap(fox, t, at); await fox.act("cheer", 600); });
    if (t.matches("input[type=search], input[type=text]")) return;          // typing is handled below
    fox.do(() => tap(fox, t, at));
  }
  let typingT;
  document.addEventListener("input", e => {
    if (!helpersOn() || booting || !e.target.matches("#q")) return;
    clearTimeout(typingT);
    typingT = setTimeout(() => fox.do(async () => { await tap(fox, e.target); await fox.act("sniffing", 900); }), 350);
  });
  document.addEventListener("change", e => {
    if (!helpersOn() || booting || !e.target.matches("#region, #sort, #pulseArea")) return;
    fox.do(() => tap(fox, e.target));
  });
  document.addEventListener("pulse:area", e => {
    if (helpersOn() && !booting && e.detail.tile) beaver.do(() => plant(beaver, e.detail.tile));
  });

  // ---------- the loading scene ----------
  let booting = root.classList.contains("booting");
  if (booting) boot();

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
    }, still.matches ? 900 : 420);

    const t0 = performance.now();
    await new Promise(resolve => {
      if (ready()) return resolve();
      const mo = new MutationObserver(() => { if (ready()) { mo.disconnect(); resolve(); } });
      if (made) mo.observe(made, { childList: true, characterData: true, subtree: true });
      setTimeout(resolve, 9000);     // never hold the page back for long
    });
    const left = (still.matches ? 300 : 1600) - (performance.now() - t0);
    if (left > 0) await wait(left);
    clearInterval(tick);
    const jobs = +((made?.textContent.match(/\d[\d,]*/) || ["0"])[0].replace(/,/g, ""));
    msg.textContent = "Ready";
    if (jobs) {                                // count up to the real number of open jobs
      const t1 = performance.now(), span = still.matches ? 1 : 650;
      await new Promise(done => {
        const step = now => {
          const k = Math.min(1, (now - t1) / span);
          count.textContent = Math.round(jobs * (1 - (1 - k) ** 3)).toLocaleString("en-CA");
          k < 1 ? requestAnimationFrame(step) : done();
        };
        requestAnimationFrame(step);
      });
    }
    await wait(still.matches ? 100 : 450);

    root.classList.add("revealing");
    scene.classList.add("leaving");
    for (const c of [fox, beaver]) { c.el.style.opacity = ""; c.el.classList.add("arriving"); }
    await wait(still.matches ? 50 : 900);
    scene.remove();
    booting = false;
    setTimeout(() => { root.classList.remove("revealing"); for (const c of [fox, beaver]) c.el.classList.remove("arriving"); }, 1400);
  }
})();
