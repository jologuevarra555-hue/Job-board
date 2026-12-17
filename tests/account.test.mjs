import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";

test("guest import is optional, saves are scoped by user and stale callbacks are ignored", async () => {
  const ui = {login: {}, importStars: {}, syncStatus: {}};
  let change, notify, visible;
  const writes = [];
  const sdk = {
    document: {getElementById: id => ui[id]},
    initializeApp: () => ({}), initializeAuth: () => ({}), getFirestore: () => ({}),
    browserSessionPersistence: {}, browserPopupRedirectResolver: {},
    onAuthStateChanged: (_, fn) => { change = fn; },
    doc: (_, ...parts) => parts.join("/"),
    onSnapshot: (_, opts, fn) => { notify = fn; return () => {}; },
    arrayUnion: (...add) => ({add}), arrayRemove: remove => ({remove}),
    setDoc: (path, {keys}, options) => {
      assert.equal(options.merge, true);
      writes.push([path, keys]);
    }
  };
  const src = readFileSync(new URL("../ui/account.js", import.meta.url), "utf8");
  const connect = runInNewContext("(" + src.slice(src.indexOf("function connect")) + ")", sdk);
  const client = connect({}, new Set(["a/b"]), keys => { visible = keys; });
  change({uid: "alice"});
  const alice = notify;
  notify({metadata: {}, data: () => undefined});
  assert.equal(writes.length, 0);
  await ui.importStars.onclick();
  await client.toggle("new", false);
  await client.toggle("new", true);
  assert.deepEqual(writes, [
    ["savedJobs/alice", {add: ["a/b"]}],
    ["savedJobs/alice", {add: ["new"]}],
    ["savedJobs/alice", {remove: "new"}]
  ]);
  change({uid: "bob"});
  alice({metadata: {}, data: () => ({keys: ["private"]})});
  assert.equal(visible.length, 0);
  notify({metadata: {fromCache: true}, data: () => undefined});
  await client.toggle("offline", false);
  assert.equal(writes.length, 3);
  change(null);
  assert.equal(visible, null);
  assert.equal(ui.importStars.hidden, true);
});
