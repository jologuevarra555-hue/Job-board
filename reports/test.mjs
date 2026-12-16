// Run with node --test test.mjs from reports/ using Node 24.
import {test} from "node:test";
import assert from "node:assert/strict";
import {DatabaseSync} from "node:sqlite";
import {readFileSync} from "node:fs";
import worker from "./worker.mjs";

const db = new DatabaseSync(":memory:");
db.exec(readFileSync(new URL("schema.sql",import.meta.url),"utf8"));
const origin = "https://inbox.example";
const env = {
  BOARD:"https://board.example",
  LIMIT:{limit:()=>({success:true})},
  DB:{prepare(q) {
    const stmt = db.prepare(q);
    const wrap = (...args) => ({
      first:()=>stmt.get(...args), all:()=>({results:stmt.all(...args)}), run:()=>stmt.run(...args)
    });
    return {...wrap(),bind:wrap};
  }}
};
function post(path, data={}, token="", from=path==="submit" ? env.BOARD : origin) {
  const body = JSON.stringify(data);
  return worker.fetch(new Request(origin+"/"+path, {method:"POST",body,headers:{
    Origin:from, Authorization:"Bearer "+token, "Content-Type":"application/json",
    "Content-Length":String(Buffer.byteLength(body))
  }}),env);
}

test("public intake validates input and never returns reports",async()=>{
  const issue = {kind:"site",reason:"Freezing or lag",details:"On mobile"};
  assert.equal((await post("submit",issue,"","https://elsewhere.example")).status,403);
  for (const change of [{kind:"job"},{reason:"invalid"},{details:"x".repeat(1501)},{job:"fake"}]) {
    assert.equal((await post("submit",{...issue,...change})).status,400);
  }
  const result = await post("submit",issue);
  assert.deepEqual(await result.json(),{received:true});
  assert.equal((await post("submit",{kind:"job",reason:"Closed or expired",title:"Clerk",job:"42",details:""})).status,201);
});

test("no public enrollment, listing or modification",async()=>{
  for (const path of ["begin","finish","list","update"]) assert.equal((await post(path)).status,403);
});
test("sessions expire, edits are versioned and locking revokes access", async()=>{
  const token = "a".repeat(72);
  const insert = db.prepare("INSERT INTO tickets VALUES(?, 'session', ?)");
  insert.run(token,Date.now()+60000);
  const [row] = (await (await post("list",{},token)).json()).results;
  const update = {...row,status:"Resolved",notes:"done"};
  assert.equal((await post("update",update,token)).status,200);
  assert.equal((await post("update",update,token)).status,409);
  assert.equal((await post("lock",{},token)).status,200);
  assert.equal((await post("list",{},token)).status,403);
  insert.run(token,Date.now()-1);
  assert.equal((await post("list",{},token)).status,403);
});
