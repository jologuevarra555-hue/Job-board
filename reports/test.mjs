import {createHash,createHmac} from "node:crypto";
import {test} from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import {bundles} from "./build.mjs";

function fixture(beforePair) {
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
  let time = 1700000000000;
  const props = new Map();
  const store = {getProperty:k=>props.get(k)??null,setProperty:(k,v)=>props.set(k,v),
    setProperties:obj=>Object.entries(obj).forEach(([k,v])=>props.set(k,v)),deleteProperty:k=>props.delete(k)};
  const services = {
    Date:{now:()=>time},
    PropertiesService:{getScriptProperties:()=>store},
    Utilities:{
      DigestAlgorithm:{SHA_256:"sha256"},MacAlgorithm:{HMAC_SHA_1:"sha1"},
      computeDigest:(alg,s)=>createHash(alg).update(s).digest(),
      base64Encode:b=>b.toString("base64"),base64EncodeWebSafe:b=>b.toString("base64url"),
      computeHmacSignature:(alg,c,k)=>new Int8Array(createHmac(alg,Buffer.from(k)).update(Buffer.from(c)).digest()),
      Charset:{UTF_8:"utf8"},
      computeHmacSha256Signature:(value,key)=>Array.from(new Int8Array(createHmac("sha256",key).update(value).digest()))
    },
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
  const token = "1".repeat(64);
  const secret = Buffer.from("12345678901234567890").toString("hex");
  const call = owner.review;
  owner.review = (op,data)=>call(op,{token,...data});
  assert.ok(owner.review("setup").enroll);
  assert.throws(()=>owner.review("list"),/Locked/);
  time = 59000;
  owner.review("begin",{secret});
  beforePair?.(owner,secret,props);
  owner.review("unlock",{code:"287082"}); // RFC 6238 at 59 seconds
  time = 60000;
  owner.review("list",{});
  return {owner,intake,rows,advance:ms=>time+=ms,post:data=>intake.doPost({postData:{contents:JSON.stringify(data)}})};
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
    details:String(i),job:"001",title:"=Test",requestId:String(i).repeat(36)}).received);
  const row = owner.review("list",{before:4}).results[0];
  assert.equal(row.id,3);
  assert.equal(row.job,"001");
  const update = {...row,notes:"=addressed",status:"Resolved"};
  assert.equal(owner.review("update",update).version,1);
  assert.throws(()=>owner.review("update",update),/Changed elsewhere/);
  assert.equal(owner.review("list",{before:4}).results[0].notes,"=addressed");
});

test("server enforces lock, token, replay protection and expiry",()=>{
  const {owner,advance}=fixture();
  assert.equal(owner.review("setup").enroll,false);
  assert.throws(()=>owner.review("unlock",{code:"287082"}),/fresh/);
  assert.throws(()=>owner.review("list",{token:"a".repeat(64)}),/Locked/);
  advance(900000);
  for (const op of ["list","update"]) assert.throws(()=>owner.review(op),/Locked/);
  const other=fixture().owner;
  other.review("lock");
  assert.throws(()=>other.review("list"),/Locked/);
});
test("failed codes trigger cooldown",()=>{
  const {owner}=fixture();
  for(let i=0;i<4;i++) assert.throws(()=>owner.review("unlock",{}),/fresh/);
  assert.throws(()=>owner.review("unlock",{}),/Too many/);
  assert.throws(()=>owner.review("unlock",{code:"359152"}),/Too many/);
});
test("duplicate content and bursts",()=>{
  const {post,rows,owner}=fixture();
  post(example);
  post({...example,requestId:"1".repeat(36)});
  assert.equal(rows.length,2);
  for(let i=0;i<11;i++) assert.ok(post({...example,details:String(i),requestId:String(i).padStart(36,"0")}).received);
  assert.ok(post({...example,requestId:"b".repeat(36)}).limited);
  assert.ok(owner.review("list").flood);
});
import {readFileSync} from "node:fs";
test("Ctrl+Z opens once outside editors and preserves Undo",()=>{
  const source=readFileSync(new URL("../ui/board.js",import.meta.url),"utf8");
  const at=source.indexOf("if (e.defaultPrevented || e.isComposing");
  assert.ok(at>0);
  const body=source.slice(at,source.indexOf("\n    });",at));
  let opened=0,prevented=0;
  const key=vm.runInNewContext("(e)=>{"+body+"}",{
    document:{documentElement:{dataset:{inbox:"private"}}},
    window:{open:url=>{assert.equal(url,"private");opened++;}}
  });
  const event={key:"z",ctrlKey:true,target:{closest:()=>null},preventDefault:()=>prevented++};
  for(const override of [{key:"d"},{shiftKey:true},{altKey:true},{isComposing:true},
      {target:{isContentEditable:true}},{target:{closest:s=>s.includes("textarea")}}])
    key({...event,...override});
  assert.equal(prevented,0);
  key(event);
  key({...event,repeat:true});
  assert.equal(prevented,2);
  assert.equal(opened,1);
});

test("setup survives reload without disclosing the key and cannot replace a paired key",()=>{
  fixture((owner,secret,props)=>{
    assert.equal(JSON.stringify(owner.review("setup")), '{"enroll":true,"pending":true}');
    assert.throws(()=>owner.review("begin",{secret}),/changed/);
    props.set("pendingUntil","59000");
    assert.throws(()=>owner.review("unlock",{secret,code:"287082"}),/expired/);
    owner.review("begin",{secret:"0".repeat(40)});
    owner.review("begin",{secret,replace:true});
  });
  const {owner}=fixture();
  assert.equal(JSON.stringify(owner.review("setup")), '{"enroll":false,"pending":false}');
  assert.throws(()=>owner.review("begin",{secret:"0".repeat(40),replace:true}),/changed/);
});

// ---- Code review -------------------------------------------------------------------------------------------------
const KEY = "r".repeat(64);
const hmac = message => createHmac("sha256",KEY).update(message).digest("hex");
function codeFixture(items,{signed=true,token="github_pat_x",status=200}={}) {
  const {owner} = fixture();
  const store = owner.PropertiesService.getScriptProperties();
  store.setProperty("REVIEW_KEY",KEY);
  if (token) store.setProperty("GITHUB_REVIEW_TOKEN",token);
  const payload = JSON.stringify({made:"2026-12-19T00:00:00Z",items});
  const file = JSON.stringify({payload,signature:signed ? hmac("queue|" + payload) : "0".repeat(64)});
  const calls = [], mails = [];
  owner.UrlFetchApp = {fetch:(url,options)=>{
    calls.push({url,options});
    if (options.method === "post") return {getResponseCode:()=>204,getContentText:()=>""};
    return {getResponseCode:()=>status,getContentText:()=>file};
  }};
  owner.MailApp = {sendEmail:(to,subject,body)=>mails.push({to,subject,body})};
  owner.ScriptApp = {getService:()=>({getUrl:()=>"https://script.google.com/inbox"})};
  return {owner,calls,mails};
}
const heldItem = {branch:"chat/1219-a",sha:"a".repeat(40),kind:"flagged",title:"Held for your review",
  subject:"New feature",can_accept:true,flags:[{title:"Reaches for passwords or keys"}]};
test("code review shows only a list signed with REVIEW_KEY",()=>{
  const {owner,calls} = codeFixture([heldItem]);
  const queue = owner.review("code",{});
  assert.equal(queue.items[0].branch,"chat/1219-a");
  assert.equal(queue.canDecide,true);
  assert.match(calls[0].url,/\/contents\/queue\.json\?ref=review-queue$/);
  assert.equal(calls[0].options.headers.Authorization,"Bearer github_pat_x");
  assert.throws(()=>codeFixture([heldItem],{signed:false}).owner.review("code",{}),/not signed/);
  assert.equal(codeFixture([],{status:404}).owner.review("code",{}).items.length,0);
  const locked = codeFixture([heldItem]).owner;
  locked.review("lock");
  assert.throws(()=>locked.review("code",{}),/Locked/);
  assert.throws(()=>locked.review("decide",{decision:"reject",branch:heldItem.branch,sha:heldItem.sha}),/Locked/);
});
test("accept and reject are signed for that exact change and only for listed changes",()=>{
  const {owner,calls} = codeFixture([heldItem,{...heldItem,branch:"chat/b",kind:"tests",can_accept:false}]);
  assert.equal(owner.review("decide",{decision:"accept",branch:heldItem.branch,sha:heldItem.sha}).sent,true);
  const post = calls.find(c => c.options.method === "post");
  assert.match(post.url,/\/actions\/workflows\/review-decision\.yml\/dispatches$/);
  const body = JSON.parse(post.options.payload);
  assert.equal(body.ref,"main");
  assert.equal(body.inputs.signature,hmac(`decision|accept|${heldItem.branch}|${heldItem.sha}`));
  for (const bad of [{decision:"merge"},{branch:"main"},{branch:"chat/../x"},{sha:"abc"}])
    assert.throws(()=>owner.review("decide",{decision:"accept",branch:heldItem.branch,sha:heldItem.sha,...bad}),/Invalid/);
  assert.throws(()=>owner.review("decide",{decision:"accept",branch:heldItem.branch,sha:"b".repeat(40)}),/updated or already/);
  assert.throws(()=>owner.review("decide",{decision:"accept",branch:"chat/b",sha:heldItem.sha}),/cannot be accepted/);
  assert.equal(owner.review("decide",{decision:"reject",branch:"chat/b",sha:heldItem.sha}).sent,true);
  const noToken = codeFixture([heldItem],{token:""}).owner;
  assert.equal(noToken.review("code",{}).canDecide,false);
  assert.throws(()=>noToken.review("decide",{decision:"reject",branch:heldItem.branch,sha:heldItem.sha}),/GITHUB_REVIEW_TOKEN/);
});
test("new held changes are emailed once",()=>{
  const {owner,mails} = codeFixture([heldItem]);
  owner.checkCodeReviewAndEmail();
  owner.checkCodeReviewAndEmail();
  assert.equal(mails.length,1);
  assert.equal(mails[0].to,"owner@example.org");
  assert.match(mails[0].subject,/1 change waiting/);
  assert.match(mails[0].body,/Reaches for passwords or keys/);
});
test("makeReviewKey saves a long random key for the owner only",()=>{
  const {owner} = fixture();
  let n = 0;
  owner.Utilities.getUuid = () => (++n).toString(16).padStart(8,"0") + "-1111-4111-8111-111111111111";
  owner.console = {log(){}};
  owner.makeReviewKey();
  const key = owner.PropertiesService.getScriptProperties().getProperty("REVIEW_KEY");
  assert.match(key,/^[0-9a-f]{64}$/);
  owner.user = "visitor@example.org";
  assert.throws(()=>owner.makeReviewKey(),/Owner/);
});
