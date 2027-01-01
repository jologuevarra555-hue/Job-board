// ---- Contacts of employers: found by the owner's own computer, saved here ----------------------------------------------
// The job scraper on the owner's computer looks them up (scripts/find_contacts.py). Here they are checked once more and saved in the
// private spreadsheet, blank fields only. Until 2027-01-01 a timer at Google looked them up as well; the owner gave that job to the computer.
// Nothing of it goes to GitHub. The tab keeps its old name, "Contact finder", because it holds the earlier results too.
const CONTACT_HEAD = ["Source ID","Checked UTC","Tries","Result","Kind of general address","General source","Legal source"];
const CONTACT_TIME = 150000;                        // Google allows timers 90 minutes a day in all: 2.5 minutes an hour
const siteOf_ = url => (/^https?:\/\/(?:www\.)?([a-z0-9.-]+)(?::\d+)?(?:[/?#]|$)/i.exec(url || "") || [])[1]?.toLowerCase() || "";
function contactSheet_() {
  const book = SpreadsheetApp.openById(SHEET_ID), sheet = book.getSheetByName("Contact finder") || book.insertSheet("Contact finder");
  if (!sheet.getLastRow()) { sheet.appendRow(CONTACT_HEAD); sheet.setFrozenRows(1); }
  return sheet;
}
function contactLog_(sheet) {                        // the newest line of each employer
  const last = sheet.getLastRow(), log = new Map();
  if (last > 1) for (const [id,at,tries,result,kind,emailAt,legalAt] of sheet.getRange(2,1,last-1,7).getValues())
    log.set(id,{id,at:String(at),tries:Number(tries),result,kind,emailAt,legalAt});
  return log;
}
function contactAdd_(sheet,rows) {
  const last = sheet.getLastRow(), extra = last + rows.length - sheet.getMaxRows();
  if (extra > 0) sheet.insertRowsAfter(sheet.getMaxRows(),extra);
  sheet.getRange(last+1,1,rows.length,7).setValues(rows);
  SpreadsheetApp.flush();
}
let inventoryRead;
function inventory_() {                             // employers and contacts that came with the portal itself (SOURCE_SEED)
  if (inventoryRead) return inventoryRead;
  const text = Utilities.ungzip(Utilities.newBlob(Utilities.base64Decode(SOURCE_SEED),"application/x-gzip")).getDataAsString("UTF-8");
  const {rows = [],leads = []} = JSON.parse(text);
  return inventoryRead = {known:new Map([...rows,...leads].map(r => [r.id,r])),leads};
}
// One wrong record never holds up the others: it is left out, and its result says why.
function saveContacts_(list) {
  const lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    const rows = new Map(sourceRecords_("sourceList",{}).rows.map(r => [r.id,r])), {known} = inventory_(), changes = [];
    for (const s of list) {
      const row = rows.get(s.id), typed = row?.fields || {}, have = {...known.get(s.id),...typed}, fields = {};
      if (blockedSource_(have)) continue;
      const got = {legal:s.got.legal,email:s.got.email,contact:s.contact,phone:s.phone,address:s.address};
      for (const [k,v] of Object.entries(got)) if (v && !have[k] && !(k in typed)) fields[k] = v;
      if (!Object.keys(fields).length) continue;
      const website = SOURCE_LINK.test(have.website || "") ? have.website : s.host ? "https://" + s.host + "/" : "";   // the bundled list may have "www.x.ca"
      changes.push({id:s.id,version:row?.version || 0,fields:{name:have.name || s.name,...(website && {website}),...fields}});
    }
    const refused = [];
    if (changes.length) sourceRecords_("sourceSave",{changes},refused);
    for (const r of refused) { const s = list.find(x => x.id === r.id); if (s) s.result = "Not saved: " + r.why; }
  } finally { lock.releaseLock(); }
}
// What the computer found, sent by the scraper's courier: signed messages in the tab "PC contacts",
// put there by the intake project. Column 4 of the first line holds the signing key; it is shown once, as part of the code for the computer.
function pcSheet_() {
  const book = SpreadsheetApp.openById(SHEET_ID);
  return book.getSheetByName("PC contacts") || book.insertSheet("PC contacts");
}
function pcLink_() {
  const key = (Utilities.getUuid() + Utilities.getUuid()).replace(/-/g,"");
  const sheet = pcSheet_();
  sheet.getRange(1,1,1,4).setValues([["Received UTC","State","Message","'" + key]]);
  sheet.setFrozenRows(1);
  SpreadsheetApp.flush();
  ScriptApp.getProjectTriggers().filter(t => t.getHandlerFunction() === "takeInContacts").forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger("takeInContacts").timeBased().everyHours(1).create();
  return INTAKE + "." + key;
}
function pcRow_(r,names) {
  const id = String(r?.id || ""), who = names.get(id);
  if (!who) return null;                                         // not in this portal (yet)
  const mail = v => typeof v === "string" && /^[^\s@]{1,64}@[a-z0-9.-]+\.[a-z]{2,24}$/i.test(v) ? v : "";
  const link = v => typeof v === "string" && v.length < 600 && /^https:\/\/[^@\s/]+(?:[/?#][^\s]*)?$/i.test(v) ? v : "";
  const words = (v,n) => typeof v === "string" ? v.replace(/\s+/g," ").trim().slice(0,n) : "";
  const unsafe = r.status === "unsafe", legal = unsafe ? "" : mail(r.legal), email = unsafe ? "" : mail(r.email);
  return {id,name:who.name,host:who.host,tries:1,got:{legal,email,kind:words(r.kind,40).replace(/[^\w ]/g,""),emailAt:email && link(r.emailAt),legalAt:legal && link(r.legalAt)},
    contact:unsafe ? "" : link(r.contact),phone:!unsafe && /^\d{3}-\d{3}-\d{4}$/.test(r.phone) ? r.phone : "",address:unsafe ? "" : words(r.address,300),
    result:unsafe ? "Unsafe: " + words(r.why,120) : legal ? "Copyright or legal address found" : email ? "General address found"
      : r.status === "failed" ? "Could not be read: " + words(r.why,120) : "No address published"};
}
// The hourly timer. It works while the portal is locked, and opens no web page of an employer. What went wrong is kept for the page:
// a group that could not be saved waits for the next hour, and the groups behind it go on.
const pcWaiting_ = sheet => {
  const last = sheet ? sheet.getLastRow() : 0;
  return last < 2 ? [] : sheet.getRange(2,2,last-1,1).getValues().flatMap(([state],i) => state === "waiting" ? [i+2] : []);
};
function takeInContacts() {
  const sheet = pcSheet_(), waiting = pcWaiting_(sheet);
  if (!waiting.length) return;
  let problem;
  try { problem = takeIn_(sheet,waiting,Date.now()); } catch (e) { problem = e.message; }
  if (problem) console.warn("Contacts from the computer could not all be saved. Trying again in an hour: " + problem);
  PropertiesService.getScriptProperties().setProperty("PC_PROBLEM",JSON.stringify(problem));
}
function takeIn_(sheet,waiting,start) {
  const res = UrlFetchApp.fetch("https://raw.githubusercontent.com/"+REPO+"/main/sources.json",{muteHttpExceptions:true});
  if (res.getResponseCode() !== 200) return "The list of employers could not be read.";
  const names = new Map(inventory_().leads.map(l => [l.id,{name:l.name,host:l.domain || siteOf_(l.website)}]));
  for (const s of JSON.parse(res.getContentText()).sources) names.set(s.id,{name:s.company,host:s.official_domain});
  const log = contactSheet_(), known = contactLog_(log), store = PropertiesService.getScriptProperties();
  let problem = "", newest = JSON.parse(store.getProperty("PC_CONTACTS") || "null")?.at || 0;
  while (waiting.length && Date.now() - start < CONTACT_TIME) {
    const taken = [], list = new Map();
    while (waiting.length && taken.length < 5 && list.size < 100) {      // a message has at most 150 employers, a save at most 250
      const row = waiting.shift(), text = sheet.getRange(row,3,1,1).getValues()[0][0];      // when Google cannot read it, it goes on waiting
      taken.push(row);
      let said;
      try { said = JSON.parse(text); } catch (_) { continue; }           // damaged: put aside
      for (const r of (Array.isArray(said?.rows) ? said.rows : []).slice(0,150)) { const s = pcRow_(r,names); if (s) list.set(s.id,s); }
      const counts = {}, at = Date.parse(said?.made) || 0;
      if (at < newest) continue;                                         // an older message that had to wait: the page shows the newest numbers
      newest = at;
      for (const [k,v] of Object.entries(said?.counts || {}).slice(0,12)) if (/^[a-z ]{1,30}$/.test(k) && Number.isInteger(v)) counts[k] = v;
      store.setProperty("PC_CONTACTS",JSON.stringify({at,counts}));
    }
    try {
      const all = [...list.values()];
      if (all.length) {
        saveContacts_(all);                                      // blank fields only, never for a blocked employer
        const news = all.filter(s => !/found$/.test(known.get(s.id)?.result || "") || /found$|^Unsafe/.test(s.result));
        if (news.length) contactAdd_(log,news.map(s => ["'" + s.id,"'" + new Date(Date.now()).toISOString(),s.tries,s.result,s.got.kind,s.got.emailAt,s.got.legalAt]));
      }
      for (const row of taken) sheet.getRange(row,2,1,2).setValues([["taken",""]]);
      SpreadsheetApp.flush();
    } catch (e) { problem = e.message; }
  }
  return problem;
}
function contactsPage_(data) {
  const store = PropertiesService.getScriptProperties(), timers = ScriptApp.getProjectTriggers();
  for (const t of timers) if (t.getHandlerFunction() === "findContacts") try { ScriptApp.deleteTrigger(t); } catch (_) { /* gone already */ }   // the old look-up at Google
  const code = data.link === true ? pcLink_() : undefined, pc = JSON.parse(store.getProperty("PC_CONTACTS") || "null");
  const waiting = pcWaiting_(SpreadsheetApp.openById(SHEET_ID).getSheetByName("PC contacts")).length;
  return {code,pc,waiting,stuck:waiting ? JSON.parse(store.getProperty("PC_PROBLEM") || '""') : "",
    linked:!!code || timers.some(t => t.getHandlerFunction() === "takeInContacts"),
    rows:[...contactLog_(contactSheet_()).values()].map(({id,result,emailAt,legalAt}) => ({id,result,emailAt,legalAt}))};
}
