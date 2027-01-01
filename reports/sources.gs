// Owner project only. All calls go through review() after both owner and session checks.
function sourceLive_() {
  const urls = ["https://raw.githubusercontent.com/"+REPO+"/main/sources.json", SITE+"board.json"];
  const [directory,board] = UrlFetchApp.fetchAll(urls.map(url=>({url,muteHttpExceptions:true}))).map(res=>{
    if (res.getResponseCode() !== 200) throw Error("Could not load the source directory. Please refresh.");
    return JSON.parse(res.getContentText());
  });
  const config = directory.sources;
  if (!Array.isArray(config) || !Array.isArray(board.sources)) throw Error("Incomplete source directory.");
  return {config:config.map(s=>({id:s.id,name:s.company,domain:s.official_domain,url:s.url,
    location:s.default_location||"",method:s.adapter,enabled:s.enabled!==false,slow:!!s.slow,
    note:s.off_note||s.note||"",sector:s.category||""})),counts:board.sources,open:board.count,stamp:board.made,
    controls:!!PropertiesService.getScriptProperties().getProperty("SOURCE_VARIABLE_TOKEN")};
}
const SOURCE_FIELDS = ("name website url email legal partner phone address contact terms location type sector person priority owner "+
  "estimate difficulty target progress blockers reason stage permission first last follow response expires restrictions evidence "+
  "notes tags mode method industry removal").split(" ");
const SOURCE_LINK = /^https?:\/\/[^@\s/]+(?:[/?#][^\s]*)?$/i;
const STOP_SOURCE = ["Do Not Collect","Permission Denied","Permission Revoked"];
function holdKey_(id,fields) {
  if (!/^(lead|manual)-/.test(id)) return id;
  const match = /^https?:\/\/(?:www\.)?([a-z0-9.-]+)(?:[/?#]|$)/i.exec(fields.website||"");
  if (!match) throw Error("Add the official employer website before blocking a future source.");
  return "@"+match[1].toLowerCase();
}
function blockedSource_(fields) {
  return STOP_SOURCE.includes(fields.permission) || fields.removal==="Requested" ||
    ["Paused","Discontinued","Completed"].includes(fields.mode);
}
// The settings GitHub's robots read: repository variables, reached with SOURCE_VARIABLE_TOKEN.
function variableToken_() {
  return PropertiesService.getScriptProperties().getProperty("SOURCE_VARIABLE_TOKEN") || "";
}
function variable_(path,options) {
  return UrlFetchApp.fetch("https://api.github.com/repos/"+REPO+"/actions/variables"+path,{...options,muteHttpExceptions:true,
    headers:{Authorization:"Bearer "+variableToken_(),Accept:"application/vnd.github+json"}});
}
function saveVariable_(name,value) {
  const code=variable_("/"+name,{}).getResponseCode(), create=code===404;
  if(!create && code!==200) throw Error("Could not read the setting on GitHub (error "+code+"). Check that SOURCE_VARIABLE_TOKEN has Variables access and has not expired.");
  const res=variable_(create?"":"/"+name,{method:create?"post":"patch",contentType:"application/json",payload:JSON.stringify({name,value})});
  if (![201,204].includes(res.getResponseCode())) throw Error("GitHub refused the change (error "+res.getResponseCode()+"). No changes saved.");
}
// Only source IDs or domain names go to GitHub. No permission reasons, contacts or messages.
function syncHolds_(all) {
  if (!variableToken_()) throw Error("No changes saved. Set up source controls in Apps Script before pausing or blocking collection.");
  const holds = new Set();
  for (const [id,row] of all) if (blockedSource_(row.fields)) holds.add(holdKey_(id,row.fields));
  const value = JSON.stringify([...holds].sort());
  if (value.length>48000) throw Error("Hold list too long. No changes saved.");
  for (const file of ["collect-jobs","workday-catchup","new-employers"]) {
    const res = UrlFetchApp.fetch("https://raw.githubusercontent.com/"+REPO+"/main/.github/workflows/"+file+".yml",{muteHttpExceptions:true});
    if(res.getResponseCode()!==200||!res.getContentText().includes("vars.JF_SOURCE_HOLDS"))
      throw Error("Source controls are not installed in all three workflows. No changes saved.");
  }
  saveVariable_("JF_SOURCE_HOLDS",value);
}
// refused: a list. A record that fails a check is then put there as {id,why} and the others are saved (the hourly timers).
// Without it one wrong record stops the whole save, so that the owner can correct it (the page).
function sourceRecords_(action,data,refused) {
  const book=SpreadsheetApp.openById(SHEET_ID);
  const sheet=book.getSheetByName("Job sources")||book.insertSheet("Job sources");
  if (!sheet.getLastRow()) {
    sheet.appendRow(["Source ID","Revision","Changed UTC","Record JSON","Edited fields"]);
    sheet.setFrozenRows(1);
  }
  const last=sheet.getLastRow(), all=new Map(),history={};
  const saved=last<2?[]:sheet.getRange(2,1,last-1,5).getValues();
  for(const [id,version,at,json,keys] of saved){
    all.set(id,{id,version,at,fields:JSON.parse(json)});
    if(!history[id]) history[id]=[];
    history[id].push({at,keys});
  }
  if(action==="sourceList")return {rows:[...all.values()],history};
  const changes=data.changes;
  if(!Array.isArray(changes)||!changes.length||changes.length>250)throw Error("Select 1 to 250 records.");
  const writes=[],versions=[],ids=new Set(),before=new Map(all);
  let sync=false;
  for(const change of changes)try{
    const {id,version,fields}=change;
    if(typeof id!=="string"||!/^[a-z0-9][a-z0-9-]{0,63}$/.test(id)||id==="constructor"||ids.has(id)||
       !fields||typeof fields!=="object"||Array.isArray(fields))throw Error("Invalid or repeated source.");
    ids.add(id);
    const prev=all.get(id)||{version:0,fields:{}};
    if(version!==prev.version)throw Error("Changed elsewhere. Refresh before saving.");
    const next={...prev.fields};
    const keys=[];
    for(const [k,v] of Object.entries(fields)){
      if(!SOURCE_FIELDS.includes(k)||typeof v!=="string"||v.length>3000)throw Error("Invalid field or text over 3,000 characters.");
      if(v && ["website","url","contact","terms","evidence"].includes(k)&&!SOURCE_LINK.test(v))
        throw Error("Use full http or https links.");
      if(v && ["email","legal","partner"].includes(k)&&!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v))throw Error("Check the email address.");
      if(v && k==="phone"&&!/^[\d(][\d ().x-]{6,39}$/.test(v))throw Error("Write the phone number like 416-555-0100.");
      if(v && ["target","first","last","follow","expires"].includes(k)&&!/^\d{4}-\d{2}-\d{2}$/.test(v))throw Error("Use YYYY-MM-DD for dates.");
      if(k==="mode"&&!["","Scheduled","Paused","Completed","Discontinued"].includes(v))throw Error("Invalid collection setting.");
      if(k==="permission"&&!["Not Reviewed","Not Contacted","Ready to Contact","Contacted","Awaiting Response","Follow-Up Required",
         "Permission Granted","Permission Granted with Conditions","Permission Denied","Permission Revoked","Do Not Collect","Requires Legal Review"].includes(v))
        throw Error("Invalid permission.");
      if(next[k]!==v){next[k]=v;keys.push(k);}
    }
    if(!next.name?.trim())throw Error("An employer or site name is required.");
    if(blockedSource_(prev.fields)&&!blockedSource_(next)&&!data.release)throw Error("Confirm resuming collection in the individual profile.");
    const at=new Date(Date.now()).toISOString(),json=JSON.stringify(next);
    if(json.length>42000)throw Error("Record too long. Shorten the notes.");
    if(blockedSource_(prev.fields)||blockedSource_(next))sync=true;
    const row={id,version:version+1,at,fields:next};
    all.set(id,row);versions.push(row);
    writes.push(["'"+id,version+1,"'"+at,json,keys.join(", ")]);
  }catch(error){
    if(!refused)throw error;
    refused.push({id:change?.id,why:error.message});
  }
  if(!writes.length)return versions;
  const extra=last+writes.length-sheet.getMaxRows();
  if(extra>0)sheet.insertRowsAfter(sheet.getMaxRows(),extra);
  if(sync)syncHolds_(all);
  try{
    sheet.getRange(last+1,1,writes.length,5).setValues(writes);
    SpreadsheetApp.flush();
  }catch(error){
    if(sync)syncHolds_(before);
    throw error;
  }
  return versions;
}

// Emails a chat collected: private Google Sheets in the owner's own Drive, named by ID in reports/email-sheets.json.
// The portal takes in each sheet once (sources.js fills only blank fields, through sourceSave and its checks).
const MAIL_COLUMNS = {"Source ID":"id","General email":"email","Copyright or legal":"legal","Contact page":"contact",Phone:"phone",Address:"address"};
function sourceMail_(data) {
  const store=PropertiesService.getScriptProperties(), done=JSON.parse(store.getProperty("SOURCE_MAIL_DONE")||"[]");
  const res=UrlFetchApp.fetch("https://raw.githubusercontent.com/"+REPO+"/main/reports/email-sheets.json",{muteHttpExceptions:true});
  if(res.getResponseCode()!==200)throw Error("Could not load the list of collected emails.");
  const sheets=JSON.parse(res.getContentText());
  if(!Array.isArray(sheets)||sheets.some(id=>typeof id!=="string"||!/^[A-Za-z0-9_-]{20,120}$/.test(id)))throw Error("The list of collected emails is damaged.");
  if(data.done!==undefined){
    if(!sheets.includes(data.done))throw Error("Unknown email sheet.");
    if(!done.includes(data.done))store.setProperty("SOURCE_MAIL_DONE",JSON.stringify([...done.filter(id=>sheets.includes(id)),data.done]));
    return {saved:true};
  }
  const skip=Array.isArray(data.skip)?data.skip:[], id=sheets.find(x=>!done.includes(x)&&!skip.includes(x));
  if(!id)return {id:""};
  try{
    const book=SpreadsheetApp.openById(id);
    if(book.getOwner()?.getEmail().toLowerCase()!==OWNER)throw Error("It is not your own file.");
    const [head,...lines]=book.getSheets()[0].getDataRange().getDisplayValues();
    if(!head.includes("Source ID"))throw Error("It has no Source ID column.");
    return {id,rows:lines.map(line=>{
      const row={};
      head.forEach((h,i)=>{if(Object.hasOwn(MAIL_COLUMNS,h)&&line[i].trim())row[MAIL_COLUMNS[h]]=line[i].trim()});
      return row;
    })};
  }catch(error){return {id,problem:error.message};}
}

function sourceLog_(id) {
  if(typeof id!=="string"||!/^[a-z0-9-]{1,40}$/.test(id))throw Error("Invalid source ID.");
  const path="data/raw/"+id+"/postings.json";
  const commits=github_("/commits?sha=main&per_page=5&path="+encodeURIComponent(path),{method:"get"});
  if(commits.getResponseCode()!==200)throw Error("Snapshot history unavailable. Try again later.");
  return JSON.parse(commits.getContentText()).map(c=>{
    if(!/^[a-f0-9]{40}$/.test(c.sha))throw Error("Invalid commit.");
    const url="https://github.com/"+REPO+"/commit/"+c.sha;
    try{
      const res=UrlFetchApp.fetch("https://raw.githubusercontent.com/"+REPO+"/"+c.sha+"/"+path,{muteHttpExceptions:true});
      const raw=JSON.parse(res.getContentText());
      return {url,at:raw.retrieved_at,count:raw.postings.length};
    }catch(_){return {url,at:c.commit.committer.date,count:null}}
  });
}
