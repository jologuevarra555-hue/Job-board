import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";

function setup() {
  const ui = {login: {}, syncStatus: {}};
  const t = {ui, writes: [], popups: 0, popupFails: false};
  const sdk = {
    document: {getElementById: id => ui[id]},
    initializeApp: () => ({}), initializeAuth: () => (t.auth = {}), getFirestore: () => ({}),
    browserSessionPersistence: {}, browserPopupRedirectResolver: {},
    GoogleAuthProvider: function () {},
    signInWithPopup: async () => {
      t.popups++;
      if (t.popupFails) throw Object.assign(new Error("closed"), {code: "auth/popup-closed-by-user"});
    },
    signOut: async () => {},
    reauthenticateWithPopup: async () => { t.confirms = (t.confirms || 0) + 1; if (t.popupFails) throw new Error("closed"); },
    deleteUser: async user => { if (t.deleteFails) throw new Error("no"); t.deleted = user.uid; },
    writeBatch: () => ({gone: [], delete(path) { this.gone.push(path); },
      async commit() { if (t.batchFails) throw new Error("offline"); t.gone = this.gone; }}),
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
  t.client = connect({}, (keys, settled) => { t.visible = keys; t.settled = settled; }, (stages, status) => { t.stages = stages; t.stageStatus = status; });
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
