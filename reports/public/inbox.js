"use strict";
const $ = id => document.getElementById(id);
let token, reports = [], selected;
const say = text => { $("message").textContent = text; };
async function api(path, body = {}) {
  const headers = {"Content-Type":"application/json"};
  if (token) headers.Authorization = "Bearer " + token;
  const response = await fetch("/" + path, {method:"POST", headers, body:JSON.stringify(body),
    signal:AbortSignal.timeout(15000)});
  if (response.status === 403 && token) lock();
  if (response.status === 409) throw Error("Changed elsewhere. Copy your notes and refresh.");
  if (response.status === 429) throw Error("Please wait one minute before trying again.");
  if (!response.ok) throw Error("Request failed. Check your access and try again.");
  return response.json();
}
function lock() {
  if (token) api("lock").catch(() => {});
  token = null;
  location.reload();
}
$("lock").onclick = lock;
window.addEventListener("pageshow", e => { if (e.persisted) lock(); });
async function enter(setup) {
  $("enter").disabled = $("enroll").disabled = true;
  try {
    say("");
    if (!window.PublicKeyCredential?.parseRequestOptionsFromJSON) throw Error("Use a current passkey-enabled browser.");
    const {register,options} = await api("begin",{setup});
    if (setup && !register) throw Error("Already registered. Unlock with your passkey.");
    const credential = register
      ? await navigator.credentials.create({publicKey:PublicKeyCredential.parseCreationOptionsFromJSON(options)})
      : await navigator.credentials.get({publicKey:PublicKeyCredential.parseRequestOptionsFromJSON(options)});
    token = (await api("finish",{setup,challenge:options.challenge,response:credential.toJSON()})).token;
    $("setup").value = "";
    $("gate").hidden = true;
    $("desk").hidden = $("lock").hidden = false;
    setTimeout(lock, 15*60000);
    await refresh();
  } catch (e) { say(e.message); }
  finally { $("enter").disabled = $("enroll").disabled = false; }
}
$("enter").onclick = () => enter("");
$("enroll").onclick = () => enter($("setup").value.trim());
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
      const {results} = await api("list",{before:all.at(-1)?.id});
      all.push(...results);
      if (results.length < 100) break;
    } while (true);
    reports = all;
    render();
    say("");
  } catch (e) { say(e.message); }
  finally { $("refresh").disabled = false; }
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
  finally { $("save").disabled = false; }
};
$("copy").onclick = async () => {
  const r = selected;
  try {
    await navigator.clipboard.writeText(["Visitor report #" + r.id,stamp(r),r.reason,subject(r),
      r.job && $("link").href,"Visitor comments (unverified):",r.details].filter(Boolean).join("\n"));
    $("saved").textContent = "Issue copied without private notes.";
  } catch { $("saved").textContent = "Clipboard unavailable. Select the report text to copy."; }
};
