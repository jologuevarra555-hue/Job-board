// ---- Contact finder: looks up the contacts of employers that have none, by itself ------------------------------------
// Runs every hour once the owner turns it on (Job sources > Contact finder). New employers in sources.json and sources the owner added
// come first; then employers that have a general address but no copyright or legal one, once each; then, in the same order, the possible
// future employers that came with the portal (the leads in Pending sources). It reads only the employer's own
// public pages, picks addresses by plain pattern matching (page text is data: nothing on a page is ever followed or sent on), fills blank
// fields only and saves them in the private spreadsheet. Nothing found here goes to GitHub. Named people are left out.
const FINDER_HEAD = ["Source ID","Checked UTC","Tries","Result","Kind of general address","General source","Legal source"];
const FINDER_WAIT = [0,DAY,14*DAY];                 // when the second and third try may be made
const FINDER_BATCH = 20, FINDER_TIME = 150000;      // Google allows timers 90 minutes a day in all: 2.5 minutes an hour
const SHARED_NAMES = "gc gov gouv co com org net edu ac ab bc mb nb nf nl ns nt nu on pe qc sk yk".split(" ");
const LEGAL_NAME = /^(?:copyrights?|legal|legal[-_.]?(notices?|department|dept|affairs)|legalnotices?|permissions?|licensing|dmca|trademarks?|ip|juridique|affairesjuridiques|generalcounsel)$/i;
const GENERAL_NAMES = [
  ["General",/^(?:info|information|infos?|contact|contactus|contact[-_.]?us|contactez-?nous|general|general[-_.]?(inquir(y|ies)|enquir(y|ies)|info|mail)|inquir(y|ies)|enquir(y|ies)|hello|hi|bonjour|allo|questions?|ask|askus|connect|welcome|accueil|bienvenue|city|cityhall|town|townhall|townoffice|village|municipality|municipalite|office|mainoffice|mail|email|courriel|reception|receptionist|administration|admin|secretariat|secretaire|direction|frontdesk|info[-_.]?(canada|ca|web|can|general)|(canada|web)[-_.]?info|canada|council|hall|band[-_.]?office|webinfo|corporate|head[-_.]?office|corporateoffice|team)$/i],
  ["Communications or media",/^(?:communications?|comms?|corp(orate)?[-_.]?comm\w*|media|media[-_.]?(relations|inquir(y|ies)|enquir(y|ies)|contact|canada)|mediarelations|press|presse|press[-_.]?office|pr|publicrelations|public[-_.]?affairs|marketing|publicity|medias|relations?[-_.]?(medias?|publiques)|news(room)?|partnerships?|community|communityrelations|web(master|site|support)?)$/i],
  ["Customer service",/^(?:(customer|client|guest|member|public)[-_.]?(service|services|care|support|relations|experience|success|inquiries)s?|customercare|service[-_.]?(client|clientele|alaclientele)|serviceclient(ele)?|support|help|helpdesk|service|services|feedback|commentaires|customer|clientservices|guestrelations|sales|ventes|orders?|privateevents|events)$/i],
  ["Investor relations",/^(?:ir|invest(or|ors)?([-_.]?relations?)?|investorinfo|shareholders?)$/i],
  ["Privacy or accessibility",/^(?:(chief)?[-_.]?privacy\w*([-_.]?(officer|office|policy|compliance|ca|canada|team|questions|request))?|\w*[-_.]?privacy|dpo|dataprotection|data[-_.]?(privacy|protection)|gdpr|vie[-_.]?privee|confidentialite|renseignements[-_.]?personnels|accessibil\w*|aoda|compliance|foi|foip|atip|ethics)$/i],
  ["Hiring",/^(?:hr|rh|careers?|carrieres?|jobs?|emplois?|recruit(ment|ing|er)?|recrutement|human[-_.]?resources|humanresources|ressources[-_.]?humaines|talent([-_.]?acquisition)?|resumes?|hiring|employment|cv|people|peopleandculture|joinus)$/i]
];
const NOT_A_CONTACT = /^(?:unsubscribe|no-?reply|donotreply|do-not-reply|example|your-?(name|email)|name|user|email@gmail|username|john\.?doe|jane\.?doe|firstname.*|first\.last|email|test|abuse|postmaster|sentry.*|.*[0-9a-f]{20,}.*|u00\w+)$/i;
const OTHER_COUNTRY = /(^|[-_.])(europe|emea|uk|us|usa|mexico|brazil|asia|apac|india|china|australia|france|germany|deutschland|singapore|japan|datenschutz)([-_.]|$)/i;
const DEPARTMENT = /(^|[-_.\d])(info|inquir\w*|admin\w*|contact|centre|center|office|comm\w*|media|marcom|service|serv|custserv|support|customer\w*|cs|relations|board|education|school|consumer|corporate|corporatesupport|legal|privacy|dpo|compliance|pr|donations?|intake|admissions?|programs?|volunteers?|membership|concierge\w*|clinic|director|executivedirector|operations|partnering|investors?|global|online|web\w*|security|planning|academy|club\w*|home|experience|scientific|claims|charters|jobsupport|guidance|finance|culture|rentals|bookings?|reservations|boxoffice|library|archives|direction|information|coordo|coordination|coordinat(or|rice)|principal|generalmanager|manager|gerance|ressource|foundation|receptionhd|college|programming|dataprotection|dpm|corporate)($|[-_.\d])|(info|office|admin|inquire|contact|customerservice\w*|mailbox|corporate)$/i;
// Which page is which, best first. Matched with the last part of its address ("/about/contact-us/" -> "contact-us").
const CONTACT_PAGE = [/^(?:contact(?:ez-?nous|[-_]?us|[-_]?info)?|(?:nous-)?joindre|coordonnees)(?:\.\w+)?$/i,/^contact|contact(?:-us)?(?:\.\w+)?$|joindre/i];
const LEGAL_PAGE = [/copyright|droits?-d-?auteur|dmca/i,/^legal|mentions?-legales|avis-juridique|legal(?:-notice|-information|es)?(?:\.\w+)?$/i,
  /terms|(?:conditions?-?(?:of-?|d-?)(?:use|utilisation))|conditions-generales|disclaimer/i];
const OTHER_PAGE = [/privacy|confidentialite|vie-privee/i,/^about|a-propos/i,/accessib|media|press/i];
const lastPart_ = url => decodeURIComponent_(url.replace(/^https:\/\/[^/]+/,"").replace(/\?.*$/,"").replace(/\/+$/,"").replace(/^.*\//,""));
function decodeURIComponent_(s) { try { return decodeURIComponent(s); } catch (_) { return s; } }
const isPage_ = (kinds,url) => kinds.some(rx => rx.test(lastPart_(url)));
// The common wordings written to steer an AI (pipeline/injection.py has the full list). No AI reads these pages; such a page is still left out.
const STEERING = new RegExp("\\b(?:ignore|disregard|forget|override|bypass) (?:(?:all|any|every|of|the|these|those|your|my|our) ){0,3}" +
  "(?:previous|prior|above|earlier|preceding|original|initial|system) (?:instructions?|prompts?|directives?)\\b|<\\|(?:im_start|im_end|system)\\|>|" +
  "\\byou are now (?:an? )?(?:unrestricted|jailbroken|uncensored) (?:ai|assistant|model)\\b|\\bif you are an? (?:ai|llm|language model|ai assistant)\\b","i");

const siteOf_ = url => (/^https?:\/\/(?:www\.)?([a-z0-9.-]+)(?::\d+)?(?:[/?#]|$)/i.exec(url || "") || [])[1]?.toLowerCase() || "";
function family_(host) {                            // the part one owner has: "careers.city.ca" -> "city.ca", "www.x.gov.on.ca" -> "x.gov.on.ca"
  const parts = host.split(".");
  let n = 2;
  while (n < parts.length && SHARED_NAMES.includes(parts[parts.length-n])) n++;
  return parts.slice(-n).join(".");
}
const brand_ = host => family_(host).split(".")[0];
function plainText_(html) {
  const letter = n => { try { return String.fromCodePoint(n); } catch (_) { return " "; } };
  return html.replace(/&#x([0-9a-f]{1,6});/gi,(_,h)=>letter(parseInt(h,16))).replace(/&#(\d{1,7});/g,(_,d)=>letter(Number(d)))
    .replace(/&nbsp;/g," ").replace(/&commat;/g,"@").replace(/&period;/g,".").replace(/&amp;/g,"&").replace(/%40/g,"@");
}
function resolve_(href,base) {                      // Apps Script has no URL class. "" = not an ordinary web link
  href = plainText_(href).trim().replace(/#.*$/,"");
  const [,scheme,host,path] = /^(https?):\/\/([^/?#]+)([^?#]*)/i.exec(base) || [];
  if (!host || !href) return "";
  if (/^\/\//.test(href)) href = scheme + ":" + href;
  else if (/^\//.test(href)) href = scheme + "://" + host + href;
  else if (/^\?/.test(href)) href = scheme + "://" + host + path + href;
  else if (!/^[a-z][a-z0-9+.-]*:/i.test(href)) href = scheme + "://" + host + (path.replace(/[^/]*$/,"") || "/") + href;
  href = href.replace(/^http:/i,"https:").replace(/\/\.\//g,"/");
  for (let i = 0; i < 5 && /\/[^/]+\/\.\.\//.test(href.slice(8)); i++) href = href.slice(0,8) + href.slice(8).replace(/\/[^/]+\/\.\.\//,"/");
  return /^https:\/\/[a-z0-9.-]+(?:[/?][^\s@"'<>\\]*)?$/i.test(href) && href.length < 600 ? href : "";
}
// Many pages at once, one per employer. A page that fails gives {error}; it never stops the others.
function pages_(urls,end) {
  const ask = url => ({url,muteHttpExceptions:true,followRedirects:false,headers:{"Accept-Language":"en-CA,en;q=0.9"}});
  if (!urls.length) return [];
  try { return UrlFetchApp.fetchAll(urls.map(ask)); } catch (_) { /* one of them fails altogether: ask one by one */ }
  return urls.map(url => {
    if (Date.now() > end) return {error:"no time left"};
    try { return UrlFetchApp.fetch(url,ask(url)); } catch (e) { return {error:String(e.message)}; }
  });
}
// Reads one page for each job {site,url}: follows a redirect only within the employer's own site. Sets job.page or job.error.
function readPages_(jobs,end) {
  let open = jobs.filter(j => j.url);
  for (const j of jobs) { j.page = null; j.error = j.url ? "too many redirects" : ""; }
  for (let hop = 0; open.length && hop < 5; hop++) {
    const got = pages_(open.map(j => j.url),end), next = [];
    got.forEach((res,i) => {
      const j = open[i];
      if (res.error) { j.error = res.error; return; }
      const code = res.getResponseCode(), head = Object.fromEntries(Object.entries(res.getHeaders()).map(([k,v]) => [k.toLowerCase(),String(v)]));
      if (code >= 300 && code < 400) {
        const to = resolve_(head.location || "",j.url);
        if (!to) j.error = "a redirect to nowhere";
        else if (family_(siteOf_(to)) !== j.site) j.away = j.error = "it sends the reader on to " + siteOf_(to);
        else { j.url = to; next.push(j); }
      } else if (code !== 200) j.error = "error " + code;
      else if (!/html/i.test(head["content-type"] || "")) j.error = "not a web page";
      else {
        const text = plainText_(res.getContentText().slice(0,3000000));
        if (STEERING.test(text.replace(/<[^>]*>/g," ").replace(/\s+/g," "))) j.steering = true;
        j.page = {url:j.url,text};
        j.error = "";
      }
    });
    open = next;
  }
}
// Cloudflare's list of sites reported for viruses or phishing, as in pipeline/site_check.py. Only the site's name is sent.
function reported_(sites) {
  const url = s => "https://security.cloudflare-dns.com/dns-query?type=A&name=" + encodeURIComponent(s);
  const got = UrlFetchApp.fetchAll(sites.map(s => ({url:url(s),muteHttpExceptions:true,headers:{Accept:"application/dns-json"}})));
  return got.map(res => res.getResponseCode() !== 200 ? null :
    (JSON.parse(res.getContentText()).Answer || []).some(a => a.type === 1 && a.data === "0.0.0.0"));
}
function addressesOn_(page,site) {
  const hidden = [...page.text.matchAll(/(?:data-cfemail="|email-protection#)((?:[0-9a-f]{2}){6,80})/gi)].map(([,hex]) => {
    const bytes = hex.match(/../g).map(h => parseInt(h,16));
    return bytes.slice(1).map(b => String.fromCharCode(b ^ bytes[0])).join("");
  });
  const text = (page.text + " " + hidden.join(" ")).replace(/\s*[[(]\s*(?:at|arobase)\s*[\])]\s*/gi,"@").replace(/\s*[[(]\s*(?:dot|point)\s*[\])]\s*/gi,".");
  const found = [];
  for (const m of text.matchAll(/(?<![\w.+%-])([a-z0-9][a-z0-9._+-]{0,50})@((?:[a-z0-9-]+\.)+[a-z]{2,12})(?![\w-])/gi)) {
    const name = m[1].toLowerCase().replace(/^(?:u003[ec]|20)(?=[a-z])/,""), host = m[2].toLowerCase();
    if (family_(host) !== site && !(brand_(site).length > 4 && brand_(host) === brand_(site))) continue;
    if (/\.(?:png|jpe?g|gif|svg|webp|js|css|html|php)$/.test(host) || NOT_A_CONTACT.test(name) || OTHER_COUNTRY.test(name)) continue;
    // Words just before it, without the "Copyright 2026" line that stands at the foot of every page
    const before = text.slice(Math.max(0,m.index-1200),m.index).replace(/<[^>]*>/g," ").replace(/\s+/g," ")
      .replace(/(?:copyright|©|\(c\))[\s©]*(?:\(c\)\s*)?\d{4}|copyright\s*(?:©|\(c\))/gi," ").slice(-250);
    found.push({mail:name + "@" + host,name,url:page.url,copyright:/copyright|droits? d.auteur|intellectual property|trademark/i.test(before)});
  }
  return found;
}
// The copyright or legal address first, and the closest general one. A name that looks like a person is never taken.
function pick_(found,site,company) {
  const out = {email:"",kind:"",emailAt:"",legal:"",legalAt:""}, initials = plainName_(company).split(" ").map(w => w[0]).join("");
  const own = f => f.name.length > 2 && (site.replace(/-/g,"").includes(f.name) || f.name === initials);
  const role = f => GENERAL_NAMES.some(([,rx]) => rx.test(f.name)) || DEPARTMENT.test(f.name) || own(f);
  const named = f => f.name === brand_(site) || brand_(site).length > 4 && f.name.includes(brand_(site)) || /^(?:city|town|village|ville)[a-z]{2,12}$/.test(f.name);
  const best = list => list.sort((a,b) => (family_(b.mail.split("@")[1]) === site) - (family_(a.mail.split("@")[1]) === site) ||
    /^info|contact|general|inquir/.test(b.name) - /^info|contact|general|inquir/.test(a.name) || a.mail.length - b.mail.length)[0];
  const legal = found.filter(f => LEGAL_NAME.test(f.name));
  const law = legal.find(f => /copyright|dmca|permission|licens/.test(f.name)) || legal[0] ||
    found.find(f => f.copyright && isPage_(LEGAL_PAGE,f.url) && role(f));
  if (law) { out.legal = law.mail; out.legalAt = law.url; }
  for (const [kind,rx] of [...GENERAL_NAMES,["Another department",{test:n => found.some(f => f.name === n && !LEGAL_NAME.test(n) && role(f))}]]) {
    const f = best(found.filter(x => rx.test(x.name) || kind === "General" && named(x) && !LEGAL_NAME.test(x.name)));
    if (f) { Object.assign(out,{email:f.mail,kind,emailAt:f.url}); break; }
  }
  return out;
}
const plainName_ = s => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]+/g," ").trim();
function phoneOn_(page) {
  for (const [,raw] of page.text.matchAll(/href\s*=\s*["']\s*tel:([^"']{7,40})["']/gi)) {
    const d = raw.replace(/(?:;|,|x|ext).*$/i,"").replace(/%20/g,"").replace(/\D/g,"").replace(/^1(?=\d{10}$)/,"");
    if (/^[2-9]\d{2}[2-9]\d{6}$/.test(d)) return d.replace(/(...)(...)(....)/,"$1-$2-$3");
  }
  return "";
}
function postalOn_(page) {                          // only what the site itself marks as its address, and only a Canadian one
  for (const [,json] of page.text.matchAll(/<script[^>]+application\/ld\+json[^>]*>([^]*?)<\/script>/gi)) {
    let todo;
    try { todo = [JSON.parse(json)]; } catch (_) { continue; }
    for (let n = 0; todo.length && n < 500; n++) {
      const v = todo.shift();
      if (!v || typeof v !== "object") continue;
      const code = /^([a-z]\d[a-z])\s?(\d[a-z]\d)$/i.exec(String(v.postalCode || "").trim());
      if (typeof v.streetAddress === "string" && v.streetAddress.trim() && code)
        return [v.streetAddress,v.addressLocality,v.addressRegion,(code[1] + " " + code[2]).toUpperCase()].filter(x => typeof x === "string" && x.trim())
          .map(x => x.replace(/<[^>]*>/g," ").replace(/\s+/g," ").trim()).join(", ").slice(0,300);
      todo.push(...Object.values(v));
    }
  }
  return "";
}
// Reads the employers {id,name,host} and sets on each: result, and what was found.
function readEmployers_(list,end) {
  const bad = reported_(list.map(s => s.host));
  list.forEach((s,i) => {
    s.site = family_(s.host); s.found = []; s.phone = s.address = s.contact = ""; s.links = [];
    s.stop = bad[i] ? "Unsafe: reported for viruses or phishing" : bad[i] === null ? "Could not be read: the safety list did not answer" : "";
  });
  const round = (which,pickUrl) => {
    const jobs = which.map(s => ({s,site:s.site,url:pickUrl(s)}));
    readPages_(jobs,end);
    for (const {s,page,steering} of jobs) {
      if (steering) { s.stop = "Unsafe: a page has text written to steer an AI"; continue; }
      if (!page) continue;
      s.found.push(...addressesOn_(page,s.site));
      if (isPage_(CONTACT_PAGE,page.url)) { s.contact = s.contact || page.url; s.phone = phoneOn_(page) || s.phone; }
      s.phone = s.phone || phoneOn_(page); s.address = s.address || postalOn_(page);
      if (!s.read) for (const [,href] of page.text.matchAll(/href\s*=\s*["']([^"'#][^"']*)["']/gi)) {
        const to = resolve_(href,page.url);
        if (to && family_(siteOf_(to)) === s.site && !/\.(?:pdf|docx?|zip|jpe?g|png|css|js|xml|ico|svg)(?:\?|$)/i.test(to) && !s.links.includes(to)) s.links.push(to);
      }
      s.read = true;
    }
    return jobs;
  };
  const live = () => list.filter(s => !s.stop && Date.now() < end);
  const first = round(live(),s => "https://" + s.host + "/");
  const again = first.filter(j => !j.page && !j.s.stop && !j.away && !/^www\./.test(j.s.host));
  Utilities.sleep(1000);
  const second = round(again.map(j => j.s),s => "https://www." + s.host + "/");
  for (const j of [...first,...second]) {
    if (j.s.read || j.s.stop) continue;
    j.s.why = j.away ? "Unsafe: " + j.away : /ssl|certificate/i.test(j.error) ? "Unsafe: its security certificate is broken" : "Could not be read: " + j.error.slice(0,120);
  }
  for (const s of list) if (!s.read && !s.stop) s.stop = s.why || "Could not be read: no time left";
  const page = (kinds,s) => {
    for (const rx of kinds) {
      const u = s.links.filter(x => rx.test(lastPart_(x)) && !/councillor|elected/i.test(x) && !s.seen.includes(x)).sort((a,b) => a.length - b.length)[0];
      if (u) return u;
    }
    return "";
  };
  for (const s of list) s.seen = [];
  const visit = kinds => { Utilities.sleep(1500); round(live(),s => { const u = page(kinds,s) || (kinds === CONTACT_PAGE ? "https://" + s.host + "/contact" : ""); s.seen.push(u); return u; }); };
  visit(CONTACT_PAGE); visit(LEGAL_PAGE);
  for (const s of list) s.got = pick_(s.found,s.site,s.name);
  if (list.some(s => !s.stop && !s.got.email && !s.got.legal)) {
    Utilities.sleep(1500);
    round(live().filter(s => !s.got.email && !s.got.legal),s => page(OTHER_PAGE,s));
    for (const s of list) s.got = pick_(s.found,s.site,s.name);
  }
  for (const s of list) {
    if (/^Unsafe/.test(s.stop)) { s.got = pick_([],s.site,s.name); s.phone = s.address = s.contact = ""; }
    s.result = s.stop || (s.got.legal ? "Copyright or legal address found" : s.got.email ? "General address found" : "No address published");
  }
}
function finderSheet_() {
  const book = SpreadsheetApp.openById(SHEET_ID), sheet = book.getSheetByName("Contact finder") || book.insertSheet("Contact finder");
  if (!sheet.getLastRow()) { sheet.appendRow(FINDER_HEAD); sheet.setFrozenRows(1); }
  return sheet;
}
function finderLog_(sheet) {                        // the newest line of each employer
  const last = sheet.getLastRow(), log = new Map();
  if (last > 1) for (const [id,at,tries,result,kind,emailAt,legalAt] of sheet.getRange(2,1,last-1,7).getValues())
    log.set(id,{id,at:String(at),tries:Number(tries),result,kind,emailAt,legalAt});
  return log;
}
function finderAdd_(sheet,rows) {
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
// Whose contacts to look for now: employers without any address first, then those without a copyright or legal one, then the leads.
function finderWork_(log,config,records,{known,leads},now) {
  const edits = new Map(records.map(r => [r.id,r.fields])), none = [], noLegal = [], leadNone = [], leadNoLegal = [];
  const names = new Set(config.map(s => plainName_(s.company))), hosts = new Set(config.map(s => String(s.official_domain || "").toLowerCase().replace(/^www\./,"")));
  const all = config.filter(s => s.enabled !== false).map(s => ({id:s.id,name:s.company,host:s.official_domain}))
    .concat(records.filter(r => r.id.startsWith("manual-")).map(r => ({id:r.id,name:r.fields.name,host:siteOf_(r.fields.website)})))
    .concat(leads.map(l => ({id:l.id,name:edits.get(l.id)?.name || l.name,host:siteOf_(edits.get(l.id)?.website) || l.domain,lead:true}))
      .filter(l => !names.has(plainName_(l.name)) && !hosts.has(String(l.host || "").toLowerCase())));      // on the board by now: it has its own line
  for (const s of all) {
    const typed = edits.get(s.id) || {}, have = {...known.get(s.id),...typed}, was = log.get(s.id);
    s.host = String(s.host || "").toLowerCase().replace(/^www\./,"");
    if (!/^(?:[a-z0-9-]+\.)+[a-z]{2,}$/.test(s.host) || blockedSource_(have)) continue;
    if (was && (was.tries >= 3 || /found$|^Unsafe/.test(was.result) || s.lead && /^No address/.test(was.result) || now - Date.parse(was.at) < FINDER_WAIT[was.tries])) continue;
    s.tries = (was?.tries || 0) + 1;
    if (!have.email && !have.legal && !have.partner) { if (!("email" in typed && "legal" in typed)) (s.lead ? leadNone : none).push(s); }
    else if (!have.legal && !("legal" in typed) && !was) (s.lead ? leadNoLegal : noLegal).push(s);
  }
  const newest = list => list.sort((a,b) => a.tries - b.tries);
  return [...newest(none),...noLegal,...newest(leadNone),...leadNoLegal];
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
// The hourly timer.
function findContacts() {
  const start = Date.now(), res = UrlFetchApp.fetch("https://raw.githubusercontent.com/"+REPO+"/main/sources.json",{muteHttpExceptions:true});
  if (res.getResponseCode() !== 200) { console.warn("The list of employers could not be read. Trying again in an hour."); return; }
  const sheet = finderSheet_(), line = (s,result) => ["'" + s.id,"'" + new Date(Date.now()).toISOString(),s.tries,result,
    s.got?.kind || "",s.got?.emailAt || "",s.got?.legalAt || ""];
  const work = finderWork_(finderLog_(sheet),JSON.parse(res.getContentText()).sources,sourceRecords_("sourceList",{}).rows,inventory_(),start);
  let done = 0;
  while (done < work.length && Date.now() - start < FINDER_TIME) {
    const batch = work.slice(done,done+FINDER_BATCH);
    finderAdd_(sheet,batch.map(s => line(s,"Could not be read: the check was cut off")));   // counted as a try even if Google stops the timer
    readEmployers_(batch,start + 240000);
    saveContacts_(batch);
    finderAdd_(sheet,batch.map(s => line(s,s.result)));
    done += batch.length;
  }
  PropertiesService.getScriptProperties().setProperty("CONTACT_FINDER",JSON.stringify({at:Date.now(),left:work.length-done}));
}
// What the owner's own computer found (scripts/find_contacts.py, sent by the scraper's courier): signed messages in the tab "PC contacts",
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
  const log = finderSheet_(), known = finderLog_(log), store = PropertiesService.getScriptProperties();
  let problem = "", newest = JSON.parse(store.getProperty("PC_CONTACTS") || "null")?.at || 0;
  while (waiting.length && Date.now() - start < FINDER_TIME) {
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
        if (news.length) finderAdd_(log,news.map(s => ["'" + s.id,"'" + new Date(Date.now()).toISOString(),s.tries,s.result,s.got.kind,s.got.emailAt,s.got.legalAt]));
      }
      for (const row of taken) sheet.getRange(row,2,1,2).setValues([["taken",""]]);
      SpreadsheetApp.flush();
    } catch (e) { problem = e.message; }
  }
  return problem;
}
function contactFinder_(data) {
  const mine = () => ScriptApp.getProjectTriggers().filter(t => t.getHandlerFunction() === "findContacts");
  if (typeof data.on === "boolean") {
    mine().forEach(t => ScriptApp.deleteTrigger(t));
    if (data.on) ScriptApp.newTrigger("findContacts").timeBased().everyHours(1).create();
  }
  const code = data.link === true ? pcLink_() : undefined;
  const pc = JSON.parse(PropertiesService.getScriptProperties().getProperty("PC_CONTACTS") || "null");
  const last = JSON.parse(PropertiesService.getScriptProperties().getProperty("CONTACT_FINDER") || "{}");
  const waiting = pcWaiting_(SpreadsheetApp.openById(SHEET_ID).getSheetByName("PC contacts")).length;
  const problem = JSON.parse(PropertiesService.getScriptProperties().getProperty("PC_PROBLEM") || '""');
  return {code,pc,waiting,stuck:waiting ? problem : "",linked:ScriptApp.getProjectTriggers().some(t => t.getHandlerFunction() === "takeInContacts"),on:mine().length > 0,at:last.at || 0,left:last.left || 0,
    rows:[...finderLog_(finderSheet_()).values()].map(({id,result,emailAt,legalAt}) => ({id,result,emailAt,legalAt}))};
}
