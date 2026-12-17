import {test} from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import {bundles} from "./build.mjs";

function fixture() {
  const email = "owner@example.org";
  const code = bundles("X".repeat(40),email);
  const rows = [], cache = new Map();
  const sheet = {
    getLastRow:()=>rows.length, getMaxRows:()=>1000,
    appendRow:r=>rows.push(r), setFrozenRows:()=>{},
    getRange(start,col,n,width) {
      return {
        getValues:()=>rows.slice(start-1,start-1+n).map(r=>r.slice(col-1,col-1+width)),
        setValues:([values])=>{
          const row = rows[start-1] ||= [];
          values.forEach((v,i)=>{
            assert.ok(!String(v).startsWith("="));
            row[col-1+i]=typeof v==="string" ? v.replace(/^'/,"") : v;
          });
        }
      };
    }
  };
  const services = {
    SpreadsheetApp:{openById:()=>({getSheetByName:()=>sheet}),flush(){}},
    LockService:{getScriptLock:()=>({waitLock(){},tryLock:()=>true,hasLock:()=>true,releaseLock(){}})},
    CacheService:{getScriptCache:()=>({get:k=>cache.get(k),put:(k,v)=>cache.set(k,v)})},
    ContentService:{MimeType:{JSON:"json"},createTextOutput:value=>({setMimeType:()=>JSON.parse(value)})}
  };
  const intake = vm.createContext({...services});
  vm.runInContext(code.intake,intake);
  const owner = vm.createContext({...services,Session:{
    getActiveUser:()=>({getEmail:()=>owner.user}),getEffectiveUser:()=>({getEmail:()=>email})
  },user:email});
  vm.runInContext(code.owner,owner);
  owner.review("list",{});
  return {owner,intake,rows,post:data=>intake.doPost({postData:{contents:JSON.stringify(data)}})};
}
const example = {kind:"site",reason:"Freezing or lag",details:"=1+2",requestId:"f".repeat(36)};
test("intake cannot read or update, empty and other accounts cannot review",()=>{
  const {owner,intake}=fixture();
  assert.equal(intake.review,undefined);
  assert.equal(intake.doGet,undefined);
  assert.equal(owner.doPost,undefined);
  for (const user of ["","visitor@example.org"]) {
    owner.user=user;
    assert.throws(()=>owner.doGet(),/Owner/);
    for(const op of ["list","update"]) assert.throws(()=>owner.review(op,{}),/Owner/);
  }
});
test("duplicate protection, validation and safe text",()=>{
  const {post,rows,owner}=fixture();
  for(const change of [{kind:"job"},{reason:"Bad"},{requestId:""},{details:"x".repeat(1501)}])
    assert.equal(post({...example,...change}).received,false);
  for(let i=0;i<2;i++) assert.equal(post({...example,status:"Resolved",notes:"oops"}).received,true);
  assert.equal(rows.length,2);
  const [r] = owner.review("list",{}).results;
  assert.equal(r.details,"=1+2");
  assert.equal(r.status,"New");
  assert.equal(r.notes,"");
});
test("owner review, stale writes and pagination",()=>{
  const {post,owner}=fixture();
  for(let i=0;i<4;i++) assert.ok(post({...example,kind:"job",reason:"Closed or expired",
    job:"001",title:"=Test",requestId:String(i).repeat(36)}).received);
  const row = owner.review("list",{before:4}).results[0];
  assert.equal(row.id,3);
  assert.equal(row.job,"001");
  const update = {...row,notes:"=addressed",status:"Resolved"};
  assert.equal(owner.review("update",update).version,1);
  assert.throws(()=>owner.review("update",update),/Changed elsewhere/);
  assert.equal(owner.review("list",{before:4}).results[0].notes,"=addressed");
});
