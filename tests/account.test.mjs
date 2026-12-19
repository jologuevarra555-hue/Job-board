import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";

function setup() {
  const ui = {login: {}, syncStatus: {}};
  const t = {ui, writes: [], popups: 0, popupFails: false};
  const sdk = {
    document: {getElementById: id => ui[id]},
    initializeApp: () => ({}), initializeAuth: () => ({}), getFirestore: () => ({}),
    browserSessionPersistence: {}, browserPopupRedirectResolver: {},
    GoogleAuthProvider: function () {},
    signInWithPopup: async () => {
      t.popups++;
      if (t.popupFails) throw Object.assign(new Error("closed"), {code: "auth/popup-closed-by-user"});
    },
    signOut: async () => {},
    onAuthStateChanged: (_, fn) => { t.change = fn; },
    doc: (_, ...parts) => parts.join("/"),
    onSnapshot: (_, opts, fn) => { t.notify = fn; return () => {}; },
    arrayUnion: (...add) => ({add}), arrayRemove: remove => ({remove}),
    setDoc: (path, {keys}, options) => {
      assert.equal(options.merge, true);
      t.writes.push([path, keys]);
    }
  };
  const src = readFileSync(new URL("../ui/account.js", import.meta.url), "utf8");
  const connect = runInNewContext("(" + src.slice(src.indexOf("function connect")) + ")", sdk);
  t.client = connect({}, keys => { t.visible = keys; });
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
