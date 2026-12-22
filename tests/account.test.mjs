import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";

const load = name => readFileSync(new URL("../ui/" + name, import.meta.url), "utf8");
const {drive, merge, SCOPE} = await import("data:text/javascript," + encodeURIComponent(load("drive.js")));

// A stand-in for Google Drive's files: {id: {body, trashed, ours}}. fail: the status every call gets instead.
function fakeDrive() {
  const g = {files: {}, fail: 0, calls: [], hidden: false};
  const reply = (status, body = "") => ({ok: status < 300, status, text: async () => body, json: async () => JSON.parse(body)});
  g.fetch = async (address, {method = "GET", body, headers}) => {
    const url = new URL(address), id = url.pathname.split("/files/")[1];
    g.calls.push(method + " " + url.pathname);
    assert.match(headers.Authorization, /^Bearer pass/);
    if (g.fail) return reply(g.fail);
    if (method === "POST") {
      const name = "file" + (Object.keys(g.files).length + 1);
      g.files[name] = {body: body.split("\r\n\r\n")[2].split("\r\n--")[0]};
      return reply(200, JSON.stringify({id: name}));
    }
    if (!id) return reply(200, JSON.stringify({files: g.hidden ? [] : Object.keys(g.files).filter(k => !g.files[k].trashed).map(k => ({id: k}))}));
    if (!g.files[id]) return reply(404);
    if (method === "DELETE") { delete g.files[id]; return reply(204); }
    if (method === "PATCH" && url.pathname.startsWith("/upload")) { g.files[id].body = body; return reply(200, "{}"); }
    if (method === "PATCH") { Object.assign(g.files[id], JSON.parse(body)); return reply(200, "{}"); }
    return url.searchParams.get("alt") ? reply(200, g.files[id].body) : reply(200, JSON.stringify({trashed: !!g.files[id].trashed}));
  };
  return g;
}

function setup() {
  const ui = {login: {}, syncStatus: {}};
  const t = {ui, writes: [], popups: 0, popupFails: false};
  const kept = () => { const m = new Map(); return {getItem: k => m.get(k) ?? null, setItem: (k, v) => m.set(k, v), removeItem: k => m.delete(k)}; };
  t.google = fakeDrive();
  const sdk = {
    MARK: "storage:drive:", HINT: "jf-storage", PASS: "jf-drive", SCOPE, merge, TextEncoder,
    drive: (token, file) => drive(token, file, t.google.fetch), localStorage: kept(), sessionStorage: kept(),
    setTimeout: fn => { t.later = fn; }, clearTimeout: () => { t.later = null; },
    document: {getElementById: id => ui[id], addEventListener: () => {}},
    initializeApp: () => ({}), initializeAuth: () => (t.auth = {}), getFirestore: () => ({}),
    browserSessionPersistence: {}, browserPopupRedirectResolver: {},
    GoogleAuthProvider: Object.assign(function () { this.addScope = s => { this.scope = s; }; this.setCustomParameters = () => {}; },
      {credentialFromResult: r => r?.pass && {accessToken: r.pass}}),
    signInWithPopup: async () => {
      t.popups++;
      if (t.popupFails) throw Object.assign(new Error("closed"), {code: "auth/popup-closed-by-user"});
    },
    signOut: async () => {},
    reauthenticateWithPopup: async (user, provider) => {
      t.confirms = (t.confirms || 0) + 1;
      if (t.popupFails) throw new Error("closed");
      return {user, pass: provider.scope && "pass" + t.confirms};
    },
    deleteUser: async user => { if (t.deleteFails) throw new Error("no"); t.deleted = user.uid; },
    writeBatch: () => ({gone: [], put: {}, delete(path) { this.gone.push(path); }, set(path, data) { this.put[path] = data; },
      async commit() {
        if (t.batchFails) throw new Error("offline");
        t.gone = this.gone;
        t.put = this.put;
        t.server?.(this);
      }}),
    onAuthStateChanged: (_, fn) => { t.change = fn; },
    doc: (_, ...parts) => parts.join("/"),
    onSnapshot: (path, opts, fn, fail) => {
      if (path.startsWith("applications/")) { t.notifyStages = fn; t.failStages = fail; }
      else t.notify = fn;
      return () => {};
    },
    arrayUnion: (...add) => ({add}), arrayRemove: remove => ({remove}), deleteField: () => "DELETE",
    setDoc: (path, data, options) => {
      assert.equal(options.merge, true);
      t.writes.push([path, data.stages || data.keys]);
    }
  };
  const src = readFileSync(new URL("../ui/account.js", import.meta.url), "utf8");
  const connect = runInNewContext("(" + src.slice(src.indexOf("function connect")) + ")", sdk);
  t.client = connect({}, (keys, settled) => { t.visible = keys; t.settled = settled; }, (stages, status) => { t.stages = stages; t.stageStatus = status; },
    (where, note) => { t.place = where; t.note = note; });
  return t;
}

test("saves are scoped by user and stale callbacks are ignored", async () => {
  const t = setup();
  t.change({uid: "alice"});
  const alice = t.notify;
  t.notify({metadata: {}, data: () => undefined});
  assert.equal(t.writes.length, 0);
  await t.client.toggle("new", false);
  await t.client.toggle("new", true);
  assert.deepEqual(t.writes, [["savedJobs/alice", {add: ["new"]}], ["savedJobs/alice", {remove: "new"}]]);
  t.change({uid: "bob"});
  alice({metadata: {}, data: () => ({keys: ["private"]})});
  assert.equal(t.visible.length, 0);
  t.notify({metadata: {fromCache: true}, data: () => undefined});
  await t.client.toggle("offline", false);
  assert.equal(t.writes.length, 2);
  t.change(null);
  assert.equal(t.visible, null);
});

test("starring while signed out opens Google sign-in, then stars the job once", async () => {
  const t = setup();
  t.change(null);
  assert.equal(await t.client.signInAndStar("job/1"), true);
  assert.equal(t.popups, 1);
  t.change({uid: "carol"});
  t.notify({metadata: {fromCache: true}, data: () => undefined});   // not loaded yet: wait
  assert.equal(t.writes.length, 0);
  t.notify({metadata: {}, data: () => undefined});
  t.notify({metadata: {}, data: () => ({keys: ["job/1"]})});          // only once
  assert.deepEqual(t.writes, [["savedJobs/carol", {add: ["job/1"]}]]);
});

test("a closed sign-in window stars nothing", async () => {
  const t = setup();
  t.popupFails = true;
  t.change(null);
  assert.equal(await t.client.signInAndStar("job/2"), false);
  assert.match(t.ui.syncStatus.textContent, /Sign in to star/);
  t.change({uid: "dave"});                                           // signs in later from Settings
  t.notify({metadata: {}, data: () => undefined});
  assert.equal(t.writes.length, 0);
});

test("the board keeps no stars in the browser", () => {
  const board = readFileSync(new URL("../ui/board.js", import.meta.url), "utf8");
  assert.doesNotMatch(board, /stars: \[\.\.\.guest\]/);
  assert.doesNotMatch(board, /saved\.stars \|\|/);
  assert.match(board, /delete saved\.stars/);
});

test("application stages are kept per user in their own document", async () => {
  const t = setup();
  t.change({uid: "erin"});
  assert.equal(t.stageStatus, "loading");
  assert.equal(await t.client.setStage("job/1", {stage: "applied"}), false);   // not loaded yet: nothing written
  t.notifyStages({metadata: {}, data: () => ({stages: {"job/1": {stage: "applied"}}})});
  assert.deepEqual(JSON.parse(JSON.stringify(t.stages)), {"job/1": {stage: "applied"}});
  assert.equal(t.stageStatus, "ready");
  assert.equal(await t.client.setStage("job/2", {stage: "interview"}), true);
  assert.equal(await t.client.setStage("job/1", null), true);
  assert.deepEqual(JSON.parse(JSON.stringify(t.writes)), [["applications/erin", {"job/2": {stage: "interview"}}], ["applications/erin", {"job/1": "DELETE"}]]);
  const erin = t.notifyStages;
  t.change({uid: "frank"});
  erin({metadata: {}, data: () => ({stages: {"secret": {stage: "applied"}}})});   // another user's late update is ignored
  assert.deepEqual(JSON.parse(JSON.stringify(t.stages)), {});
  t.failStages();
  assert.equal(t.stageStatus, "error");
  t.change(null);
  assert.equal(t.stages, null);
});

test("copies of starred postings are merged beside the stages, once the account has loaded", async () => {
  const t = setup();
  t.change({uid: "gina"});
  t.notify({metadata: {hasPendingWrites: true}, data: () => ({keys: ["job/1"]})});
  assert.equal(t.settled, false);                                              // a star still being saved gets no copy yet
  t.notify({metadata: {}, data: () => ({keys: ["job/1"]})});
  assert.equal(t.settled, true);
  const entries = {"job/1": {title: "Clerk", posting: {text: "Full text"}}};
  assert.equal(await t.client.keepCopies(entries), false);                     // stages not loaded: nothing written
  t.notifyStages({metadata: {}, data: () => undefined});
  assert.equal(await t.client.keepCopies(entries), true);
  assert.deepEqual(JSON.parse(JSON.stringify(t.writes)), [["applications/gina", entries]]);
});

test("a posting's copy is deleted only after its star is really off", () => {
  const board = readFileSync(new URL("../ui/board.js", import.meta.url), "utf8");
  const removals = board.match(/account\.setStage\([^;]*null\)/g);
  assert.equal(removals.length, 2);                                            // the star button and "Remove from Tracker"
  assert.match(board, /ok !== false && on && !stars\.has\(key\)\) \{\s+copied\.delete\(key\);\s+if \(stages\?\.\[key\]\) account\.setStage\(key, null\)/);
  assert.match(board, /account\.toggle\(item\.key, true\) !== false\) && await account\.setStage\(item\.key, null\)/);
});

test("Delete my data removes both documents, then the account, after a fresh sign-in", async () => {
  const t = setup();
  assert.match(await t.client.erase(), /Sign in first/);
  t.auth.currentUser = {uid: "hal", metadata: {lastSignInTime: new Date().toUTCString()}};
  t.batchFails = true;
  assert.match(await t.client.erase(), /Nothing was deleted/);
  assert.equal(t.deleted, undefined);                                          // the account stays while its data does
  t.batchFails = false;
  assert.match(await t.client.erase(), /are deleted\./);
  assert.deepEqual([...t.gone], ["savedJobs/hal", "applications/hal"]);
  assert.equal(t.deleted, "hal");
  assert.equal(t.confirms, undefined);

  const old = setup();
  old.auth.currentUser = {uid: "ida", metadata: {lastSignInTime: "Mon, 01 Dec 2025 10:00:00 GMT"}};
  old.popupFails = true;
  assert.match(await old.client.erase(), /Nothing was deleted/);
  assert.equal(old.gone, undefined);
  old.popupFails = false;
  old.deleteFails = true;
  assert.match(await old.client.erase(), /sign-in record isn’t yet/);
  assert.equal(old.confirms, 2);
});

const plain = v => JSON.parse(JSON.stringify(v));
const settle = async () => { for (let i = 0; i < 40; i++) await Promise.resolve(); await new Promise(r => setImmediate(r)); };
// Signed in, with one starred job and its stage kept by Job Finder. Firestore answers batches as it really would.
function signedIn(uid = "jo") {
  const t = setup();
  t.auth.currentUser = {uid, email: "jo@example.com", metadata: {lastSignInTime: new Date().toUTCString()}};
  t.change(t.auth.currentUser);
  t.db = {keys: ["job/1"], stages: {"job/1": {stage: "applied", posting: {text: "Full text"}}}};
  t.send = () => {
    t.notifyStages({metadata: {}, data: () => t.db.stages && {stages: t.db.stages}});        // the harder order: stages first
    t.notify({metadata: {}, data: () => t.db.keys && {keys: t.db.keys}});
  };
  t.server = batch => {
    for (const [path, data] of Object.entries(batch.put)) t.db[path.startsWith("saved") ? "keys" : "stages"] = Object.values(plain(data))[0];
    for (const path of batch.gone) t.db[path.startsWith("saved") ? "keys" : "stages"] = null;
    t.send();
  };
  t.send();
  return t;
}
const inFile = (t, id = "file1") => JSON.parse(t.google.files[id].body);

test("moving to Google Drive copies everything, then leaves only a mark with Job Finder", async () => {
  const t = signedIn();
  assert.equal(t.place, "ours");
  const {ok, text} = await t.client.useDrive();
  assert.ok(ok, text);
  assert.deepEqual(inFile(t), {version: 1, keys: ["job/1"], stages: {"job/1": {stage: "applied", posting: {text: "Full text"}}}});
  assert.deepEqual(plain(t.db), {keys: ["storage:drive:file1"], stages: null});
  assert.deepEqual([t.place, t.stageStatus, t.settled], ["drive", "ready", true]);
  assert.deepEqual([...t.visible], ["job/1"]);
  assert.ok(!t.later);                                            // nothing left behind to bring over

  // every later change goes to the file, none to Firestore
  assert.equal(await t.client.toggle("job/2", false), true);
  assert.equal(await t.client.keepCopies({"job/2": {title: "Clerk", posting: {text: "Two"}}}), true);
  assert.equal(await t.client.setStage("job/2", {stage: "interview"}), true);
  assert.deepEqual(inFile(t).stages["job/2"], {title: "Clerk", posting: {text: "Two"}, stage: "interview"});
  assert.equal(await t.client.toggle("job/2", true), true);
  assert.equal(await t.client.setStage("job/2", null), true);
  assert.deepEqual([inFile(t).keys, Object.keys(inFile(t).stages)], [["job/1"], ["job/1"]]);
  assert.equal(t.writes.length, 0);
});

test("nothing is moved when Drive refuses, is off, holds a damaged file, or the move can't be finished", async () => {
  for (const spoil of [t => { t.popupFails = true; }, t => { t.google.fail = 403; }, t => { t.google.fail = 500; },
    t => { t.google.files.old = {body: "not json"}; }, t => { t.batchFails = true; }]) {
    const t = signedIn();
    spoil(t);
    const {ok, text} = await t.client.useDrive();
    assert.equal(ok, false);
    assert.match(text, /[Nn]othing was moved|still kept with Job Finder/);
    assert.deepEqual([t.db.keys, Object.keys(t.db.stages), t.place], [["job/1"], ["job/1"], "ours"]);
    if (t.batchFails) assert.deepEqual(t.google.files, {});                    // no stray copy to come back later
    if (t.google.files.old) assert.equal(t.google.files.old.body, "not json");
  }
});

test("moving back saves with Job Finder first, then bins the file, and is not undone by late news", async () => {
  const t = signedIn();
  await t.client.useDrive();
  t.batchFails = true;
  assert.equal((await t.client.useOurs()).ok, false);
  assert.ok(!t.google.files.file1.trashed);
  t.batchFails = false;
  assert.equal((await t.client.useOurs()).ok, true);
  assert.deepEqual([t.db.keys, Object.keys(t.db.stages), t.place], [["job/1"], ["job/1"], "ours"]);
  assert.equal(t.google.files.file1.trashed, true);
  assert.ok(!t.later);
  assert.equal(await t.client.toggle("job/9", false), true);
  assert.deepEqual(plain(t.writes.at(-1)), ["savedJobs/jo", {add: ["job/9"]}]);   // back to Firestore

  // the same move seen from another device, still on Drive when the first half arrives
  const b = signedIn();
  await b.client.useDrive();
  b.db = {keys: ["job/1"], stages: {"job/1": {stage: "applied"}}};
  b.send();
  await b.later?.();
  assert.deepEqual([b.db.keys, Object.keys(b.db.stages), b.place], [["job/1"], ["job/1"], "ours"]);
});

test("another device finds the file by its id, and asks for permission when it has none", async () => {
  const t = signedIn();
  await t.client.useDrive();
  const other = signedIn();
  other.google = t.google;
  other.google.hidden = true;                                                  // Drive's search hasn't caught up yet
  other.db = t.db;
  other.send();
  assert.deepEqual([other.place, other.stageStatus, other.visible.length], ["reconnect", "reconnect", 0]);
  assert.equal(await other.client.toggle("job/3", false), true);               // a tap reconnects and still counts
  assert.deepEqual(inFile(t).keys, ["job/1", "job/3"]);
  assert.equal(other.place, "drive");
});

test("when Google's hour is up the visitor is asked again and the file is untouched", async () => {
  const t = signedIn();
  await t.client.useDrive();
  const before = t.google.files.file1.body;
  t.google.fail = 401;
  assert.equal(await t.client.setStage("job/1", {stage: "interview"}), false);
  assert.equal(t.place, "reconnect");
  assert.equal(t.google.files.file1.body, before);
  t.google.fail = 0;
  assert.equal(await t.client.reconnect(), true);
  assert.equal(t.stages["job/1"].stage, "applied");
});

test("a file its owner deleted is not brought back; the next star starts a new one", async () => {
  const t = signedIn();
  await t.client.useDrive();
  t.google.files.file1.trashed = true;
  assert.equal(await t.client.reconnect(), true);
  assert.equal(t.visible.length, 0);
  assert.equal(await t.client.toggle("job/5", false), true);
  await settle();
  assert.deepEqual(inFile(t, "file2").keys, ["job/5"]);
  assert.deepEqual(plain(t.db.keys), ["storage:drive:file2"]);
});

test("something saved by a page left open from before the move is brought over to Drive", async () => {
  const t = signedIn();
  await t.client.useDrive();
  t.db = {keys: ["storage:drive:file1", "job/7"], stages: {"job/7": {title: "Late"}}};
  t.send();
  await t.later();
  assert.deepEqual([inFile(t).keys, inFile(t).stages["job/7"].title], [["job/1", "job/7"], "Late"]);
  assert.deepEqual(plain(t.db), {keys: ["storage:drive:file1"], stages: null});
});

test("Delete my data also deletes the file in Drive, and stops if it can't", async () => {
  const t = signedIn();
  await t.client.useDrive();
  t.google.fail = 500;
  assert.match(await t.client.erase(), /Nothing was deleted/);
  assert.equal(t.deleted, undefined);
  t.google.fail = 0;
  assert.match(await t.client.erase(), /are deleted\./);
  assert.deepEqual([Object.keys(t.google.files), t.db.keys, t.deleted], [[], null, "jo"]);
});

test("a change in Drive leaves the entry the Tracker is still showing as it was", () => {
  const before = {a: {stage: "applied", posting: {text: "T"}}}, shown = before.a;
  merge(before, {a: {stage: "interview"}});
  assert.equal(shown.stage, "applied");
  assert.deepEqual(before.a, {stage: "interview", posting: {text: "T"}});
});
