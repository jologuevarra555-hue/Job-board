// ---- Ready for review: new employers that wait for the owner's Approve or Reject (Job sources, reports/public/finds.js) ----------
// Owner project only; every call goes through review() after the owner and session checks. The list is found.json, which the owner's
// computer leaves in the public job-inbox (docs/DEPARTMENTS.md). Everything in it is data: it is cut to the columns the page needs
// here, shown as plain text there, and checked once more by scripts/decide_employers.py before anything goes on the board.
const FIND_KEY = /^(?:new|off):[a-z0-9][a-z0-9.-]{0,150}$/, FIND_PRINT = /^[0-9a-f]{16}$/, FIND_SITE = /^(?:[a-z0-9-]{1,63}\.)+[a-z]{2,24}$/;
// This reason in looked_at.json is no final no: many of those were real employers with a short posting or one without a date (2027-01-01).
const FIND_AGAIN = /^no full, current postings of its own seen on (\d{4}-\d\d-\d\d)$/, FIND_DAY = /^\d{4}-\d\d-\d\d$/;
const FIND_GO = ["experiments","go on","",""];       // ends a pause of the experiments. No employer, and never shown as one
const FIND_WAIT = 65 * 60000;        // the workflow refuses a message older than an hour, so after this it did not work
const bareName_ = s => String(s || "").normalize("NFKD").toLowerCase().replace(/[^a-z0-9]/g,"");
const plainSite_ = s => String(s || "").toLowerCase().trim().replace(/^www\./,"");
const list_ = x => Array.isArray(x) ? x : [], dict_ = x => x && typeof x === "object" && !Array.isArray(x) ? x : {};
// One line, without invisible signs that could turn the text around.
const short_ = (s,n) => s == null || typeof s === "object" ? "" : String(s).replace(/[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2066-\u2069]+/g," ").trim().slice(0,n);
const count_ = n => Number.isSafeInteger(n) && n > 0 ? n : 0;
// The "print" of docs/DEPARTMENTS.md, worked out here from the settings that the page shows: the sign of scripts/add_found.py (fingerprint), which writes them as
// Python does. So nobody can show one job site and have another one signed. A number that Python writes otherwise (1.0) gives another print: then no Approve.
const inOrder_ = names => names.map(k => [Array.from(k,c => c.codePointAt(0).toString(16).padStart(6,"0")).join(""),k]).sort((a,b) => a[0] < b[0] ? -1 : 1).map(p => p[1]);
const asPython_ = v => Array.isArray(v) ? "[" + v.map(asPython_).join(", ") + "]" :
  v && typeof v === "object" ? "{" + inOrder_(Object.keys(v)).map(k => asPython_(k) + ": " + asPython_(v[k])).join(", ") + "}" :
  JSON.stringify(v).replace(/[\u007f-\uffff]/g,c => "\\u" + c.charCodeAt(0).toString(16).padStart(4,"0"));
function printOf_(row) {
  const full = x => !!x && typeof x === "object" && Object.keys(x).length > 0;
  try { return fingerprint_(asPython_(full(row.entry) ? row.entry : full(row.settings) ? row.settings : {})).slice(0,16); } catch (_) { return ""; }
}
function findFiles_() {
  const urls = ["jologuevarra555-hue/job-inbox/found/found.json",REPO + "/main/sources.json",REPO + "/main/discover/looked_at.json",
    REPO + "/main/discover/owner_choices.json",REPO + "/main/discover/owner_messages.json"];
  return UrlFetchApp.fetchAll(urls.map(url => ({url:RAW + url + "?t=" + Date.now(),muteHttpExceptions:true}))).map((res,i) => {
    const code = res.getResponseCode();
    if (code === 404 && i !== 1) return {};                       // nothing sent, or nothing chosen yet
    try { if (code === 200) return dict_(JSON.parse(res.getContentText())); } catch (_) { /* told below */ }
    throw Error(i ? "Could not read your employer list from GitHub. Try again in a minute." :
      "Could not read the list from your computer. Try again in a minute. It is made new every hour.");
  });
}
// What was sent and has no answer yet. Kept for six hours; after that owner_messages.json tells everything.
function findsSent_() {
  const cache = CacheService.getScriptCache(), list = JSON.parse(cache.get("findsSent") || "[]");
  return list.map(m => ({...m,keys:JSON.parse(cache.get("findsSent" + m.once) || "[]")}));
}
function finds_() {
  const [doc,main,looked,choices,messages] = findFiles_(), {key,token} = reviewSettings_();
  const found = dict_(doc.found), others = dict_(doc.others), scouted = dict_(doc.scouted), now = Date.now();
  const sources = list_(main.sources), byId = new Map(sources.map(s => [s.id,s]));
  const names = new Set(sources.map(s => bareName_(s.company))), sites = new Set(sources.map(s => plainSite_(s.official_domain)).filter(Boolean));
  const sent = findsSent_(), open = sent.filter(m => !messages[m.once]), busy = new Set(open.filter(m => now - m.at < FIND_WAIT).flatMap(m => m.keys));
  const answers = Object.values(messages).filter(m => m && m.at).sort((a,b) => String(a.at) < String(b.at) ? 1 : -1);
  const told = {};
  for (const m of answers) for (const [k,why] of Object.entries(dict_(m.refused))) told[k] ??= short_(why,300);
  // Left out by an earlier check, but the computer has looked again on a later day: back on the page, never among the clean ones.
  const again = (k,row) => { const no = String(looked[k] || "").match(FIND_AGAIN); return !!no && FIND_DAY.test(row.day) && row.day > no[1]; };
  // Already on the board, left out, or chosen: gone from the page. "The same employer" comes back once the computer has looked there.
  const settled = (k,row,to) => {
    if (!FIND_KEY.test(k) || busy.has(k) || Object.hasOwn(looked,k) && !again(k,row)) return true;
    const said = dict_(choices[k]);
    if (said.choice && (said.choice !== "same" || to && said.to === to)) return true;
    if (k.startsWith("off:")) return byId.get(k.slice(4))?.enabled !== false;
    return names.has(bareName_(row.name)) || sites.has(plainSite_(row.domain)) || sites.has(k.slice(4));
  };
  const moved = row => { const m = dict_(row.moved); return m.to ? {from:short_(m.from,100),to:plainSite_(short_(m.to,100)),proof:short_(m.proof,20)} : undefined; };
  // The same address with another ending (peelmc.com, now peelmc.ca): very likely the same employer, when its name is in the address too
  // (one employer of the list had its page at videotron.ca, now videotron.com). Asked first, and the owner may say yes to several at once.
  const bare = site => { const s = site.replace(/(\.(on|qc|bc|ab|mb|sk|ns|nb|nl|pe|yk|nt|nu|co|com|org|net))?\.[a-z]{2,}$/,"").replace(/-/g,""); return s.length > 3 && !s.includes(".") ? s : ""; };
  const ending = (name,to) => {
    const site = bare(to.to);
    return !!site && bare(plainSite_(to.from)) === site && (bareName_(name).includes(site) || String(name).split(/[^\p{L}\p{N}]+/u).map(bareName_).some(w => w.length > 3 && site.includes(w)));
  };
  const rows = [], unsure = [];
  for (const [k,value] of Object.entries(found)) {
    const row = dict_(value), off = k.startsWith("off:") && byId.get(k.slice(4)) || {}, entry = dict_(row.entry), trial = dict_(row.trial);
    if (!short_(row.name,120) || settled(k,row)) continue;             // a damaged row is no employer
    const flags = list_(trial.flags).slice(0,12).map(f => short_(f,120));
    const warnings = list_(row.warnings).slice(0,8).map(w => short_(w,200)).filter(Boolean);
    const back = again(k,row);
    if (back) warnings.unshift("An earlier check found no full, current posting here. Look at the titles first.");
    // What is shown here is what gets signed: this job site (print), this website (to) and this name.
    const note = short_(off.off_note || off.note,300), site = plainSite_(row.moved ? row.domain : off.official_domain || row.domain);
    const own = entry.url || off.url, url = short_(own || row.url,500);
    const print = FIND_PRINT.test(row.print) && url && url === own && printOf_(row) === row.print ? row.print : "";
    const clean = ["ready","empty"].includes(row.status) && !flags.length && !warnings.length && !note && !row.moved && !told[k];
    rows.push({key:k,clean,name:short_(row.name,120),site:FIND_SITE.test(site) ? site : "",url,jobs:count_(trial.jobs),
      away:count_(trial.abroad),old:count_(trial.old),titles:list_(trial.sample).slice(0,clean ? 3 : 6).map(s => [short_(list_(s)[0],90),short_(list_(s)[1],60)]),
      print,to:(k.startsWith("new:") || row.moved) && FIND_SITE.test(site) ? site : "",rank:Number.isFinite(row.rank) ? row.rank : 0,
      ...(back ? {again:true} : {}),...(clean ? {} : {flags,warnings,note,told:told[k] || "",moved:moved(row)})});
  }
  rows.sort((a,b) => !!a.again - !!b.again || b.rank - a.rank || b.jobs - a.jobs || (a.name < b.name ? -1 : 1));
  for (const [k,value] of Object.entries(others)) {
    const row = dict_(value), to = moved(row);
    if (row.status === "unsure" && to && FIND_SITE.test(to.to) && !settled(k,row,to.to)) unsure.push({key:k,name:short_(row.name,120),
      why:short_(dict_(row.moved).why,200),moved:to,to:/many organizations share/.test(dict_(row.moved).why) ? "" : to.to,...(ending(row.name,to) ? {ending:true} : {})});
  }
  for (const value of list_(scouted.unsure)) {
    const row = dict_(value), site = plainSite_(row.domain), k = short_(row.key || "new:" + (site || bareName_(row.name)),200);
    const may = plainSite_(short_(row.vouch,100)), to = FIND_SITE.test(may) ? may : "";       // "" for a reason about safety (scripts/scout.py)
    if (!settled(k,row,to)) unsure.push({key:k,name:short_(row.name,120),site:FIND_SITE.test(site) ? site : "",why:short_(list_(row.why).join(" ") || row.why,400),to});
  }
  unsure.sort((a,b) => !!b.ending - !!a.ending || (bareName_(a.name) < bareName_(b.name) ? -1 : 1));
  const called = k => k === FIND_GO[0] ? "The experiments" :
    short_(dict_(found[k] || others[k] || choices[k] || byId.get(k.slice(4))).name || byId.get(k.slice(4))?.company || k.slice(4),120);
  const told_ = m => Object.entries({...dict_(m.refused),...dict_(m.later)}).slice(0,200).map(([k,why]) => ({name:called(k),why:short_(why,300)}));
  // The owner's word stands in owner_choices.json until the computer hears it, at its next turn. A pause that is still told two days later is a new one.
  const go = dict_(choices[FIND_GO[0]]);
  const word = go.choice === FIND_GO[1] && FIND_DAY.test(go.day) ? Date.parse(go.day) : NaN;
  const asked = busy.has(FIND_GO[0]) || Date.parse(doc.made) - word < 2 * 86400000;
  const report = dict_(doc.report), tries = dict_(doc.experiments), code = list_(doc.needs_code);
  return {made:short_(doc.made,40),rows,unsure,canDecide:key.length >= 32 && !!token,
    done:answers.slice(0,3).map(m => ({at:m.at,approved:count_(m.approved),rejected:count_(m.rejected),same:count_(m.same),go:m.go_on === true,left:told_(m)})),
    sent:open.map(m => ({at:m.at,approve:m.approve,reject:m.reject,same:m.same,go:!!m.go,lost:now - m.at >= FIND_WAIT})),
    going:{week:short_(report.week,20),text:String(typeof report.text === "string" ? report.text : "").slice(0,8000),tries:!!doc.experiments,paused:short_(tries.paused,400),asked,
      problems:code.length,employers:code.reduce((n,c) => n + count_(dict_(c).employers),0)}};
}
// A choice is [key, "approve" or "reject" or "same", print, website, name]: what the owner saw. The robot does nothing when it finds anything else. A reject needs no name.
const isChoice_ = c => Array.isArray(c) && (c.length === 5 || c.length === 4 && c[1] === "reject") && c.every(x => typeof x === "string") && FIND_KEY.test(c[0]) &&
  ["approve","reject","same"].includes(c[1]) && (!c[2] || FIND_PRINT.test(c[2])) && (!c[3] || FIND_SITE.test(c[3])) && (c[1] !== "same" || !!c[3]) &&
  short_(c[4],120) === (c[4] ?? "") && (c[1] === "reject" || !!c[4]);
// Signs the owner's choices and starts the robot that carries them out (.github/workflows/employer-decision.yml). GitHub takes about
// 65,000 characters at a time, so a long list goes in parts. Each part has its own number, which the robot accepts once.
function findsSend_(data) {
  const go = c => JSON.stringify(c) === JSON.stringify(FIND_GO), choices = list_(data.choices);
  const {key,token} = reviewSettings_(), cache = CacheService.getScriptCache();
  if (!choices.length || choices.length > 5000 || new Set(choices.map(c => list_(c)[0])).size !== choices.length || 
      !choices.every(c => go(c) || isChoice_(c))) throw Error("Invalid choice.");
  if (choices.some(c => c[1] === "approve" && !c[2])) throw Error("Nothing was sent. The computer has not sent the newer list yet. Try again in a few hours.");
  if (key.length < 32 || !token) throw Error("Nothing was sent. Add REVIEW_KEY and GITHUB_REVIEW_TOKEN in Script properties first (see the setup guide).");
  const parts = [];
  let size = Infinity, done = 0;
  for (const c of choices) {
    const more = JSON.stringify(JSON.stringify(c)).length + 1;
    if (size + more > 50000 || parts.at(-1).length === 500) { parts.push([]); size = 0; }
    parts.at(-1).push(c);
    size += more;
  }
  for (const part of parts) {
    const once = Utilities.getUuid().replace(/-/g,"").toLowerCase(), at = Date.now(), payload = JSON.stringify({at,once,choices:part});
    const code = github_("/actions/workflows/employer-decision.yml/dispatches",{method:"post",contentType:"application/json",
      payload:JSON.stringify({ref:"main",inputs:{payload,signature:sign_("employers|" + payload,key)}})}).getResponseCode();
    if (code !== 204) {
      const why = code === 401 || code === 403 ? "GitHub refused the key (error " + code + "). It may have expired, or it needs Actions: Read and write." :
        code === 404 ? "GitHub cannot find the Employer decision robot. Was its pull request merged?" : "GitHub did not take it (error " + code + "). Try again in a minute.";
      if (!done) throw Error("Nothing was sent. " + why);
      return {sent:done,problem:why};
    }
    done += part.length;
    try {                                              // only for showing what is on its way
      const tally = what => part.filter(c => c[1] === what).length;
      cache.put("findsSent" + once,JSON.stringify(part.map(c => c[0])),21600);
      cache.put("findsSent",JSON.stringify([...JSON.parse(cache.get("findsSent") || "[]").filter(m => at - m.at < 21600000),
        {once,at,approve:tally("approve"),reject:tally("reject"),same:tally("same"),go:part.some(go)}]),21600);
    } catch (_) { /* then the page shows them again until they are done */ }
  }
  return {sent:done,problem:""};
}
