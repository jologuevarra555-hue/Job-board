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
