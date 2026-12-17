"use strict";
const $ = id => document.getElementById(id);
let reports = [], selected, hidden = false, token, deadline = 0;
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
  const previous = token;
  token = selected = null;
  reports = [];
  $("desk").hidden = $("lock").hidden = true;
  $("desk").replaceChildren();
  $("gate").replaceChildren("Locked. Reopen the inbox to verify again.");
  $("gate").hidden = false;
  say("");
  if (previous) google.script.run.withFailureHandler(()=>{}).review("lock",{token:previous});
}
$("lock").onclick = hide;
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
    const {warning} = await api("unlock",{code});
    deadline = started + 900000;
    if (expired()) return;
    setTimeout(hide,deadline-Date.now());
    $("gate").replaceChildren();
    $("gate").hidden = true;
    $("desk").hidden = $("lock").hidden = false;
    if (warning) $("warning").textContent = "Five failed verification attempts on " + new Date(warning).toLocaleString();
    refresh();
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
