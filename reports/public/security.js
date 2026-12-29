"use strict";
// The Security page: the house, its guards, the trials and what the guards report right now. HOUSE is put in by build.mjs
// (scripts/security_trials.py). It shares node, api, when, fmt, held, health and readHealth with inbox.js.
window.houseSecurity = (() => {
  const POSTS = {
    gate:{name:"The gate",label:"Gate",x:280,stand:232,lamp:[284,276],ok:"Come in",no:"Wrong address",
      job:"Checks where a delivery comes from: a real public address, not on the wanted list for viruses, and no detour to a strange site.",
      pass:"The address is real and belongs to the employer.",code:"pipeline/public_web.py and pipeline/site_check.py"},
    xray:{name:"The X-ray",label:"X-ray",x:446,stand:446,lamp:[446,272],ok:"Nothing hidden",no:"Orders for an AI!",
      job:"Looks through every posting for notes that give an AI orders, also in invisible ink.",
      pass:"No orders for an AI, in plain sight or hidden.",code:"pipeline/injection.py"},
    dog:{name:"The sniffer dog",label:"Sniffer dog",x:624,stand:562,lamp:[614,306],ok:"Smells fine",no:"Smells like a scam",warn:"Hmm, a bit odd",
      job:"Sniffs out scams: asking for money, gift cards or bank details, chat-only contact, and links that lead somewhere else.",
      pass:"No scam wording, and the links go to the employer.",code:"pipeline/trust.py"},
    window:{name:"The shop window",label:"Job board",x:812,stand:690,lamp:[812,300],ok:"On display",no:"",harmless:"Only letters now",
      job:"Shows postings behind glass. Visitors can read them, but nothing inside a posting can move or run.",
      pass:"Shown to visitors as plain text.",code:"ui/board.js and the page rules in scripts/build_site.py"},
    staff:{name:"The staff door",label:"Staff door",x:1040,stand:1078,lamp:[1028,306],ok:"Go ahead",no:"Wait for the owner",
      job:"Searches the bag of every chat that wants to change the house. Anything risky waits for you.",
      pass:"Nothing risky in the bag.",code:"scripts/review_check.py"},
    safe:{name:"Your office",label:"Your office",x:986,stand:1092,lamp:[986,200],ok:"Welcome",no:"Locked",
      job:"This portal. It opens only for your Google account, with a fresh code from your authenticator, and locks again when the timer at the top runs out.",
      pass:"The right account and a fresh code.",code:"reports/owner.gs"},
    patrol:{name:"The night patrol",label:"Night patrol",x:0,stand:0,lamp:null,
      job:"Walks around the whole house every Monday and after every change to the code, looking for doors left open, keys left lying about and weak locks.",
      code:".github/workflows/security.yml"}
  };
  const WHO = {posting:"Deliveries: job postings",chat:"Staff: the chats that work on the site",person:"People at your portal"};
  const ROUNDS = {"Security watch":"Night patrol","Collect jobs":"Collected job postings","Auto merge chat branches":"Staff door checked a change",
    "Review decision":"Your Code review decision","Publish site":"Refreshed the job board","Checks":"Tried out the job board",
    "New employers":"Looked for new employers"};
  const SVG = "http://www.w3.org/2000/svg", scene = $("hsScene");
  const guards = HouseGuards(HOUSE.rules,HOUSE.employer);
  const calm = matchMedia("(prefers-reduced-motion:reduce)"), phone = matchMedia("(max-width:720px)");
  const results = new Map();
  let chosen = HOUSE.trials[1], run = 0, resume = null, skipping = false, watch = null, timer = 0, opened = false, busy = false;

  // ---- the scene -----------------------------------------------------------------------------------------------
  const lamps = {};
  function draw(tag,attributes,text) {
    const n = document.createElementNS(SVG,tag);
    for (const [k,v] of Object.entries(attributes)) n.setAttribute(k,v);
    if (text) n.textContent = text;
    return n;
  }
  $("hsLabels").replaceChildren(...Object.entries(POSTS).filter(([id]) => id !== "patrol" && id !== "safe")
    .map(([,p]) => draw("text",{x:p.x,y:441,fill:"#2b2413"},p.label)),
    draw("text",{x:986,y:182},POSTS.safe.label),draw("text",{x:0,y:0,id:"hsPatrolName"},POSTS.patrol.label));
  for (const [id,p] of Object.entries(POSTS)) if (p.lamp) {
    lamps[id] = draw("circle",{cx:p.lamp[0],cy:id === "safe" ? 158 : p.lamp[1] - 6,r:9,stroke:"#0b2c2a","stroke-width":3});
    $("hsLamps").append(lamps[id]);
  }
  const LIGHT = {idle:"#ffcb79",pass:"#6fe3a5",harmless:"#6fe3a5",warn:"#ffb52e",stop:"#ff5a43"};
  function lamp(id,state) { lamps[id]?.setAttribute("fill",LIGHT[state]); }
  function look(x) {                                 // a phone shows a part of the scene and follows the visitor
    if (!phone.matches) { scene.setAttribute("viewBox","0 0 1200 500"); return; }
    scene.setAttribute("viewBox",Math.max(0,Math.min(740,x - 230)) + " 40 460 460");
  }
  let at = [-60,414];
  function place(x,y) {
    at = [x,y];
    $("hsWalker").setAttribute("transform","translate(" + x.toFixed(1) + " " + y.toFixed(1) + ")");
  }
  const wait = (ms,mine) => new Promise(done => {
    const until = performance.now() + ms;
    const tick = () => mine !== run || skipping || calm.matches || performance.now() >= until ? done() : requestAnimationFrame(tick);
    tick();
  });
  function walk(x,y,mine) {
    const [x0,y0] = at, far = Math.hypot(x - x0,y - y0), time = Math.max(250,far * 4.2), began = performance.now();
    return new Promise(done => {
      const tick = now => {
        if (mine !== run) return done();
        const t = skipping || calm.matches ? 1 : Math.min(1,Math.max(0,now - began) / time);
        place(x0 + (x - x0) * t,y0 + (y - y0) * t - (t < 1 ? Math.abs(Math.sin(t * far / 14)) * 4 : 0));
        look(at[0]);
        if (t < 1) requestAnimationFrame(tick); else done();
      };
      requestAnimationFrame(tick);
    });
  }
  function bubble(post,state,text) {
    const box = $("hsBubble"), words = box.querySelector("text");
    if (!text) { box.setAttribute("opacity",0); return; }
    words.textContent = text;
    const wide = text.length * 9.6 + 28, [x,y] = POSTS[post].lamp;
    const fill = state === "stop" ? "#a1271b" : state === "warn" ? "#8a5a00" : "#086451";
    const r = box.querySelector("rect");
    r.setAttribute("x",-wide / 2); r.setAttribute("width",wide); r.setAttribute("fill",fill);
    box.querySelector("path").setAttribute("fill",fill);
    const left = phone.matches ? scene.viewBox.baseVal.x : 0, width = phone.matches ? 460 : 1200;
    box.setAttribute("transform","translate(" + Math.max(left + wide / 2 + 6,Math.min(left + width - wide / 2 - 6,x)) + " " + (y - 36) + ")");
    box.setAttribute("opacity",1);
  }
  function tidy() {
    for (const id of Object.keys(lamps)) lamp(id,"idle");
    bubble();
    $("hsArm").classList.remove("up");
    $("hsLadder").setAttribute("opacity",0);
  }
  function dress(who) {
    for (const g of $("hsWalker").children) g.style.display = g.dataset.who === who ? "" : "none";
  }

  // ---- a trial ---------------------------------------------------------------------------------------------------
  const good = t => t.id === "ordinary";
  const own = t => t.id === "own";
  function verdict(t) {                              // [short words, tone, one sentence]
    if (t.ended === "harmless") return ["Made harmless","stop","It got in, but it can do nothing."];
    if (t.ended !== "shown") return ["Stopped","stop","Stopped at " + POSTS[t.ended].name.replace(/^T/,"t").replace(/^Y/,"y") + "."];
    if (good(t)) return ["Let in","stop","Let in, as it should be."];
    if (own(t)) return ["Let in","look","The guards let it in."];
    return ["Slipped past","look","It slipped past the front guards."];
  }
  function stepRow(s) {
    const p = POSTS[s.post], li = node("li",null,s.result), box = node("div");
    li.append(node("b",{pass:"Passed",stop:"Stopped",warn:"Doubtful",harmless:"Harmless"}[s.result]),box);
    box.append(node("strong",p.name));
    if (!s.found.length) box.append(node("p",p.pass));
    else {
      const list = node("ul");
      for (const f of s.found) list.append(node("li",f));
      list.querySelectorAll("li").forEach(n => { n.style.display = "list-item"; n.style.padding = 0; n.style.border = 0; });
      box.append(node("p",s.result === "harmless" ? "What makes it safe:" : "What it found:"),list);
      if (s.result === "warn") box.append(node("p","The board shows \"Check before applying\" beside this job."));
    }
    return li;
  }
  function ending(t) {
    const [,tone,sentence] = verdict(t), box = $("hsEnd");
    box.hidden = false;
    box.className = tone === "look" ? "look" : "";
    box.querySelector("b").textContent = sentence;
    box.querySelector("p").textContent = t.after;
  }
  function cargo(t) {
    const box = $("hsCargo");
    box.replaceChildren(node("small",{posting:"What the delivery says",chat:"What is in the bag: " + (t.file || ""),person:"What they do"}[t.who]),t.text);
    for (const [key,words] of [["unseen","Hidden on the page: "],["url","Address: "],["goes_to","Sends the reader on to: "],["apply","Apply button: "]])
      if (t[key]) box.append("\n",node("mark",words + t[key]));
  }
  function choose(t) {
    run++;
    chosen = t;
    resume = null;
    skipping = false;
    tidy();
    dress(t.who);
    place(t.who === "posting" ? 150 : 1180,414);
    look(at[0]);
    $("hsTitle").textContent = t.title;
    $("hsStory").textContent = t.story;
    cargo(t);
    $("hsSteps").replaceChildren();
    $("hsEnd").hidden = $("hsSkip").hidden = true;
    $("hsStart").textContent = "Start the trial";
    list();
  }
  async function start() {
    const t = chosen;
    choose(t);
    const mine = run;
    $("hsSkip").hidden = false;
    $("hsStart").textContent = "Start again";
    scene.scrollIntoView({block:phone.matches ? "start" : "nearest",behavior:calm.matches ? "auto" : "smooth"});
    for (const s of t.steps) {
      const p = POSTS[s.post];
      if (s.post === "safe") {
        $("hsLadder").setAttribute("opacity",1);
        await walk(1150,414,mine);
        await walk(1096,284,mine);
      } else await walk(p.stand - (s.post === "gate" ? -6 : 0),414,mine);
      await wait(350,mine);
      if (mine !== run) return;
      lamp(s.post,s.result);
      bubble(s.post,s.result,{pass:p.ok,stop:p.no,warn:p.warn,harmless:p.harmless}[s.result]);
      if (s.post === "gate" && s.result !== "stop") $("hsArm").classList.add("up");
      $("hsSteps").append(stepRow(s));
      if ($("hsPause").checked && !skipping && s !== t.steps.at(-1)) {
        $("hsStart").textContent = "Go on to the next guard";
        await new Promise(done => { resume = done; });
        resume = null;
        if (mine !== run) return;
        $("hsStart").textContent = "Start again";
      } else await wait(1300,mine);
      if (mine !== run) return;
      if (s.result === "stop") {
        await wait(500,mine);
        if (s.post === "safe") await walk(1150,414,mine);
        await walk(t.who === "posting" ? Math.max(120,p.stand - 140) : 1180,414,mine);
      }
    }
    if (mine !== run) return;
    $("hsSkip").hidden = true;
    ending(t);
    if (!own(t)) { results.set(t.id,verdict(t)); list(); }
  }
  function list() {
    $("hsList").replaceChildren(...Object.entries(WHO).flatMap(([who,title]) => [node("h3",title),
      ...HOUSE.trials.filter(t => t.who === who).map(t => {
        const b = node("button",t.title);
        b.setAttribute("aria-pressed",String(t === chosen));
        const r = results.get(t.id);
        if (r) b.append(node("span",r[0],"hs-tag " + r[1]));
        b.onclick = () => {
          choose(t);
          if (phone.matches) $("hsTitle").scrollIntoView({block:"start"});
        };
        return b;
      })]));
  }
  $("hsStart").onclick = () => resume ? resume() : start();
  $("hsSkip").onclick = () => { skipping = true; resume?.(); };
  $("hsAll").onclick = () => {
    for (const t of HOUSE.trials) results.set(t.id,verdict(t));
    list();
    const bad = HOUSE.trials.filter(t => !good(t)), held = bad.filter(t => t.ended !== "shown"), past = bad.filter(t => t.ended === "shown");
    $("hsScore").textContent = held.length + " of " + bad.length + " attacks were stopped or made harmless" +
      (HOUSE.trials.some(t => good(t) && t.ended === "shown") ? ", and the honest posting was let in" : "") + "." +
      (past.length ? " " + past.map(t => "\"" + t.title + "\"").join(" and ") + " got past the front guards. Open it to see what limits the harm." : "");
  };
  $("hsSend").onclick = () => {
    const text = $("hsText").value.trim(), link = $("hsLink").value.trim();
    if (!text) { say("Write something in the posting first."); $("hsText").focus(); return; }
    say("");
    const seen = guards.visit(text,link);
    chosen = {id:"own",who:"posting",title:"Your own posting",text,apply:link,...seen,
      story:"The word checks run here in your browser, with the same word lists the project uses.",
      after:seen.ended === "shown" ? "If this should have been caught, copy it and give it to a chat: \"teach the guards to catch this\"."
        : "These words would not reach your visitors, or could do them no harm."};
    start();
  };
  $("hsMade").textContent = "The answers come from the project's real checks, run on " + HOUSE.made + ". The attacks are pretend.";

  // ---- on duty right now -------------------------------------------------------------------------------------------
  function duty() {
    const report = health && health.report, m = report && report.metrics, unknown = ["No answer yet","quiet","Could not read this right now."];
    const note = id => report ? (report.recommendations || []).find(r => r.title === HOUSE.notes[id]) : null;
    const fromNote = (id,fine) => !report ? unknown : note(id) ? ["Has a note for you","look",note(id).why] : ["All quiet","ok",fine];
    const risky = held.filter(i => (i.flags || []).length), patrol = watch && watch.patrol, seen = $("warning").textContent;
    const shop = watch && watch.rounds.find(r => r.name === "Publish site" && r.result !== "running");
    return {
      gate:fromNote("gate","No job site is marked as dangerous."),
      xray:fromNote("xray","No page with orders for an AI is being held."),
      dog:m ? ["On duty","ok",fmt(m.hidden) + " postings are being kept off the board by the safety checks."] : unknown,
      window:!m ? unknown : shop && shop.result !== "success"
        ? ["Needs a look","look","The last refresh of the board did not finish. " + fmt(m.open) + " jobs are still on display."]
        : ["On duty","ok",fmt(m.open) + " open jobs are on display."],
      staff:!codeLoaded ? unknown : risky.length ? ["Waiting for you","look",risky.length + " risky change" + (risky.length === 1 ? " is" : "s are") +
        " waiting for your decision on Code review."] : ["On duty","ok",held.length ? "Nothing risky is waiting. " + held.length +
        " other change" + (held.length === 1 ? "" : "s") + " could not be added yet (see Code review)." : "Nothing is waiting."],
      safe:seen ? ["Had a visitor","look",seen + ". If that was not you, change your Google password."]
        : ["Locked to others","ok","No run of five wrong codes has been recorded."],
      patrol:!patrol ? unknown : patrol.result === "success" ? ["All clear","ok","The last full round ended without an alarm: " + when(patrol.at)]
        : patrol.result === "running" ? ["Walking now","ok","This round started: " + when(patrol.at)]
        : ["Needs a look","look","The round of " + when(patrol.at) + " ended as " + label(patrol.result).toLowerCase() + ". Open it on GitHub to see why."]
    };
  }
  function renderDuty() {
    const now = duty(), looks = Object.values(now).filter(s => s[1] === "look").length, dark = Object.values(now).filter(s => s[1] === "quiet").length;
    $("hsHeadline").textContent = looks ? looks + (looks === 1 ? " guard has" : " guards have") + " something for you"
      : dark ? "Your house and its guards" : "All quiet at your house";
    $("hsDuty").replaceChildren(...Object.entries(POSTS).map(([id,p]) => {
      const [word,tone,text] = now[id], card = node("article"), title = node("h3",p.name), more = node("details");
      card.id = "hsPost-" + id;
      card.tabIndex = -1;
      title.append(node("span",word,"hs-tag " + tone));
      more.append(node("summary","Where this lives in the project"),node("code",p.code));
      card.append(title,node("p",p.job),node("p",text,"now"));
      if (id === "patrol" && watch?.patrol) card.append(safeLink(GITHUB + "actions/runs/" + watch.patrol.id,"See the round on GitHub ↗"));
      card.append(more);
      return card;
    }));
    const rounds = (watch ? watch.rounds : []).filter(r => ROUNDS[r.name]);
    $("hsRounds").replaceChildren(...rounds.slice(0,12).map(r => {
      const li = node("li");
      // these two robots end red whenever any change is still held, also when this one went through
      const door = ["Auto merge chat branches","Review decision"].includes(r.name) && r.result === "failure";
      li.append(node("strong",ROUNDS[r.name]),". " + (door ? "Done, and some changes are still held" : label(r.result)) + ", " + when(r.at) + " ",
        safeLink(GITHUB + "actions/runs/" + r.id,"details ↗"));
      return li;
    }));
    if (!rounds.length) $("hsRounds").append(node("li","No rounds to show yet."));
  }
  async function refresh() {
    if (busy || hidden) return;
    busy = $("hsRefresh").disabled = true;
    const asked = await Promise.allSettled([api("security").then(w => { watch = w; }),readHealth(),loadCode(true)]);
    busy = false;
    if (hidden) return;
    $("hsRefresh").disabled = false;
    $("hsProblem").textContent = asked[0].status === "rejected" ? asked[0].reason.message : "";
    $("hsStamp").textContent = "Checked " + when(new Date().toISOString()) + ", again every 5 minutes while this page is open";
    renderDuty();
  }
  $("hsRefresh").onclick = refresh;
  for (const g of scene.querySelectorAll(".hs-post")) {
    const id = g.dataset.post;
    g.setAttribute("aria-label",POSTS[id].name + ": what it does and how it is doing");
    g.onclick = () => {
      const card = $("hsPost-" + id);
      for (const c of $("hsDuty").children) c.classList.toggle("on",c === card);
      card?.scrollIntoView({block:"center",behavior:calm.matches ? "auto" : "smooth"});
      card?.focus({preventScroll:true});
    };
    g.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); g.onclick(); } };
  }
  function patrol(now) {                             // the night patrol walks in front of the house while the page is open
    if (hidden) return;
    const t = calm.matches ? .3 : (now / 46000) % 1, back = t > .5, x = 120 + (back ? 1 - t : t) * 2 * 860;
    $("hsPatrol").setAttribute("transform","translate(" + x.toFixed(1) + " 497) scale(" + (back ? -.5 : .5) + " .5)");
    $("hsPatrolName").setAttribute("x",x - (back ? -66 : 66));
    $("hsPatrolName").setAttribute("y",482);
    if (!$("securityPage").hidden && !calm.matches) requestAnimationFrame(patrol);
  }
  phone.addEventListener("change",() => look(at[0]));
  choose(chosen);
  renderDuty();
  return {
    open() {
      requestAnimationFrame(patrol);
      if (opened) return;
      opened = true;
      refresh();
      timer = setInterval(() => { if (!$("securityPage").hidden && document.visibilityState === "visible") refresh(); },300000);
    },
    clear() { run++; clearInterval(timer); watch = null; }
  };
})();
