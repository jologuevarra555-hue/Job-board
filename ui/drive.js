// Keeps a visitor's stars and Tracker in their own Google Drive instead of Job Finder's database: one file, "Job Finder
// data.json", which they can open, download or delete themselves. The permission Google grants (drive.file) reaches only
// files Job Finder made, never the rest of their Drive. The file: {version: 1, keys: [starred job keys], stages: {...}}.
export const SCOPE = "https://www.googleapis.com/auth/drive.file";
const FILES = "https://www.googleapis.com/drive/v3/files";
const UPLOAD = "https://www.googleapis.com/upload/drive/v3/files";
const NAME = "Job Finder data.json";
const OURS = "trashed = false and appProperties has { key='jobFinder' and value='data' }";

// kind: "expired" (Google's one-hour permission ran out), "refused" (no permission, or Drive is not switched on),
// "broken" (the file is not readable as Job Finder data; it is never overwritten) or "offline" (anything else)
export class DriveError extends Error {
  constructor(kind) { super(kind); this.kind = kind; }
}

const empty = () => ({version: 1, keys: [], stages: {}});
const isMap = v => !!v && typeof v === "object" && !Array.isArray(v);

// The same change Firestore's merge would make: objects are combined, everything else is replaced.
// What was inside before is copied, not altered, as the board may still be showing it.
export function merge(into, from) {
  for (const [k, v] of Object.entries(from)) {
    if (k === "__proto__") continue;
    into[k] = isMap(v) ? merge(isMap(into[k]) ? {...into[k]} : {}, v) : v;
  }
  return into;
}

// file: the file's id if it is known (Drive's search can miss a file made a moment ago)
export function drive(token, file = null, request = (...args) => fetch(...args)) {
  let id = file;

  async function call(url, options = {}) {
    let r;
    try {
      r = await request(url, {...options, cache: "no-store", credentials: "omit", referrerPolicy: "no-referrer",
        headers: {...options.headers, Authorization: "Bearer " + token}});
    } catch { throw new DriveError("offline"); }
    if (r.ok) return r;
    throw Object.assign(new DriveError(r.status === 401 ? "expired" : r.status === 403 ? "refused" : "offline"), {status: r.status});
  }

  async function find() {
    const query = new URLSearchParams({q: OURS, spaces: "drive", orderBy: "createdTime", pageSize: "1", fields: "files(id)"});
    const found = await (await call(FILES + "?" + query)).json();
    id = found.files?.[0]?.id || null;
    return id;
  }

  // The data in the file; null if there is no file (never made, or deleted by its owner).
  async function read() {
    if (!id && !await find()) return null;
    let text;
    try {
      // a file its owner put in the bin still opens, but would be gone for good in 30 days: it counts as deleted
      const {trashed} = await (await call(`${FILES}/${encodeURIComponent(id)}?fields=trashed`)).json();
      if (trashed) throw Object.assign(new DriveError("offline"), {status: 404});
      text = await (await call(`${FILES}/${encodeURIComponent(id)}?alt=media`)).text();
    } catch (e) {
      if (e.status !== 404) throw e;
      id = null;
      return null;
    }
    try {
      const data = JSON.parse(text);
      if (!Array.isArray(data.keys) || !isMap(data.stages)) throw new Error();
      return {version: 1, keys: data.keys.filter(k => typeof k === "string"), stages: data.stages};
    } catch { throw new DriveError("broken"); }
  }

  async function write(data) {
    const body = JSON.stringify(data);
    if (id) {
      await call(`${UPLOAD}/${encodeURIComponent(id)}?uploadType=media`,
        {method: "PATCH", headers: {"Content-Type": "application/json"}, body});
      return;
    }
    const edge = "jobfinder" + crypto.randomUUID();
    const details = JSON.stringify({name: NAME, mimeType: "application/json", appProperties: {jobFinder: "data"},
      description: "Your starred jobs and application dates from Job Finder. Deleting this file deletes them."});
    const made = await call(UPLOAD + "?uploadType=multipart&fields=id", {method: "POST",
      headers: {"Content-Type": "multipart/related; boundary=" + edge},
      body: `--${edge}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n${details}\r\n` +
        `--${edge}\r\nContent-Type: application/json\r\n\r\n${body}\r\n--${edge}--`});
    id = (await made.json()).id;
  }

  // Changes wait their turn. Each is made on the newest file, so another tab's or device's changes are kept.
  let turn = Promise.resolve();
  function change(edit) {
    const mine = turn.then(async () => {
      const data = await read() || empty();
      edit(data);
      await write(data);
      return data;
    });
    turn = mine.catch(() => {});
    return mine;
  }

  return {
    read, change,
    id: () => id,
    // to Drive's bin (kept 30 days), or gone for good
    async remove(forGood) {
      if (!id && !await find()) return;
      const url = `${FILES}/${encodeURIComponent(id)}`;
      await call(url, forGood ? {method: "DELETE"} :
        {method: "PATCH", headers: {"Content-Type": "application/json"}, body: JSON.stringify({trashed: true})});
      id = null;
    }
  };
}
