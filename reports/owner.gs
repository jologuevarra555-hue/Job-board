// Separate web app deployed as Only myself. Never include this file in intake.
function owner_() {
  const active = Session.getActiveUser().getEmail();
  if (!active || active !== Session.getEffectiveUser().getEmail() || active.toLowerCase() !== OWNER)
    throw Error("Owner sign-in required.");
}
function doGet() {
  owner_();
  return HtmlService.createHtmlOutput(INBOX).setTitle("Job Finder reports")
    .addMetaTag("viewport","width=device-width, initial-scale=1");
}
const columns = ["id","created","kind","reason","details","job","title","employer","status","notes","version"];
function record_(values) {
  return Object.fromEntries(columns.map((name,i)=>[name,values[i]]));
}
const ttl = 15 * 60000;   // unfinished setup and the wait after five wrong codes; the inbox's own timer is minutes_()
// How long the inbox stays open: the owner picks it in the header, and it is remembered for the next unlock.
const validMinutes_ = n => Number.isSafeInteger(n) && n >= 5 && n <= 480;
function minutes_(store) {
  const saved = Number(store.getProperty("minutes"));
  return validMinutes_(saved) ? saved : 15;
}
function digest_(value) {
  return Utilities.base64Encode(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,value));
}
function validCode_(key, code, now, last) {
  const bytes = key.match(/../g).map(h=>parseInt(h,16)).map(b=>b>127?b-256:b);
  const step = Math.floor(now/30000);
  for (const t of [step,step-1,step+1]) {
    if (t <= last) continue;
    const counter = Array.from({length:8},(_,i)=>Math.floor(t/256**(7-i))%256).map(b=>b>127?b-256:b);
    const mac = Utilities.computeHmacSignature(Utilities.MacAlgorithm.HMAC_SHA_1,counter,bytes);
    const i = mac[19]&15;
    const n = ((mac[i]&127)<<24)|((mac[i+1]&255)<<16)|((mac[i+2]&255)<<8)|(mac[i+3]&255);
    if (String(n%1000000).padStart(6,"0") === code) return t;
  }
  return 0;
}
function authorize_(action,data) {
  const store = PropertiesService.getScriptProperties();
  const now = Date.now();
  const key = store.getProperty("key");
  const pending = !key && now < Number(store.getProperty("pendingUntil")) && store.getProperty("pending");
  if (action === "setup") return {enroll:!key, pending:!!pending};
  if (action === "begin") {
    if (key || (pending && !data?.replace)) throw Error("Setup changed. Reload the inbox.");
    if (typeof data?.secret !== "string" || !/^[a-f0-9]{40}$/.test(data.secret)) throw Error("Invalid setup.");
    store.setProperties({pending:data.secret,pendingUntil:String(now+ttl)});
    return {ready:true};
  }
  if (!data || typeof data.token !== "string" || !/^[a-f0-9]{64}$/.test(data.token)) throw Error("Locked");
  const hash = digest_(data.token);
  if (action === "unlock") {
    let start = Number(store.getProperty("start"));
    let attempts = Number(store.getProperty("attempts"));
    if (now-start >= ttl) { start = now; attempts = 0; }
    if (attempts >= 5) throw Error("Too many attempts. Try again in 15 minutes.");
    const secret = key || pending;
    if (!secret) throw Error("Setup expired. Reload to start again.");
    const step = typeof secret === "string" && /^[a-f0-9]{40}$/.test(secret) &&
      validCode_(secret,data.code,now,Number(store.getProperty("last")));
    if (!step) {
      store.setProperties({start:String(attempts === 4 ? now : start),attempts:String(attempts+1)});
      if (++attempts === 5) {
        console.warn("Inbox verification limit reached");
        store.setProperty("warning",String(now));
      }
      throw Error(attempts === 5 ? "Too many attempts. Try again in 15 minutes." : "Use a fresh code from your authenticator.");
    }
    const minutes = minutes_(store);
    store.setProperties({key:secret,last:String(step),attempts:"0",hash,until:String(now+minutes*60000)});
    if (!key) {
      store.deleteProperty("pending");
      store.deleteProperty("pendingUntil");
    }
    return {warning:Number(store.getProperty("warning")),minutes};
  }
  if (!key || hash !== store.getProperty("hash") || !(now < Number(store.getProperty("until"))))
    throw Error("Locked");
  if (action === "lock") { store.deleteProperty("hash"); return {locked:true}; }
  if (action === "extend") {              // only an unlocked inbox gets here: start the timer again, maybe with a new length
    if (data.minutes !== undefined && !validMinutes_(data.minutes)) throw Error("Choose between 5 minutes and 8 hours.");
    const minutes = data.minutes ?? minutes_(store);
    store.setProperties({minutes:String(minutes),until:String(now+minutes*60000)});
    return {minutes};
  }
}
function review(action, data) {
  owner_();
  const lock = LockService.getScriptLock();
  lock.waitLock(30000);               // saving a few hundred employers can take a while
  try {
    const auth = authorize_(action,data);
    if (auth) return auth;
    // Reading a long list takes seconds. It changes nothing, so the other requests of the page need not wait for it.
    if (action === "sourceSeed" || action === "sourceList" || action === "contacts" && data.link === undefined) {
      lock.releaseLock();
      return action === "sourceSeed" ? SOURCE_SEED : action === "sourceList" ? sourceRecords_(action,data) : contactsPage_(data);
    }
    if (action === "sourceLog") {
      lock.releaseLock();
      return sourceLog_(data.id);
    }
    if (action === "sourceSave") return sourceRecords_(action,data);
    if (action === "contacts") return contactsPage_(data);
    if (action === "sourceMail") {
      lock.releaseLock();
      return sourceMail_(data);
    }
    if (action === "sourceLive") {
      lock.releaseLock();
      return sourceLive_();
    }
    if (action === "postings" || action === "postingsSet") {
      lock.releaseLock();
      return action === "postings" ? postings_() : setPostings_(data.hide);
    }
    if (action === "employers" || action === "employersSet") {
      lock.releaseLock();
      return action === "employers" ? employers_() : setEmployers_(data);
    }
    if (action === "finds" || action === "findsSend") {
      lock.releaseLock();
      return action === "finds" ? finds_() : findsSend_(data);
    }
    if (action === "code" || action === "decide" || action === "health" || action === "security") {  // these pages wait on GitHub: free the lock
      lock.releaseLock();
      return action === "code" ? codeQueue_() : action === "decide" ? decide_(data) :
        action === "security" ? security_() : health_();
    }
    const sheet = SpreadsheetApp.openById(SHEET_ID).getSheetByName("Reports");
    const last = sheet.getLastRow();
    if (!last) {
      sheet.appendRow([...columns,"requestId"]);
      sheet.setFrozenRows(1);
      SpreadsheetApp.flush();
      return {results:[]};
    }
    if (action === "list") {
      const end = Math.min(last, (data.before || last+1)-1);
      const start = Math.max(2,end-99);
      return {flood: Number(sheet.getRange(1,13,1,1).getValues()[0][0]) || 0,
        results:end < start ? [] : sheet.getRange(start,1,end-start+1,columns.length)
        .getValues().reverse().map(record_)};
    }
    if (action !== "update" || !Number.isSafeInteger(data.id) || data.id < 2 || data.id > last ||
        !["New","Reviewing","Resolved","Dismissed"].includes(data.status) ||
        typeof data.notes !== "string" || data.notes.length > 2000) throw Error("Invalid change.");
    const row = record_(sheet.getRange(data.id,1,1,columns.length).getValues()[0]);
    if (row.id !== data.id || row.version !== data.version) throw Error("Changed elsewhere. Copy your notes and refresh.");
    sheet.getRange(data.id,9,1,3).setValues([[data.status,data.notes ? "'" + data.notes : "",row.version+1]]);
    SpreadsheetApp.flush();
    return {...row,status:data.status,notes:data.notes,version:row.version+1};
  } finally {
    lock.releaseLock();
  }
}

// ---- Code review: chat changes the merge robot held back (see scripts/review_check.py) ----------------------------
// Script properties (Project Settings > Script properties), never in code or Git:
//   REVIEW_KEY            the same secret as the GitHub Actions secret REVIEW_KEY: proves the list came from the
//                         merge robot, and signs your Accept or Reject so GitHub knows it came from you.
//   GITHUB_REVIEW_TOKEN   a fine-grained GitHub token for Job-board only, with Actions: Read and write and nothing
//                         else. It can only start the Review decision robot, which ignores anything you did not sign.
const REPO = "jologuevarra555-hue/Job-board";
const REVIEW_SEEN = "reviewSeen";
function reviewSettings_() {
  const store = PropertiesService.getScriptProperties();
  return {key:store.getProperty("REVIEW_KEY") || "", token:store.getProperty("GITHUB_REVIEW_TOKEN") || ""};
}
function sign_(message,key) {
  return Utilities.computeHmacSha256Signature(message,key,Utilities.Charset.UTF_8)
    .map(b=>((b+256)%256).toString(16).padStart(2,"0")).join("");
}
function github_(path,options) {
  const {token} = reviewSettings_();
  const headers = {"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28",...(options.headers||{})};
  if (token) headers.Authorization = "Bearer " + token;
  return UrlFetchApp.fetch("https://api.github.com/repos/" + REPO + path,{...options,headers,muteHttpExceptions:true});
}
function fetchQueue_() {
  const {key} = reviewSettings_();
  if (key.length < 32) throw Error("Code review is not set up yet: add REVIEW_KEY in Script properties.");
  const res = github_("/contents/queue.json?ref=review-queue",{method:"get",
    headers:{"Accept":"application/vnd.github.raw+json"}});
  const code = res.getResponseCode();
  if (code === 404) return {made:null,items:[]};
  if (code !== 200) throw Error("Could not reach GitHub (error " + code + "). Try again in a minute.");
  let file;
  try { file = JSON.parse(res.getContentText()); } catch (_) { file = {}; }
  if (typeof file.payload !== "string" || typeof file.signature !== "string" ||
      sign_("queue|" + file.payload,key) !== file.signature)
    throw Error("The review list on GitHub is not signed with your key, so it is not shown. If you just set up or " +
      "changed REVIEW_KEY, it fixes itself after the next save. Otherwise someone may have tampered with it.");
  const queue = JSON.parse(file.payload);
  return {made:queue.made,items:Array.isArray(queue.items) ? queue.items : []};
}
function codeQueue_() {
  const queue = fetchQueue_();
  return {...queue,canDecide:!!reviewSettings_().token};
}
function decide_(data) {
  const decision = data && data.decision, branch = data && data.branch, sha = data && data.sha;
  if (!["accept","reject"].includes(decision) || typeof branch !== "string" || !/^chat\/[A-Za-z0-9._\/-]{1,120}$/.test(branch) ||
      branch.includes("..") || typeof sha !== "string" || !/^[0-9a-f]{40}$/.test(sha)) throw Error("Invalid decision.");
  const {key,token} = reviewSettings_();
  if (!token) throw Error("Add GITHUB_REVIEW_TOKEN in Script properties to accept or reject from here.");
  const item = fetchQueue_().items.find(i => i.branch === branch && i.sha === sha);
  if (!item) throw Error("This change was updated or already handled. Refresh the list.");
  if (decision === "accept" && !item.can_accept) throw Error("This one cannot be accepted here. See what to do above.");
  const res = github_("/actions/workflows/review-decision.yml/dispatches",{method:"post",contentType:"application/json",
    payload:JSON.stringify({ref:"main",inputs:{decision,branch,sha,
      signature:sign_("decision|" + decision + "|" + branch + "|" + sha,key)}})});
  const code = res.getResponseCode();
  if (code === 204) return {sent:true};
  if (code === 401 || code === 403)
    throw Error("GitHub refused the key (error " + code + "). It may have expired, or it needs Actions: Read and write.");
  if (code === 404) throw Error("GitHub cannot find the Review decision robot. Was its pull request merged?");
  throw Error("GitHub did not take the decision (error " + code + "). Try again in a minute.");
}
// Runs every 15 minutes (set up once with setupCodeReviewEmails): emails you when something new is waiting.
function checkCodeReviewAndEmail() {
  const store = PropertiesService.getScriptProperties();
  let queue;
  try { queue = fetchQueue_(); } catch (e) {
    const day = String(Math.floor(Date.now()/86400000));
    if (store.getProperty("reviewMailError") === day) return;        // at most one problem email a day
    store.setProperty("reviewMailError",day);
    MailApp.sendEmail(OWNER,"Job Finder: code review list unavailable","The dashboard could not read the code " +
      "review list:\n\n" + e.message + "\n\nOpen your dashboard for details.");
    return;
  }
  let seen;
  try { seen = JSON.parse(store.getProperty(REVIEW_SEEN) || "[]"); } catch (_) { seen = []; }
  const id = i => i.branch + " " + i.sha;
  const fresh = queue.items.filter(i => !seen.includes(id(i)));
  store.setProperty(REVIEW_SEEN,JSON.stringify(queue.items.map(id)));
  if (!fresh.length) return;
  const lines = fresh.map(i => "- " + i.title + (i.subject ? ": " + i.subject : "") +
    (i.flags || []).map(f => "\n    warning: " + f.title).join(""));
  MailApp.sendEmail(OWNER,"Job Finder: " + fresh.length + " change" + (fresh.length === 1 ? "" : "s") +
    " waiting for your review",
    "The merge robot held back " + (fresh.length === 1 ? "this change" : "these changes") + " for you:\n\n" +
    lines.join("\n") + "\n\nOpen your private dashboard and choose Code review to read the explanations and " +
    "accept or reject.\n" + (ScriptApp.getService().getUrl() || ""));
}
function setupCodeReviewEmails() {
  owner_();
  for (const t of ScriptApp.getProjectTriggers())
    if (t.getHandlerFunction() === "checkCodeReviewAndEmail") ScriptApp.deleteTrigger(t);
  ScriptApp.newTrigger("checkCodeReviewAndEmail").timeBased().everyMinutes(15).create();
  return "Code review emails are on (checked every 15 minutes).";
}
// Run once from the Apps Script editor: makes a new random REVIEW_KEY, saves it in Script properties and shows it
// in the log, so you can paste the same value into GitHub (Settings > Secrets and variables > Actions > REVIEW_KEY).
function makeReviewKey() {
  owner_();
  const key = (Utilities.getUuid() + Utilities.getUuid()).replace(/-/g,"");
  PropertiesService.getScriptProperties().setProperty("REVIEW_KEY",key);
  console.log("Your new REVIEW_KEY (paste it into GitHub as the secret REVIEW_KEY, then close this log):\n" + key);
  return "Saved. Copy the key from the log below into GitHub.";
}

// ---- The timer of "Take in jobs" ------------------------------------------------------------------------------------
// The owner's computer leaves its jobs in the public project job-inbox. GitHub's own timer often runs hours late, so this one looks
// every 15 minutes (set up once with setupJobTimer) and starts the workflow when a delivery waits there. The two notes are only
// compared: the workflow checks everything itself (scripts/take_in.py).
const RAW = "https://raw.githubusercontent.com/";
function deliveryNumber_(place) {
  const res = UrlFetchApp.fetch(RAW + place + "?t=" + Date.now(),{muteHttpExceptions:true}), code = res.getResponseCode();
  if (code === 404) return "";
  if (code !== 200) throw Error("error " + code);
  const {id} = JSON.parse(res.getContentText());
  if (!/^\d{8}T\d{6}$/.test(id)) throw Error("no proper number");
  return id;
}
function checkForNewJobs() {
  let made, taken;
  try {
    made = deliveryNumber_("jologuevarra555-hue/job-inbox/main/delivery.json");
    taken = deliveryNumber_(REPO + "/main/data/delivery.json");
  } catch (e) {
    console.warn("The delivery could not be read (" + e.message + "). Trying again in 15 minutes.");
    return;
  }
  if (!made || made === taken) return;
  const store = PropertiesService.getScriptProperties(), last = (store.getProperty("takeIn") || "").split(" ");
  if (last[0] === made && Date.now() - Number(last[1]) < 55 * 60000) return;      // it is being taken in: once an hour is enough
  const code = github_("/actions/workflows/take-in.yml/dispatches",{method:"post",contentType:"application/json",
    payload:JSON.stringify({ref:"main"})}).getResponseCode();
  // Google emails the owner about a timer that fails, so an expired key is noticed.
  if (code !== 204) throw Error("GitHub did not start Take in jobs (error " + code + "). GITHUB_REVIEW_TOKEN may have expired.");
  store.setProperty("takeIn",made + " " + Date.now());
}
function setupJobTimer() {
  owner_();
  for (const t of ScriptApp.getProjectTriggers())
    if (t.getHandlerFunction() === "checkForNewJobs") ScriptApp.deleteTrigger(t);
  ScriptApp.newTrigger("checkForNewJobs").timeBased().everyMinutes(15).create();
  checkForNewJobs();
  console.log("Done: new jobs from your computer are looked for every 15 minutes.");
}

// ---- Collection health --------------------------------------------------------------------------------
// The numbers come from health.json, which the site build writes after every collection (pipeline/health.py: the same
// checks as the Collection health page Codex made for your PC). Run history comes from GitHub's list of workflow runs.
// Coverage over time is kept in a "Health history" tab of the reports spreadsheet: one row per new collection seen.
const SITE = "https://jologuevarra555-hue.github.io/Job-board/";
const WORKFLOWS = [["collect-jobs.yml","Daily collection"],["workday-catchup.yml","Workday catch-up"]];
const DAY = 86400000;
function health_() {
  let report = null, problem = "";
  try {
    const res = UrlFetchApp.fetch(SITE + "health.json?t=" + Date.now(),{muteHttpExceptions:true});
    const code = res.getResponseCode();
    if (code === 200) {
      try { report = JSON.parse(res.getContentText()); } catch (_) { report = null; }
      if (!report || report.kind !== "health" || !report.metrics || !Array.isArray(report.employers)) {
        report = null;
        problem = "The collection health file could not be read. It is rebuilt after the next collection.";
      }
    } else problem = code === 404 ? "Collection health is not published yet. It appears after the next site update " +
      "(after the next collection, or press Run workflow on Publish site in GitHub's Actions tab). It is also left out while your " +
      "job postings are hidden."
      : "Could not reach your site (error " + code + "). Try again in a minute.";
  } catch (_) { problem = "Could not reach your site. Try again in a minute."; }
  let runs = [], runsProblem = "";
  try { runs = runs_(); } catch (e) { runsProblem = e.message; }
  return {report,problem,points:coverage_(report && report.metrics),runs,runsProblem};
}
function runs_() {
  const cache = CacheService.getScriptCache();
  const saved = cache.get("healthRuns");
  if (saved) return JSON.parse(saved);
  const since = Date.now() - 14*DAY, out = [];
  const started = r => Date.parse(r.run_started_at || r.created_at);
  for (const [file,name] of WORKFLOWS) {
    for (let page = 1; page <= 4; page++) {
      const res = github_("/actions/workflows/" + file + "/runs?branch=main&per_page=100&page=" + page,{method:"get"});
      const code = res.getResponseCode();
      if (code !== 200) throw Error("Could not read the run history from GitHub (error " + code + "). Try again later.");
      const list = JSON.parse(res.getContentText()).workflow_runs || [];
      for (const r of list) {
        const start = started(r), end = Date.parse(r.updated_at);
        if (!(start >= since) || !Number.isSafeInteger(r.id)) continue;
        const done = r.status === "completed";
        out.push({workflow:name,id:r.id,attempt:r.run_attempt,at:r.run_started_at || r.created_at,
          minutes:done && end >= start ? Math.round((end-start)/600)/100 : null,
          result:done ? String(r.conclusion || "unknown") : "running"});
      }
      if (list.length < 100 || list.some(r => started(r) < since)) break;
    }
  }
  out.sort((a,b) => Date.parse(b.at) - Date.parse(a.at));
  try { cache.put("healthRuns",JSON.stringify(out),1200); } catch (_) { /* too big to cache: read it fresh next time */ }
  return out;
}
// ---- Show or hide jobs: one switch for every posting on the site ---------------------------------------------------
// The switch is the repository variable JF_BOARD_HIDDEN ("yes" or "no"). Publish site reads it at every run and, while it is
// "yes", publishes the site without any job (scripts/build_site.py). showing.txt on the site tells what visitors get now.
const SWITCH = "JF_BOARD_HIDDEN";
function postings_() {
  let live = "";
  try {
    const res = UrlFetchApp.fetch(SITE + "showing.txt?t=" + Date.now(),{muteHttpExceptions:true});
    const said = res.getResponseCode() === 200 ? res.getContentText().trim() : "";
    if (said === "yes" || said === "no") live = said;
  } catch (_) { /* the page says that the site could not be checked */ }
  if (!variableToken_()) return {ready:false,live,hidden:null};
  const res = variable_("/" + SWITCH,{}), code = res.getResponseCode();
  if (code !== 200 && code !== 404) throw Error("Could not read the switch from GitHub (error " + code +
    "). SOURCE_VARIABLE_TOKEN may have expired, or it needs Variables: Read and write.");
  return {ready:true,live,hidden:code === 200 && JSON.parse(res.getContentText()).value === "yes"};
}
function setPostings_(hide) {
  if (typeof hide !== "boolean") throw Error("Invalid change.");
  if (!variableToken_()) throw Error("Nothing was changed. Add SOURCE_VARIABLE_TOKEN in Script properties first (see the setup guide).");
  return {hidden:hide,...publishWith_(SWITCH,hide ? "yes" : "no")};
}
// Saves a setting that Publish site reads, then starts it.
function publishWith_(name,value) {
  const flow = UrlFetchApp.fetch("https://raw.githubusercontent.com/" + REPO + "/main/.github/workflows/publish-site.yml",
    {muteHttpExceptions:true});
  if (flow.getResponseCode() !== 200 || !flow.getContentText().includes("vars." + name))
    throw Error("Nothing was changed. The new Publish site file is not merged on GitHub yet, so the switch would do nothing.");
  saveVariable_(name,value);
  const code = github_("/actions/workflows/publish-site.yml/dispatches",{method:"post",contentType:"application/json",
    payload:JSON.stringify({ref:"main"})}).getResponseCode();
  return {started:code === 204,code};
}
// ---- The same for single employers (reports/public/employers.js) --------------------------------------------------------
// JF_EMPLOYER_CHOICES holds {"rest":"show" or "hide","except":[employers that get the opposite]}; pipeline/employer_choices.py
// reads it and explains how an employer is written. employer-choices.txt on the site is the fingerprint of what is live.
const CHOICES = "JF_EMPLOYER_CHOICES";
function fingerprint_(text) {
  return Array.from(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,text)).map(b=>((b+256)%256).toString(16).padStart(2,"0")).join("");
}
function savedChoices_() {
  const res = variable_("/" + CHOICES,{}), code = res.getResponseCode();
  if (code === 404) return "";
  if (code !== 200) throw Error("Could not read your employer choices from GitHub (error " + code +
    "). SOURCE_VARIABLE_TOKEN may have expired, or it needs Variables: Read and write.");
  return JSON.parse(res.getContentText()).value;
}
function employers_() {
  if (!variableToken_()) return {ready:false};
  const text = savedChoices_(), saved = text ? JSON.parse(text) : {rest:"show",except:[]};
  let live = null;                                       // null: the site could not be checked
  try {
    const res = UrlFetchApp.fetch(SITE + "employer-choices.txt?t=" + Date.now(),{muteHttpExceptions:true});
    const said = res.getResponseCode() === 200 ? res.getContentText().trim() : "";
    if (/^[0-9a-f]{64}$/.test(said)) live = said === fingerprint_(text);
  } catch (_) { /* the page says so */ }
  return {ready:true,rest:saved.rest,except:saved.except,version:fingerprint_(text),live};
}
function setEmployers_({rest,except,version}) {
  if (!["show","hide"].includes(rest) || !Array.isArray(except) || new Set(except).size !== except.length ||
      !except.every(e => typeof e === "string" && e.length <= 200 && /^(?:[a-z0-9][a-z0-9-]*|@[a-z0-9.-]+|=[a-z0-9]+)$/.test(e)))
    throw Error("Invalid change.");
  if (!variableToken_()) throw Error("Nothing was changed. Add SOURCE_VARIABLE_TOKEN in Script properties first (see the setup guide).");
  const text = JSON.stringify({rest,except:[...except].sort()});
  if (text.length > 47000) throw Error("Nothing was changed. That is more separate choices than GitHub can keep (about 3,000). " +
    "Use Hide all or Show all first, then change only the exceptions.");
  if (fingerprint_(savedChoices_()) !== version) throw Error("Nothing was changed. The choices were changed in another window. Press Refresh first.");
  return {...publishWith_(CHOICES,text),version:fingerprint_(text)};
}
// ---- Security: the last full security check and what the project's robots did most recently (reports/public/security.js) ----
function security_() {
  const cache = CacheService.getScriptCache();
  const saved = cache.get("securityRounds");
  if (saved) return JSON.parse(saved);
  const read = path => {
    const res = github_(path,{method:"get"});
    const code = res.getResponseCode();
    if (code !== 200) throw Error("Could not read the latest rounds from GitHub (error " + code + "). Try again later.");
    return (JSON.parse(res.getContentText()).workflow_runs || []).filter(r => Number.isSafeInteger(r.id)).map(r => ({
      name:String(r.name),id:r.id,at:r.run_started_at || r.created_at,
      result:r.status === "completed" ? String(r.conclusion || "unknown") : "running"}));
  };
  const out = {patrol:read("/actions/workflows/security.yml/runs?branch=main&per_page=1")[0] || null,
    rounds:read("/actions/runs?per_page=40")};
  cache.put("securityRounds",JSON.stringify(out),240);
  return out;
}
function coverage_(m) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(3000)) return [];
  try {
    const book = SpreadsheetApp.openById(SHEET_ID);
    const sheet = book.getSheetByName("Health history") || book.insertSheet("Health history");
    let last = sheet.getLastRow();
    if (!last) {
      sheet.appendRow(["collected","open","withText","attention","employers"]);
      sheet.setFrozenRows(1);
      last = 1;
    }
    const latest = last > 1 ? String(sheet.getRange(last,1,1,1).getValues()[0][0]) : "";
    if (m && typeof m.generated === "string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(m.generated) &&
        m.generated !== latest && Number.isSafeInteger(m.open) && Number.isSafeInteger(m.missing)) {
      sheet.appendRow(["'" + m.generated,m.open,m.open - m.missing,
        Number.isSafeInteger(m.attention) ? m.attention : "",Number.isSafeInteger(m.employers) ? m.employers : ""]);
      SpreadsheetApp.flush();
      last++;
    }
    if (last < 2) return [];
    const start = Math.max(2,last-59);
    return sheet.getRange(start,1,last-start+1,4).getValues()
      .map(([at,open,text,attention]) => ({at:String(at),open,text,attention}));
  } finally {
    lock.releaseLock();
  }
}
