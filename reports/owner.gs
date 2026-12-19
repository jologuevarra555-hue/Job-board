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
const ttl = 15 * 60000;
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
    store.setProperties({key:secret,last:String(step),attempts:"0",hash,until:String(now+ttl)});
    if (!key) {
      store.deleteProperty("pending");
      store.deleteProperty("pendingUntil");
    }
    return {warning:Number(store.getProperty("warning"))};
  }
  if (!key || hash !== store.getProperty("hash") || !(now < Number(store.getProperty("until"))))
    throw Error("Locked");
  if (action === "lock") { store.deleteProperty("hash"); return {locked:true}; }
}
function review(action, data) {
  owner_();
  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    const auth = authorize_(action,data);
    if (auth) return auth;
    if (action === "code" || action === "decide") {      // Code review page: no spreadsheet, no need to hold the lock
      lock.releaseLock();
      return action === "code" ? codeQueue_() : decide_(data);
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
