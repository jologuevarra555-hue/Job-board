"use strict";
const $ = id => document.getElementById(id);
let reports = [], selected, hidden = false, token, deadline = 0, ticking;
const say = text => { $("message").textContent = text; };
function api(action, data={}) {
  return new Promise((resolve,reject) => {
    google.script.run.withSuccessHandler(value => {
      if (!hidden && !expired()) resolve(value);
    }).withFailureHandler(err => {
      if (hidden || expired()) return;
      if (err.message.includes("Locked")) return hide();
      reject(Error(err.message || "Could not reach Google Sheets."));
    }).review(action,JSON.parse(JSON.stringify({...data,token})));
  });
}
function expired() {
  if (deadline && Date.now() >= deadline) { hide(); return true; }
  return false;
}
function hide() {
  if (hidden) return;
  hidden = true;
  clearInterval(ticking);
  const previous = token;
  token = selected = null;
  reports = [];
  health = healthRequest = null;
  window.jobSources?.clear();
  window.employerSwitches?.clear();
  window.houseSecurity?.clear();
  $("desk").hidden = $("session").hidden = true;
  $("timerNote").textContent = "";
  $("desk").replaceChildren();
  $("gate").replaceChildren("Locked. Reopen the inbox to verify again.");
  $("gate").hidden = false;
  say("");
  if (previous) google.script.run.withFailureHandler(()=>{}).review("lock",{token:previous});
}
$("lock").onclick = hide;
// The lock timer. The server keeps its own end time, so the countdown only starts again once the server has agreed.
// Counting from when the request was sent keeps the page from showing more time than the server gives.
function startTimer(minutes,from) {
  deadline = from + minutes*60000;
  if (![...$("minutes").options].some(o => o.value === String(minutes)))
    $("minutes").add(new Option(minutes + " minutes",minutes));
  $("minutes").value = String(minutes);
  $("timerNote").textContent = "";
  clearInterval(ticking);
  ticking = setInterval(tick,1000);
  tick();
}
function tick() {
  if (hidden || expired()) return;
  const seconds = Math.ceil((deadline-Date.now())/1000), two = n => String(n).padStart(2,"0");
  const hours = Math.floor(seconds/3600), minutes = Math.floor(seconds/60)%60;
  $("left").textContent = (hours ? hours + ":" + two(minutes) : minutes) + ":" + two(seconds%60);
  const soon = seconds <= 120;
  $("timer").classList.toggle("soon",soon);
  if (soon && !$("timerNote").textContent)
    $("timerNote").textContent = "Less than 2 minutes left. Press Reset timer to stay in, and save any notes.";
}
async function extend(minutes) {
  const from = Date.now(), before = $("minutes").dataset.saved;
  $("extend").disabled = $("minutes").disabled = true;
  try {
    const got = await api("extend",minutes ? {minutes} : {});
    startTimer(got.minutes,from);
    $("minutes").dataset.saved = got.minutes;
    say("");
  } catch (e) {
    $("minutes").value = before;
    say("The timer was not changed. " + e.message);
  } finally { $("extend").disabled = $("minutes").disabled = false; }
}
$("extend").onclick = () => extend();
$("minutes").onchange = () => extend(Number($("minutes").value));
window.addEventListener("pagehide",hide);
document.addEventListener("visibilitychange",expired);
const randomHex = n => Array.from(crypto.getRandomValues(new Uint8Array(n)),
  b=>b.toString(16).padStart(2,"0")).join("");
function conceal() {
  $("seed").textContent = "";
  $("pair").hidden = true;
}
$("conceal").onclick = conceal;
function showGate({enroll,pending}) {
  $("enroll").hidden = !enroll;
  $("verify").hidden = enroll && !pending;
  $("unlock").disabled = false;
  if (pending) {
    $("instructions").textContent = "Finish setup with the code from your app. Restart only if you lost the key.";
    $("begin").textContent = "Restart setup with a new key";
  }
  $("begin").onclick = async () => {
    if (pending && !confirm("Replace the unfinished setup key? Codes from that key will stop working.")) return;
    conceal();
    say("");
    $("begin").disabled = $("unlock").disabled = true;
    try {
      const secret = randomHex(20);
      await api("begin",{secret,replace:pending});
      const bits = [...secret].map(d=>parseInt(d,16).toString(2).padStart(4,"0")).join("");
      $("seed").textContent = bits.match(/.{5}/g).map(b=>"ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"[parseInt(b,2)]).join("");
      $("pair").hidden = false;
      $("code").value = "";
      showGate({enroll:true,pending:true});
    } catch (e) { say(e.message); }
    finally { if (!hidden) $("begin").disabled = $("unlock").disabled = false; }
  };
}
api("setup").then(showGate).catch(e=>say(e.message));
$("verify").onsubmit = async e=>{
  e.preventDefault();
  $("unlock").disabled = true;
  $("begin").disabled = true;
  conceal();
  const code = $("code").value.replace(" ","");
  $("code").value = "";
  token = randomHex(32);
  const started = Date.now();
  try {
    const {warning,minutes} = await api("unlock",{code});
    startTimer(minutes,started);
    $("minutes").dataset.saved = minutes;
    if (hidden) return;
    $("gate").replaceChildren();
    $("gate").hidden = true;
    $("desk").hidden = $("session").hidden = false;
    if (warning) $("warning").textContent = "Five failed verification attempts on " + new Date(warning).toLocaleString();
    refresh();
    loadCode(true);                       // shows how many changes are waiting on the Code review tab
    loadPostings();                       // whether visitors see your jobs
    loadHealth(true);                     // and how many employers need attention
  } catch (err) { say(err.message); $("begin").disabled = $("unlock").disabled = false; }
};
const stamp = r => (r.kind === "job" ? "Job" : "Website") + " · " + new Date(r.created).toLocaleString();
const subject = r => r.job ? r.title + " · " + r.employer : "Job Finder";
function show(r) {
  selected = r;
  $("review").hidden = !r;
  $("saved").textContent = "";
  if (!r) return;
  $("stamp").textContent = "#" + r.id + " · " + stamp(r);
  $("subject").textContent = subject(r);
  $("reason").textContent = r.reason;
  $("body").textContent = r.details || "No additional details.";
  $("link").hidden = !r.job;
  $("link").href = "https://jologuevarra555-hue.github.io/Job-board/#/job/" + encodeURIComponent(r.job);
  $("notes").value = r.notes;
  $("state").value = r.status;
}
function render() {
  const term = $("search").value.trim().toLowerCase();
  const rows = reports.filter(r => (!$("kind").value || r.kind === $("kind").value) &&
    (!$("status").value || r.status === $("status").value) &&
    [subject(r),r.reason,r.details,r.notes].join(" ").toLowerCase().includes(term));
  $("counts").textContent = rows.length + " shown · " + reports.length + " total · " +
    reports.filter(r => r.status === "New").length + " new";
  if (!selected || !rows.includes(selected)) show(rows[0]);
  $("queue").replaceChildren(...rows.map(r => {
    const button = document.createElement("button");
    button.setAttribute("aria-pressed", String(r === selected));
    const label = document.createElement("small"), title = document.createElement("span");
    label.textContent = r.status + " · " + stamp(r);
    title.textContent = subject(r);
    button.append(label,r.reason,title);
    button.onclick = () => {
      if (!discard()) return;
      show(r);
      for (const b of $("queue").children) b.setAttribute("aria-pressed", String(b === button));
    };
    return button;
  }));
  if (!rows.length) $("queue").textContent = reports.length ? "No matching reports." : "No reports yet.";
}
function discard() {
  return !selected || ($("notes").value === selected.notes && $("state").value === selected.status) ||
    confirm("Discard unsaved changes?");
}
async function refresh() {
  if (!discard()) return;
  $("refresh").disabled = true;
  say("Loading reports…");
  try {
    const all = [];
    do {
      const {results,flood} = await api("list",{before:all.at(-1)?.id});
      if (flood) $("flood").textContent = "Report traffic reached a submission limit on " + new Date(flood).toLocaleString();
      all.push(...results);
      if (results.length < 100) break;
    } while (true);
    reports = all;
    render();
    say("");
  } catch (e) { say(e.message); }
  finally { if (!hidden) $("refresh").disabled = false; }
}
$("refresh").onclick = refresh;
for (const id of ["search","kind","status"]) {
  let last = "";
  $(id).oninput = () => {
    if (!discard()) { $(id).value = last; return; }
    last = $(id).value;
    render();
  };
}
$("save").onclick = async () => {
  const row = selected;
  $("save").disabled = true;
  try {
    const updated = await api("update",{id:row.id,version:row.version,status:$("state").value,notes:$("notes").value});
    Object.assign(row,updated);
    render();
    if (selected === row) $("saved").textContent = "Changes saved.";
    else say("Saved report #" + row.id);
  } catch (e) { $("saved").textContent = e.message; }
  finally { if (!hidden) $("save").disabled = false; }
};
$("copy").onclick = async () => {
  const r = selected;
  try {
    await navigator.clipboard.writeText(["Visitor report #" + r.id,stamp(r),r.reason,subject(r),
      r.job && $("link").href,"Visitor comments (unverified):",r.details].filter(Boolean).join("\n"));
    $("saved").textContent = "Issue copied without private notes.";
  } catch { $("saved").textContent = "Clipboard unavailable. Select the report text to copy."; }
};

// ---- Code review page: chat changes the merge robot held back -----------------------------------------------------
const rejected = new Set();                 // sent from this page: gone from the list at once, also if GitHub's copy is a little older
let held = [], heldSelected = null, canDecide = false, codeLoaded = false;
const GITHUB = "https://github.com/jologuevarra555-hue/Job-board/";
const node = (tag, text, cls) => {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text;
  if (cls) n.className = cls;
  return n;
};
const PAGES = {reports:["tabReports","reportsPage"],postings:["tabPostings","postingsPage"],code:["tabCode","codePage"],health:["tabHealth","healthPage"],
  sources:["tabSources","sourcesPage"],security:["tabSecurity","securityPage"]};
function page(which) {
  for (const [name,[tab,box]] of Object.entries(PAGES)) {
    $(box).hidden = name !== which;
    $(tab).setAttribute("aria-pressed", String(name === which));
  }
  if (which === "code" && !codeLoaded) loadCode();
  if (which === "postings") { loadPostings(); window.employerSwitches.open(); }
  if (which === "sources") window.jobSources.open();
  if (which === "security") window.houseSecurity.open();
  if (which === "health") {
    if (!health) loadHealth();
    else if (!healthRendered) renderHealth();
  }
}
for (const name of Object.keys(PAGES)) $(PAGES[name][0]).onclick = () => page(name);
async function loadCode(quiet) {
  $("codeRefresh").disabled = true;
  if (!quiet) say("Loading held changes…");
  try {
    const queue = await api("code");
    held = queue.items.filter(i => !rejected.has(i.branch + " " + i.sha));
    canDecide = queue.canDecide;
    codeLoaded = true;
    $("codeCount").textContent = held.length ? String(held.length) : "";
    $("codeMade").textContent = queue.made ? "Last looked: " + new Date(queue.made).toLocaleString() : "";
    renderCode();
    if (!quiet) say("");
  } catch (e) { if (!quiet) say(e.message); else $("codeCount").textContent = "!"; }
  finally { if (!hidden) $("codeRefresh").disabled = false; }
}
$("codeRefresh").onclick = () => loadCode();
// The owner asked for this page to be calm and to read as if explained to a young child (2026-12-31): one change at a time, short
// questions where "yes" is the safe answer, and everything technical folded away. The words come from scripts/review_check.py.
function renderCode() {
  if (!heldSelected || !held.some(i => i.branch === heldSelected.branch && i.sha === heldSelected.sha))
    heldSelected = held[0] || null;
  $("codeIntro").textContent = !held.length ? "All done. Nothing needs you right now." :
    held.length === 1 ? "One thing needs you. Take your time." : held.length + " things need you. We go one by one. Take your time.";
  showHeld(heldSelected);
}
const YES = "Yes, add it", NO = "No, throw it away", ASK = "Copy a message for a chat";
// What the owner pastes into a chat. Only the branch name (checked) goes in: a change's own words could carry orders for that chat.
function askText(i) {
  if (!/^chat\/[A-Za-z0-9._\/-]{1,120}$/.test(i.branch)) return "Please look at the changes waiting in Code review and explain them in very easy words.";
  return "In Job-board, the branch " + i.branch + " is waiting in Code review. " + (i.can_accept || i.kind === "workflow"
    ? "Please read what it changes. Do not change or merge anything. Tell me in very easy words: what does it do, is it safe, and should I say yes or no?"
    : "The robot could not add it. Please find out why, tell me in very easy words, then fix it and save it again.");
}
function showHeld(i) {
  const box = $("codeItem");
  box.hidden = !i;
  if (!i) return box.replaceChildren();
  const flags = i.flags || [], careful = flags.some(f => f.level === "danger"), parts = [];
  if (held.length > 1) {
    const at = held.findIndex(h => h.branch === i.branch && h.sha === i.sha), turn = node("div", null, "turn");
    const step = (label, to) => {
      const b = node("button", label);
      b.disabled = !held[to];
      b.onclick = () => { heldSelected = held[to]; renderCode(); };
      return b;
    };
    turn.append(step("Back", at - 1), node("span", (at + 1) + " of " + held.length), step("Next", at + 1));
    parts.push(turn);
  }
  parts.push(node("h2", i.title), node("p", i.summary));
  if (i.subject) parts.push(node("h3", "What the chat says it did"), node("p", "“" + i.subject + "”"));
  for (const [head,text] of Array.isArray(i.note?.parts) ? i.note.parts : []) parts.push(node("h3", String(head)), node("p", String(text)));     // the weekly helper's note
  if (flags.length) {
    parts.push(node("h3", "Why the robot stopped it"));
    for (const f of flags) {
      const p = node("p");
      p.append(node("strong", f.title + ". "), f.why);
      parts.push(p);
    }
  }
  const questions = [...new Set(flags.map(f => f.check))];
  if (i.can_accept && questions.length) {
    const list = node("ul");
    for (const q of questions) list.append(node("li", q));
    parts.push(node("h3", "Ask yourself"), list);
  }
  parts.push(node("h3", "What to do"));
  if (i.can_accept) {
    if (careful) parts.push(node("p", "Be careful with this one. Ask a chat to look at it first."));
    const list = node("ul");
    for (const [when, then] of [[questions.length > 1 ? "Yes to every question?" : "Yes?", "Press “" + YES + "”."],
        ["No?", "Press “" + NO + "”."], ["Not sure?", "Press “" + ASK + "” and paste it in a chat. It is OK to wait."]]) {
      const li = node("li");
      li.append(node("strong", when + " "), then);
      list.append(li);
    }
    parts.push(list);
  } else parts.push(node("p", "Press “" + ASK + "” and paste it in a chat. It is OK to wait."));

  const status = node("p", i.sent || "");
  status.setAttribute("role", "status");
  const row = node("div", null, "decide");
  const ask = node("button", ASK);
  ask.onclick = async () => {
    try { await navigator.clipboard.writeText(askText(i)); status.textContent = "Copied. Now paste it in a chat."; }
    catch { status.textContent = "Copy this and paste it in a chat: " + askText(i); }
  };
  const no = node("button", NO, "reject");
  no.onclick = () => decide(i, "reject", status, row);
  if (canDecide && i.can_accept) {
    const ok = node("button", YES);
    ok.onclick = () => decide(i, "accept", status, row);
    (careful ? ask : ok).className = "primary";          // the green button is the safest next step
    row.append(...careful ? [ask, ok, no] : [ok, no, ask]);
  } else {
    ask.className = "primary";
    row.append(ask, ...canDecide ? [no] : []);
  }
  if (i.sent) for (const b of row.querySelectorAll("button")) b.disabled = true;
  parts.push(row, status);
  if (!canDecide) parts.push(node("p", "The Yes and No buttons are not set up yet. Ask a chat to help you add GITHUB_REVIEW_TOKEN."));
  parts.push(technical(i, flags));
  box.replaceChildren(...parts);
}
// Everything a chat or a programmer needs, closed until it is asked for
function technical(i, flags) {
  const more = node("details");
  more.append(node("summary", "Computer details (you can skip this)"), node("p", i.branch + " · " + i.sha.slice(0, 7)));
  for (const f of flags) {
    const list = node("ul", null, "files evidence-list");
    for (const e of f.evidence || []) {
      const li = node("li", e.file + (e.line ? " line " + e.line : ""));
      if (e.text) li.append(" ", node("code", e.text));
      list.append(li);
    }
    more.append(node("h4", f.title + (f.level === "danger" ? " (be careful)" : "")), node("p", f.advice), list);
  }
  if ((i.details || []).length) more.append(node("h4", "What the robot wrote down"), node("div", i.details.join("\n"), "details"));
  if ((i.files || []).length) {
    const files = node("ul", null, "files");
    for (const f of i.files) files.append(node("li", f));
    if (i.more_files) files.append(node("li", "and " + i.more_files + " more"));
    more.append(node("h4", "Files changed"), files);
  }
  const links = node("p");
  for (const [url, label] of [[i.changes_url, "See the exact changes on GitHub ↗"],
      [i.kind === "workflow" ? i.pr_url : "", "Open on GitHub to merge it yourself ↗"]]) {
    if (typeof url !== "string" || !url.startsWith(GITHUB)) continue;
    const a = node("a", label);
    a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer";
    links.append(a, " ");
  }
  more.append(links);
  return more;
}
async function decide(i, decision, status, row) {
  const question = decision === "accept"
    ? "Add this change to your site? The robot tests it one more time first."
    : "Throw this change away? You cannot get it back. Your site stays the same.";
  if (!confirm(question)) return;
  for (const b of row.querySelectorAll("button")) b.disabled = true;
  status.textContent = "Telling the robot…";
  try {
    await api("decide", {decision, branch: i.branch, sha: i.sha});
    if (decision === "reject") {
      rejected.add(i.branch + " " + i.sha);
      held = held.filter(h => !rejected.has(h.branch + " " + h.sha));
      $("codeCount").textContent = held.length ? String(held.length) : "";
      renderCode();
      say("Done. It is thrown away. Your site stays the same.");
      return;
    }
    i.sent = "You said yes. The robot is testing it now. Press Refresh in about 5 minutes.";
    status.textContent = i.sent;
  } catch (e) {
    status.textContent = e.message;
    for (const b of row.querySelectorAll("button")) b.disabled = false;
  }
}

// ---- Show or hide jobs: one switch for every posting on the site ---------------------------------------------------
let postingsTimer = 0, postingsTurn = 0;
function showPostings({ready,live,hidden:off}) {
  const seen = {yes:"Visitors can see your job postings",no:"Your job postings are hidden"}[live];
  const moving = ready && live && off !== (live === "no");
  const title = moving ? (off ? "Hiding your job postings…" : "Bringing your job postings back…") :
    seen || (ready ? (off ? "Set to hidden" : "Set to showing") : "The switch is not set up yet");
  const text = !ready ? "To use this switch, add SOURCE_VARIABLE_TOKEN in the dashboard's Script properties (see the setup guide)." :
    moving ? "This usually takes 5 to 10 minutes. This page checks again by itself." + (off ? " Until then visitors still see your jobs." : "") :
    !live ? "Your site could not be checked just now, so this shows only what you chose. Press Refresh in a few minutes." : "";
  if ($("postingsTitle").textContent !== title) $("postingsTitle").textContent = title;
  $("postingsText").textContent = text;
  $("postingsState").classList.toggle("danger",ready && off);
  $("postingsMark").textContent = ready && off ? "Hidden" : "";
  $("postingsHide").hidden = !ready || off;
  $("postingsShow").hidden = !ready || !off;
  clearTimeout(postingsTimer);
  if (moving) postingsTimer = setTimeout(() => { if (!hidden && !$("postingsPage").hidden) loadPostings(); },30000);
}
async function loadPostings() {
  const turn = ++postingsTurn;
  $("postingsRefresh").disabled = true;
  try {
    const got = await api("postings");
    if (turn === postingsTurn) showPostings(got);
  } catch (e) {
    if (turn !== postingsTurn) return;
    $("postingsTitle").textContent = "Could not check the switch";
    $("postingsText").textContent = e.message;
    $("postingsMark").textContent = "!";
  } finally { if (!hidden && turn === postingsTurn) $("postingsRefresh").disabled = false; }
}
$("postingsRefresh").onclick = () => { $("postingsSaid").textContent = ""; loadPostings(); };
async function setPostings(hide) {
  if (!confirm(hide ? "Hide every job posting on your site? Visitors will see no jobs until you show them again." :
    "Show all your job postings to visitors again?")) return;
  clearTimeout(postingsTimer);
  postingsTurn++;                                       // an answer still on its way is older than this change
  const buttons = [$("postingsHide"),$("postingsShow"),$("postingsRefresh")];
  for (const b of buttons) b.disabled = true;
  $("postingsSaid").textContent = "Sending to GitHub…";
  try {
    const {started,code} = await api("postingsSet",{hide});
    $("postingsSaid").textContent = started ? "Saved. Your site is being published again now." :
      "Saved, but GitHub did not start publishing (error " + code + "). It happens at the next collection. To do it now, " +
      "press Run workflow on Publish site in GitHub's Actions tab.";
    await loadPostings();
  } catch (e) { $("postingsSaid").textContent = e.message; }
  finally { if (!hidden) for (const b of buttons) b.disabled = false; }
}
$("postingsHide").onclick = () => setPostings(true);
$("postingsShow").onclick = () => setPostings(false);

// ---- Collection health: the checks of the PC-only Collection health page, from anywhere --------------
let health = null, healthRequest = null, healthReadAt = 0, healthRendered = false;
const ZONE = "America/Edmonton";
const healthDate = new Intl.DateTimeFormat("en-CA",{timeZone:ZONE,dateStyle:"medium",timeStyle:"short"});
const when = iso => {
  const t = iso ? new Date(iso) : null;
  return t && !isNaN(t) ? healthDate.format(t) : "Unknown";
};
const fmt = n => n == null ? "Unknown" : Number(n).toLocaleString("en-CA");
const CALM = ["Healthy","Waiting","Paused"];
const MEANING = {
  Failed:"The last attempt for this source failed.",
  "Rate-limited":"The employer's site asked us to slow down, so some pages were not read.",
  Partial:"Saved, but some jobs have no description, some pages could not be read, or the list looked incomplete.",
  Stale:"Not saved for more than two days.",
  Unknown:"There is no readable saved file for this source yet.",
  Waiting:"Cooling down after a rate limit. It is read again automatically.",
  Healthy:"Saved recently with no problems found.",
  Paused:"Turned off on purpose in the source settings."
};
const safeLink = (url, label) => {
  const a = node("a", label);
  if (typeof url === "string" && url.startsWith(GITHUB)) { a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; }
  return a;
};
// Unlock and Job sources often overlap. Share only this session's in-flight
// request and allow the first visit to reuse a recent successful response.
function readHealth(fresh = false) {
  if (healthRequest) return healthRequest;
  if (!fresh && health?.report && Date.now() - healthReadAt < 60000) return Promise.resolve(health);
  healthRequest = api("health").then(data => {
    if (hidden || expired()) return;
    health = data;
    healthReadAt = Date.now();
    healthRendered = false;
    const attention = data.report?.employers.filter(e => !CALM.includes(e.status)).length;
    $("healthCount").textContent = attention ? String(attention) : "";
    if (!$("healthPage").hidden) renderHealth();
    return data;
  }).finally(() => { healthRequest = null; });
  return healthRequest;
}
async function loadHealth(quiet) {
  $("healthRefresh").disabled = true;
  if (!quiet) say("Loading collection health…");
  try {
    await readHealth(true);
    if (!quiet && !hidden) say("");
  } catch (e) { if (!quiet) say(e.message); else $("healthCount").textContent = "!"; }
  finally { if (!hidden) $("healthRefresh").disabled = false; }
}
$("healthRefresh").onclick = () => loadHealth();
for (const b of $("healthViews").querySelectorAll("button")) b.onclick = () => {
  for (const other of $("healthViews").querySelectorAll("button")) {
    other.setAttribute("aria-pressed", String(other === b));
    $(other.dataset.view).hidden = other !== b;
  }
};
$("hSearch").oninput = $("hFilter").onchange = () => employerRows();
for (const [state,text] of Object.entries(MEANING)) $("hLegend").append(node("dt",state), node("dd",text));
function renderHealth() {
  const r = health.report, m = r ? r.metrics : {};
  const attention = r ? r.employers.filter(e => !CALM.includes(e.status)).length : 0;
  $("healthCount").textContent = attention ? String(attention) : "";
  $("healthStamp").textContent = r ? "Jobs last organized " + when(m.generated) + " · newest saved file " +
    when(m.newest) + " · Edmonton time" : health.problem;
  $("healthCards").replaceChildren(...(r ? [
    ["Needs attention", attention, fmt(m.employers) + " employers"],
    ["Open jobs on the board", m.open, "Hidden employers included"],
    ["New in the last day", m.day, "First seen in 24 hours"],
    ["New in the last week", m.week, "Includes the last day"],
    ["No description", m.missing, "Open jobs without posting text"]] : []).map(([label,value,caption]) => {
      const card = node("div", null, "card");
      card.append(node("small", label), node("b", fmt(value)), node("span", caption));
      return card;
    }));
  $("healthContext").textContent = r ? fmt(m.enabled) + " sources turned on · " + fmt(m.past) +
    " saved jobs are past their closing date (not shown) · " + fmt(m.hidden) + " hidden by the safety check" : "";
  $("healthBody").hidden = !r;
  const filter = $("hFilter"), previous = filter.value;
  filter.replaceChildren(new Option("All statuses",""), new Option("Needs attention","attention"),
    ...[...new Set((r ? r.employers : []).map(e => e.status))].map(s => new Option(s,s)));
  filter.value = previous;
  if (filter.selectedIndex < 0) filter.selectedIndex = 0;
  employerRows();
  historyView();
  accuracyView();
  efficiencyView();
  actionsView();
  healthRendered = true;
}
function employerRows(start = 0) {
  const all = health && health.report ? health.report.employers : [];
  const term = $("hSearch").value.trim().toLowerCase(), status = $("hFilter").value;
  const rows = all.filter(e => (!status || (status === "attention" ? !CALM.includes(e.status) : e.status === status)) &&
    (!term || [e.name, ...e.feeds.map(f => f.id)].join(" ").toLowerCase().includes(term)));
  const size = 50, end = Math.min(start + size, rows.length);
  const range = rows.length ? (start + 1) + "–" + end + " of " : "";
  $("hCount").textContent = range + rows.length + " employers" + (rows.length === all.length ? "" : " matching out of " + all.length);
  $("hPrevious").disabled = start === 0;
  $("hNext").disabled = end === rows.length;
  $("hPrevious").onclick = () => employerRows(start - size);
  $("hNext").onclick = () => employerRows(end);
  $("hRows").parentElement.parentElement.scrollTop = 0;
  $("hRows").replaceChildren(...rows.slice(start,end).flatMap(e => {
    const tr = node("tr", null, "item");
    const name = node("button", e.name);
    name.setAttribute("aria-expanded","false");
    const cell = node("td");
    cell.append(name);
    const badge = node("td");
    badge.append(node("span", e.status, "status s-" + e.status.replace(/\W/g,"")));
    const labels = ["Saved jobs","No description","Problem","Last saved","Next check"];
    tr.append(cell, badge, ...[fmt(e.saved), fmt(e.missing), e.issue, when(e.saved_at),
      e.next ? when(e.next) : "Next collection"].map((v,i) => {
        const td = node("td", v);
        td.dataset.label = labels[i];
        return td;
      }));
    const more = node("tr", null, "evidence");
    more.hidden = true;
    const box = node("td");
    box.colSpan = 7;
    more.append(box);
    name.onclick = () => {
      more.hidden = !more.hidden;
      name.setAttribute("aria-expanded", String(!more.hidden));
      if (!more.hidden && !box.childElementCount) feedDetails(box, e);
    };
    return [tr, more];
  }));
  if (!rows.length && all.length) {
    const tr = node("tr"), td = node("td", "No matching employers. Try another name or status.");
    td.colSpan = 7;
    tr.append(td);
    $("hRows").append(tr);
  }
}
function feedDetails(box, e) {
  for (const f of e.feeds) {
    box.append(node("h3", [f.id, f.adapter, f.slow && "slow feed", f.status].filter(Boolean).join(" · ")));
    box.append(node("p", f.issue + ". What to do: " + f.action));
    box.append(node("p", "Saved " + when(f.saved_at) + " · " + fmt(f.saved) + " jobs · " + fmt(f.listed) +
      " still listed · " + fmt(f.missing) + " without a description · " + fmt(f.errors) + " pages not read · " +
      fmt(f.gap) + " not on the board yet · " + fmt(f.duplicates) + " possible duplicates"));
    if (f.limited || f.incomplete) box.append(node("p", (f.limited ? "The site asked us to slow down. " : "") +
      (f.incomplete ? "The job list came back empty or cut short. " : "") +
      "This does not mean the jobs closed; they are kept until a full list shows them gone."));
    box.append(node("p", "Description refresh every " + fmt(f.refresh) + " hours · page limit " + fmt(f.pages)));
  }
}
function heading(id, title, intro) {
  const panel = $(id);
  panel.replaceChildren(node("h2", title), node("p", intro));
  return panel;
}
function historyView() {
  const panel = heading("hHistory", "Board coverage over time",
    "Open jobs on the board each time a new collection was organized, and how many have a description. Your " +
    "dashboard records one point per collection it sees, so the chart fills in over the coming days.");
  const points = (health.points || []).slice().reverse();
  if (!points.length) panel.append(node("p", "No points recorded yet."));
  const peak = Math.max(1, ...points.map(p => Number(p.open) || 0));
  for (const p of points.slice(0,30)) {
    const row = node("div", null, "trend");
    const bar = node("progress");
    bar.max = peak;
    bar.value = Number(p.text) || 0;
    bar.setAttribute("aria-label", fmt(p.text) + " with a description");
    row.append(node("span", when(p.at)), bar, node("strong", fmt(p.text) + " of " + fmt(p.open)));
    panel.append(row);
  }
  panel.append(node("h3", "Collection runs, last 14 days"));
  if (health.runsProblem) panel.append(node("p", health.runsProblem, "warning"));
  const runs = health.runs || [];
  if (!runs.length && !health.runsProblem) panel.append(node("p", "No runs found."));
  const list = node("ul", null, "runs");
  for (const r of runs.slice(0,40)) {
    const li = node("li", null, r.result === "failure" ? "bad" : "");
    li.append(node("strong", when(r.at) + " · " + r.workflow), " " + label(r.result) +
      (r.minutes != null ? " · " + r.minutes.toFixed(1) + " minutes" : "") + " ",
      safeLink(GITHUB + "actions/runs/" + r.id, "details ↗"));
    list.append(li);
  }
  panel.append(list);
}
const label = result => ({success:"Finished", failure:"Failed", cancelled:"Stopped", skipped:"Skipped",
  running:"Running now", timed_out:"Ran out of time"})[result] || result;
function accuracyView() {
  const m = health.report ? health.report.metrics : {};
  const panel = heading("hAccuracy", "Accuracy checks", "How complete and consistent the saved files are. Saved " +
    "files cover " + fmt(m.snapshots) + " feeds; " + fmt(m.unavailable) + " have no readable file yet.");
  const grid = node("div", null, "cards");
  for (const [key,title,help] of [
      ["raw","Saved jobs","Every job in the saved files, including ones no longer listed."],
      ["rawMissing","Saved without a description","The job page could not be read yet."],
      ["errors","Pages not read","Job pages that gave an error at the last try."],
      ["duplicates","Possible duplicates","Jobs that share a link or job number. Nothing is merged."],
      ["rawOnly","Saved but not on the board yet","Usually catches up at the next collection."],
      ["normOnly","On the board but not in the saved files","Should be 0. If not, check the last collection."],
      ["normalized","Organized jobs","Jobs after cleaning, before the open and closing-date checks."],
      ["past","Past the closing date","Kept in the files, not shown on the board."],
      ["hidden","Hidden by the safety check","Looked unsafe or not like a real job."],
      ["missing","Open jobs without a description","Visible on the board with a link to the posting."],
      ["unknownDates","Open jobs with no first-seen date","Cannot be counted as new."],
      ["batches","Open jobs from big first imports","50 or more found at once from one employer, usually a newly added employer."]]) {
    const card = node("div", null, "card");
    card.append(node("small", title), node("b", fmt(m[key])), node("span", help));
    grid.append(card);
  }
  panel.append(grid);
}
function efficiencyView() {
  const panel = heading("hEfficiency", "Collection efficiency",
    "The last 7 days compared with the 7 days before, from GitHub's run list. Minutes are from start to finish of " +
    "each run (what GitHub counts against your free minutes is close to this).");
  const now = Date.now(), week = 7 * 86400000;
  for (const name of ["Daily collection","Workday catch-up"]) {
    panel.append(node("h3", name));
    const pair = node("div", null, "cards");
    for (const [title,from,to] of [["Last 7 days",now-week,now],["Previous 7 days",now-2*week,now-week]]) {
      const runs = (health.runs || []).filter(r => r.workflow === name && Date.parse(r.at) > from && Date.parse(r.at) <= to);
      const done = runs.filter(r => r.minutes != null);
      const minutes = done.reduce((t,r) => t + r.minutes, 0);
      const card = node("div", null, "card");
      card.append(node("small", title));
      const list = node("dl");
      for (const [k,v] of [["Runs",runs.length],["Finished",runs.filter(r => r.result === "success").length],
          ["Failed",runs.filter(r => r.result === "failure").length],["Total minutes",Math.round(minutes)],
          ["Average minutes",done.length ? (minutes/done.length).toFixed(1) : "Unknown"]])
        list.append(node("dt", k), node("dd", typeof v === "number" ? fmt(v) : v));
      card.append(list);
      pair.append(card);
    }
    panel.append(pair);
  }
}
function advice() {
  const todo = [];
  const daily = (health.runs || []).find(r => r.workflow === "Daily collection" && r.result !== "running");
  if (daily && daily.result !== "success") todo.push({title:"The last daily collection did not finish",
    why:"It ended as " + label(daily.result).toLowerCase() + " (started " + when(daily.at) + "). Open it on GitHub to see " +
      "which step stopped. The board keeps the jobs it already had.", link:GITHUB + "actions/runs/" + daily.id});
  return todo.concat(health.report ? health.report.recommendations : []);
}
function actionsView() {
  const panel = heading("hActions", "Recommended checks",
    "Most urgent first. These are suggestions only; nothing is changed for you.");
  const todo = advice();
  todo.forEach((t,i) => {
    const box = node("article");
    box.append(node("h3", (i+1) + ". " + t.title), node("p", t.why));
    if (t.link) box.append(safeLink(t.link, "Open on GitHub ↗"));
    panel.append(box);
  });
  if (!todo.length) panel.append(node("p", "Nothing to check right now."));
}
