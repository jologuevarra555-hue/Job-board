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
function review(action, data) {
  owner_();
  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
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
      return {results:end < start ? [] : sheet.getRange(start,1,end-start+1,columns.length)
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
