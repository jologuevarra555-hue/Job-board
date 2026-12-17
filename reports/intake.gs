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
    const now = Date.now();
    const store = PropertiesService.getScriptProperties();
    const fingerprint = input => Utilities.base64EncodeWebSafe(
      Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,JSON.stringify(input)));
    const duplicate = fingerprint([kind,reason,job,details.trim().toLowerCase()]);
    const target = fingerprint([kind,job,Math.floor(now/600000)]);
    const count = Number(cache.get(target) || 0);
    const minute = String(Math.floor(now/60000)), day = String(Math.floor(now/86400000));
    const recent = store.getProperty("minute") === minute ? Number(store.getProperty("recent")) : 0;
    const total = store.getProperty("day") === day ? Number(store.getProperty("total")) : 0;
    if (recent >= 20 || total >= 1000 || count >= 12) {
      if (!store.getProperty("warned") || now - Number(store.getProperty("warned")) >= 3600000) {
        console.warn("Report submission limit reached");
        SpreadsheetApp.openById(SHEET_ID).getSheetByName("Reports").getRange(1,13,1,1).setValues([[now]]);
        SpreadsheetApp.flush();
        store.setProperty("warned",String(now));
      }
      return reply({received:false,limited:true});
    }
    if (details.trim() && cache.get(duplicate)) return reply({received:true});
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
    cache.put(target,String(count+1),600);
    if (details.trim()) cache.put(duplicate,"ok",600);
    store.setProperties({minute,recent:String(recent+1),day,total:String(total+1)});
    return reply({received:true});
  } catch (_) {
    return reject();
  } finally {
    if (lock.hasLock()) lock.releaseLock();
  }
}
