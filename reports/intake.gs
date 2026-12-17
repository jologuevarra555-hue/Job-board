// Standalone, public web app. No read or update API.
function doPost(e) {
  const reply = result => ContentService.createTextOutput(JSON.stringify(result))
    .setMimeType(ContentService.MimeType.JSON);
  const reject = () => reply({received:false});
  const text = (s, n) => typeof s === "string" && s.length <= n;
  const lock = LockService.getScriptLock();
  try {
    if (!e.postData || e.postData.contents.length > 12000) return reject();
    const {kind, reason, details, job="", title="", employer="", requestId} = JSON.parse(e.postData.contents);
    if (!["job","site"].includes(kind) || !reasons[kind].includes(reason) ||
        !text(details,1500) || (reason === "Other" && !details.trim()) ||
        !text(job,1024) || !text(title,512) || !text(employer,256) ||
        (kind === "job" ? !job.trim() || !title.trim() : job || title || employer) ||
        !text(requestId,36) || !/^[a-f0-9-]{36}$/.test(requestId)) return reject();
    if (!lock.tryLock(5000)) return reject();
    const cache = CacheService.getScriptCache();
    if (cache.get(requestId)) return reply({received:true});
    const minute = "minute-" + Math.floor(Date.now()/60000);
    const count = Number(cache.get(minute) || 0);
    if (count >= 60) return reply({received:false,limited:true});
    const sheet = SpreadsheetApp.openById(SHEET_ID).getSheetByName("Reports");
    const row = sheet.getLastRow()+1;
    if (row < 2 || row > 50001) return reject();
    if (row > sheet.getMaxRows()) sheet.insertRowsAfter(row-1,500);
    const values = [row,Date.now(),kind,reason,details.trim(),job,title,employer,"New","",0,requestId];
    // Escape every untrusted string, including numeric-looking job keys.
    sheet.getRange(row,1,1,values.length).setValues([values.map(v =>
      typeof v === "string" && v ? "'" + v : v)]);
    SpreadsheetApp.flush();
    cache.put(requestId,"ok",3600);
    cache.put(minute,String(count+1),120);
    return reply({received:true});
  } catch (_) {
    return reject();
  } finally {
    if (lock.hasLock()) lock.releaseLock();
  }
}
