"use strict";
window.jobSources=(()=>{
  const root=$("sourcesPage"),el=node,fmt=n=>n==null?"—":n.toLocaleString("en-CA");
  const tabs=["Overview","Existing sources","Pending sources","Permissions & outreach","No email"];
  const stages=["Backlog","Pending","Researching","In Progress","Testing","Blocked","Awaiting Permission","Ready to Launch","Rejected","Archived"];
  const permissions=["Not Reviewed","Not Contacted","Ready to Contact","Contacted","Awaiting Response","Follow-Up Required","Permission Granted",
    "Permission Granted with Conditions","Permission Denied","Permission Revoked","Do Not Collect","Requires Legal Review"];
  const priorities=["Critical","High","Medium","Low"];
  const normalize=s=>String(s||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]/g,"");
  const host=url=>{try{return new URL(url).hostname.replace(/^www\./,"")}catch{return ""}};
  const calendar=new Intl.DateTimeFormat("en-CA",{timeZone:"America/Edmonton",year:"numeric",month:"2-digit",day:"2-digit"});
  const date=()=>calendar.format(new Date());
  const collator=new Intl.Collator("en",{numeric:true});
  const email=r=>r.email||r.partner||(!r.noticeOnly&&r.legal);
  const restricted=r=>["Do Not Collect","Permission Denied","Permission Revoked"].includes(r.permission)||r.removal==="Requested";
  // On the board, with no address of any kind to write to: the owner phones these or uses their contact page.
  const noEmail=r=>r.enabled&&!restricted(r)&&!r.email&&!r.partner&&!r.legal;
  const needs=r=>restricted(r)||["Needs Attention","Failed"].includes(r.status)||r.follow&&r.follow<=date()||r.expires&&r.expires<=date()||r.permission==="Follow-Up Required";
  const labels={name:"Employer or job site",status:"Collection",stage:"Development",priority:"Priority",owner:"Assigned to",open:"Open jobs",
    total:"Historical keys",health:"Health",at:"Last save",location:"Location",permission:"Permission",email:"General email",legal:"Copyright or legal",
    partner:"Partnership email",recruit:"Recruiting only",contact:"Contact page",phone:"Phone",address:"Address",website:"Website",url:"Job site",terms:"Terms",provider:"Listing provider",
    providerEmail:"Provider email",providerContact:"Provider page",type:"Source type",sector:"Sector",industry:"Industry",method:"Collector",frequency:"Frequency",
    saved:"Saved jobs",issue:"Health detail",added:"Date added",id:"Source ID",notes:"Notes",target:"Target date",progress:"Progress (%)",blockers:"Blockers",
    estimate:"Estimated jobs",difficulty:"Difficulty",reason:"Reason to add",person:"Contact person",first:"First contacted",last:"Last contacted",
    follow:"Next follow-up",response:"Response",expires:"Expiry",restrictions:"Restrictions",evidence:"Correspondence URL",tags:"Tags",
    removal:"Removal request",mode:"Collection setting",origin:"Inventory record",updated:"Last edited",found:"Contact finder",emailProof:"General source",legalProof:"Legal source",legalScope:"Contact purpose",
    recruitProof:"Recruiting source",partnerProof:"Partner source",next:"Cooldown ends"};
  let finder,seed,live,store,rows=[],view=0,query="",status="",filter="",offset=0,sort="open",direction=-1,boardMode=false,loading=false,notice="";
  const selected=new Set(),savedViews=new Map(),pageSize=50;
  let columns=[];
  function box(cls,...children){const b=el("div",null,cls);b.append(...children);return b}
  function button(text,fn,cls){const b=el("button",text,cls);b.type="button";b.onclick=fn;return b}
  function select(values,val,action,title){
    const s=el("select");s.setAttribute("aria-label",title);
    for(const v of values)s.add(new Option(v||title,v));
    s.value=val;s.onchange=()=>action(s.value);return s;
  }
  function link(url,text){
    if(!/^https?:\/\/[^\s]+$/i.test(url||"")||!host(url))return el("span","—");
    const a=el("a",text);a.href=url;a.target="_blank";a.rel="noopener noreferrer";return a;
  }
  function copy(text){
    const b=button(text,async()=>{try{await navigator.clipboard.writeText(text);b.textContent="Copied";setTimeout(()=>b.textContent=text,1300)}
      catch{prompt("Copy this address",text)}},"js-link");
    b.title="Copy "+text;return b;
  }
  function badge(value){
    const tone=["Active","Healthy","Integrated","Permission Granted","Completed"].includes(value)?"good":
      ["Blocked","Failed","Do Not Collect","Permission Denied","Permission Revoked","Critical"].includes(value)?"bad":
      ["Needs Attention","Partial","Stale","Awaiting Response","High","Follow-Up Required"].includes(value)?"warn":"neutral";
    return el("span",value||"—","js-badge "+tone);
  }
  function merge(){
    const base=new Map((seed.rows||[]).map(r=>[r.id,r])),edits=new Map(store.rows.map(r=>[r.id,r]));
    const feeds=new Map((health?.report?.employers||[]).flatMap(e=>e.feeds).map(f=>[f.id,f]));
    const counts=new Map(live.counts.map(s=>[s.id,s]));
    const names=new Map(),domains=new Map(),result=[],ids=new Set(),looked=new Map(finder.rows.map(x=>[x.id,x]));
    function add(r){
      const patch=edits.get(r.id);
      if(patch?.fields?.legal!=null&&patch.fields.legal!==r.legal){
        delete r.legalProof;delete r.legalScope;delete r.noticeOnly;
      }
      const look=looked.get(r.id);
      if(look){
        r.found=look.result;
        if(look.legalAt&&patch?.fields?.legal)r.legalProof=look.legalAt;
        if(look.emailAt&&patch?.fields?.email)r.emailProof=look.emailAt;
      }
      Object.assign(r,patch?.fields||{},{version:patch?.version||0,updated:patch?.at});
      r.permission||="Not Reviewed";
      if(r.existing)r.stage="Integrated";
      if(restricted(r)||r.mode==="Paused")r.status="Paused";
      else if(["Completed","Discontinued"].includes(r.mode))r.status=r.mode;
      r.search=normalize([r.name,r.id,r.website,r.url,r.tags,r.location,r.provider,r.owner,r.email,r.legal,r.partner,r.phone,r.address,r.method,r.sector,r.industry].join(" "));
      const name=normalize(r.name),same=names.get(name)||domains.get(r.domain);
      if(same)same.duplicate=r.duplicate=true;
      result.push(r);ids.add(r.id);names.set(name,r);if(r.domain)domains.set(r.domain,r);
    }
    for(const s of live.config){
      const f=feeds.get(s.id),b=counts.get(s.id),old=base.get(s.id)||{},open=b?.count??(s.enabled?null:0);
      const existing=!!(old.existing||f?.saved_at&&f.saved>0||open>0);
      add({...old,...s,company:s.name,sector:s.sector||b?.category||old.sector,website:old.website||"https://"+s.domain+"/",
        type:old.type||"Direct employer",notes:old.notes||s.note,existing,open,saved:f?.saved,at:f?.saved_at,health:f?.status||"Unknown",
        next:f?.next,issue:f?.issue||"No matching health record",frequency:s.slow?"3 hours + hourly catch-up":"Every 3 hours",
        status:!s.enabled?"Paused":f?.status==="Healthy"?"Active":f?.status==="Waiting"?"Waiting":f?.status==="Failed"?"Failed":existing?"Needs Attention":"Pending",
        stage:s.enabled?"Pending":"Blocked",domain:s.domain.replace(/^www\./,"")});
    }
    for(const r of base.values())if(!ids.has(r.id))add({...r,status:"Discontinued",open:counts.get(r.id)?.count||0,stage:"Archived",enabled:false});
    const pending=[...(seed.leads||[]),...store.rows.filter(x=>x.id.startsWith("manual-")).map(x=>({id:x.id,...x.fields}))];
    for(const l of pending){
      const patch=edits.get(l.id)?.fields||{};
      const domain=(patch.website&&host(patch.website))||l.domain||host(l.website),match=names.get(normalize(patch.name||l.name))||domains.get(domain);
      if(match){
        const p=edits.get(l.id);
        if(p){
          const configured=edits.get(match.id)?.fields||{};
          for(const [k,v] of Object.entries(p.fields))if(!["name","stage","website","url","mode","method","type"].includes(k)&&!(k in configured)){
            if(k==="legal"&&v!==match.legal){delete match.legalScope;delete match.legalProof;delete match.noticeOnly}
            match[k]=v;
          }
          match.predecessor=l.id;
          match.search+=normalize([match.owner,match.tags,match.email,match.legal].join(" "));
          if(restricted(p.fields)||["Paused","Completed","Discontinued"].includes(p.fields.mode)){
            match.status="Paused";match.inherited=l.id;
          }
        }
        continue;
      }
      add({...l,domain,status:"Pending",stage:"Backlog",existing:false});
    }
    rows=result;
  }
  // Fills rows; false when the portal locked meanwhile. One request at a time, also when two pages ask.
  let fetching;
  function load(){return fetching??=fetchRows().finally(()=>{fetching=null})}
  async function fetchRows(){
    const [encoded,directory,records,h,robot]=await Promise.all([seed?null:api("sourceSeed"),api("sourceLive"),api("sourceList"),readHealth(!!live),
      api("contactFinder").catch(e=>({problem:e.message,rows:[]}))]);
    if(encoded){
      const bytes=Uint8Array.fromBase64?Uint8Array.fromBase64(encoded):Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
      const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
      const decoded=await new Response(stream).json();
      if(hidden||expired())return false;
      seed=decoded;
    }
    if(hidden||expired()){clear();return false}
    live=directory;store=records;finder=robot;
    merge();notice=h.problem||"";return true;
  }
  async function refresh(){
    if(loading)return;
    loading=true;root.replaceChildren(el("p","Loading sources and collection records…"));
    try{if(await load()){selected.clear();render();await takeIn()}}
    catch(e){if(!hidden)root.replaceChildren(el("p",e.message),button("Retry",refresh))}
    finally{loading=false}
  }
  // Emails a chat collected (reports/README.md, "Collected emails"). Only blank fields are filled: never one the owner typed or cleared,
  // and never a paused or blocked employer. Each sheet is taken in once; one that fails is tried again next time.
  const mailRules={email:/^[^\s@]+@[^\s@]+\.[^\s@]+$/,legal:/^[^\s@]+@[^\s@]+\.[^\s@]+$/,contact:/^https?:\/\/[^@\s/]+(?:[/?#][^\s]*)?$/i,
    phone:/^[\d(][\d ().x-]{6,39}$/,address:/^[^]{1,300}$/};
  function blanks(lines){
    const byId=new Map(rows.map(r=>[r.id,r])),edits=new Map(store.rows.map(r=>[r.id,r.fields])),found=new Map();
    for(const line of lines){
      const r=byId.get(line.id),typed=edits.get(line.id)||{};
      if(!r||found.has(r.id)||restricted(r)||["Paused","Completed","Discontinued"].includes(r.mode))continue;
      const fields={};
      for(const [k,rule] of Object.entries(mailRules))if(line[k]&&!r[k]&&!(k in typed)&&rule.test(line[k]))fields[k]=line[k];
      if(!Object.keys(fields).length)continue;
      const item=change(r,fields);
      if(!mailRules.contact.test(item.fields.website))item.fields.website=r.domain?"https://"+r.domain+"/":"";     // one odd address must not stop the others
      found.set(r.id,item);
    }
    return [...found.values()];
  }
  async function takeIn(){
    const skip=[];let added=0,unknown=0,problem="";
    try{
      for(;;){
        const sheet=await api("sourceMail",{skip});
        if(!sheet.id||hidden||expired())break;
        skip.push(sheet.id);
        if(sheet.problem){problem="A sheet of collected emails could not be read: "+sheet.problem;continue}
        const known=new Set(rows.map(r=>r.id)),changes=blanks(sheet.rows);
        unknown+=sheet.rows.filter(line=>!known.has(line.id)).length;
        for(let i=0;i<changes.length;i+=250){
          root.replaceChildren(el("p","Adding collected emails… "+fmt(i)+" of "+fmt(changes.length)+". Keep this page open."));
          const updates=await api("sourceSave",{changes:changes.slice(i,i+250)});
          if(hidden||expired())return;
          const ids=new Set(updates.map(x=>x.id));
          store.rows=[...store.rows.filter(r=>!ids.has(r.id)),...updates];
          for(const item of updates)(store.history[item.id]??=[]).push({at:item.at,keys:"Collected emails"});
          added+=updates.length;
        }
        await api("sourceMail",{done:sheet.id});
      }
    }catch(e){problem="Collected emails were not all added: "+e.message+" Press Refresh to go on."}
    if(hidden||expired()||!added&&!unknown&&!problem)return;
    merge();notice=[added&&"Collected contacts added to "+fmt(added)+" employers.",
      unknown&&fmt(unknown)+" rows were left out: those employers are not in this portal's lists.",problem].filter(Boolean).join(" ");render();
  }
  // For the list of employers on the Show or hide jobs page: those in sources.json (they have a company) and the planned ones.
  async function list(fresh){
    if((fresh||!live)&&!await load())return [];
    return rows.filter(r=>r.company||r.enabled===undefined);
  }
  function clear(){finder=seed=live=store=null;rows=[];selected.clear();savedViews.clear();root.replaceChildren()}
  function go(i,f="",s=""){
    view=i;query="";filter=f;status=s;offset=0;selected.clear();boardMode=false;notice="";
    sort=i===1?"open":i===3?"follow":"name";direction=i===1?-1:1;
    columns=i===1?["status","health","open","at","legal","legalScope","email"]:i===2?["stage","priority","owner","target","email","url"]:
      i===4?["website","found","url","phone","contact","address","notes"]:["permission","legal","legalScope","email","contact","follow"];
    render();
  }
  const filters={"Needs attention":needs,"Missing outreach email":r=>!email(r),"With outreach email":r=>!!email(r),
    "With legal email":r=>!!r.legal,"Missing legal email":r=>!r.legal,"Active without legal email":r=>r.existing&&r.status==="Active"&&!r.legal,
    "Legal email for inquiries":r=>r.legal&&!r.noticeOnly,"Limited purpose only":r=>r.noticeOnly,
    "Open postings":r=>r.open>0,"In history":r=>r.total>0,"Development underway":r=>["In Progress","Testing"].includes(r.stage),
    "Configured":r=>r.enabled!==undefined,"Leads":r=>r.enabled===undefined,"Failed or stale":r=>["Failed","Stale","Rate-limited"].includes(r.health),
    "Follow-up due":r=>r.follow&&r.follow<=date(),"Restricted":restricted,"Recently added":r=>r.added||r.updated,
    "Possible duplicates":r=>r.duplicate};
  function render(){
    if(hidden||expired())return;
    const nav=box("js-nav");
    tabs.forEach((t,i)=>{const b=button(i===4?t+" ("+fmt(rows.filter(noEmail).length)+")":t,()=>go(i));b.setAttribute("aria-pressed",String(view===i));nav.append(b)});
    const actions=box("js-actions",button("Refresh",refresh),button("Add source",()=>profile(),"primary"));
    root.replaceChildren(box("row",el("h1","Job sources"),actions),nav);
    if(notice){const note=el("p",notice,"js-note");note.setAttribute("role","status");root.append(note)}
    if(!view||view===4)root.append(robotCard());
    if(!view)overview();else directory();
  }
  // The robot that looks up contacts every hour (reports/contacts.gs).
  function robotCard(){
    const card=box("js-panel",el("h2","Contact finder")),count=rx=>finder.rows.filter(r=>rx.test(r.result)).length;
    if(finder.problem){card.append(el("p","The contact finder could not be reached: "+finder.problem));return card}
    card.append(el("p",finder.on?"On. Every hour, also while this portal is locked or closed, it looks up new job sites first and possible future employers last: a copyright or legal email, a general one, phone and address."
      :"Off. Turn it on to look up the contacts of new job sites by itself, every hour."));
    if(finder.at)card.append(el("p","Last check "+new Date(finder.at).toLocaleString("en-CA",{dateStyle:"medium",timeStyle:"short"})+": "+
      (finder.left?fmt(finder.left)+" still in line. ":"nobody left in line. ")+"Copyright or legal email: "+fmt(count(/^Copyright/))+". General email only: "+
      fmt(count(/^General/))+". None published: "+fmt(count(/^No address/))+". Could not be read: "+fmt(count(/^Could not/))+". Unsafe, skipped: "+fmt(count(/^Unsafe/))+"."+
      (count(/^Not saved/)?" Not saved, because something in the record is wrong: "+fmt(count(/^Not saved/))+".":"")));
    const b=button(finder.on?"Turn off":"Turn on",async()=>{
      b.disabled=true;
      try{finder=await api("contactFinder",{on:!finder.on});merge();notice=finder.on?"The contact finder is on. The first check starts within an hour.":"The contact finder is off."}
      catch(e){notice="Nothing was changed. "+e.message}
      render();
    });
    const pc=finder.pc,c=pc?.counts||{};
    card.append(b,el("h3","Your computer's job scraper"),el("p",pc?"Last report "+new Date(pc.at).toLocaleString("en-CA",{dateStyle:"medium",timeStyle:"short"})+": "+
      fmt((c.employers||0)-(c["not looked at yet"]||0))+" of "+fmt(c.employers||0)+" employers looked up. With a copyright or legal email: "+fmt(c.legal||0)+
      ". With a general email only: "+fmt(c.general||0)+". Unsafe, skipped: "+fmt(c.unsafe||0)+"."
      :finder.linked?"Connected. Nothing has arrived yet. The first contacts come within about two hours after you start the scraper."
      :"Not connected. It can look up contacts while it collects jobs, and send them here in private."));
    if(finder.waiting)card.append(el("p",fmt(finder.waiting)+(finder.waiting===1?" delivery":" deliveries")+" from your computer, of up to 100 employers each, "+
      (finder.waiting===1?"waits":"wait")+" to be saved here. That happens once an hour."+(finder.stuck?" The last time it did not all work: "+finder.stuck.replace(/[.]?$/,".")+" It is tried again every hour.":"")));
    if(finder.code){
      const line=el("input");line.readOnly=true;line.value="scraper contacts "+finder.code;line.setAttribute("aria-label","Command for your computer");line.onclick=()=>line.select();
      card.append(el("p","Copy this line, paste it in the black window on your computer and press Enter. It is shown only once. Keep it private."),line);
    }
    const connect=button(finder.linked?"Make a new code":"Connect my computer",async()=>{
      if(finder.linked&&!confirm("The code your computer uses now will stop working. Make a new one?"))return;
      connect.disabled=true;
      try{finder=await api("contactFinder",{link:true});merge();notice="The code is ready."}
      catch(e){notice="Nothing was changed. "+e.message}
      render();
    },finder.linked?"":"primary");
    card.append(connect);return card;
  }
  function overview(){
    const existing=rows.filter(r=>r.existing),pending=rows.filter(r=>!r.existing);
    const metrics=box("js-metrics");
    function metric(label,value,fn){
      const b=button("",fn);b.append(el("span",label),el("strong",fmt(value)));metrics.append(b)
    }
    metric("All sources",rows.length,()=>go(3));
    metric("Existing",existing.length,()=>go(1));
    metric("Pending & leads",pending.length,()=>go(2));
    metric("Open jobs",live.open,()=>go(1,"Open postings"));
    if(seed.history)metric("Historical keys",seed.history.unique,()=>go(1,"In history"));
    root.append(el("p","Board updated "+(live.stamp||"time unavailable")+". "+(seed.at?"History through "+seed.at.slice(0,10)+". ":"")+
      (live.controls?"":"Pause controls require GitHub setup.")),metrics);
    const running=health?.runs?.filter(r=>r.result==="running")||[];
    if(running.length)root.append(el("p","Running at last check — "+running.map(r=>r.workflow).join(", ")+". Source counts update after publication."));
    const panels=box("js-panels");
    function panel(title,items){
      const wrap=box("js-panel",el("h2",title)),max=Math.max(1,...items.map(x=>x[1]));
      for(const [label,n,action] of items){
        const b=button("",action,"js-bar"),bar=el("i");
        bar.style.width=100*n/max+"%";b.append(el("span",label),bar,el("strong",fmt(n)));wrap.append(b);
      }
      panels.append(wrap);
    }
    panel("Collection status",["Active","Needs Attention","Waiting","Paused","Failed","Completed","Discontinued"].map(s=>[s,existing.filter(r=>r.status===s).length,()=>go(1,"",s)]));
    panel("Review queue",["Needs attention","Failed or stale","Active without legal email","With legal email","Missing outreach email","Development underway","Follow-up due","Restricted","Possible duplicates"].map(f=>[f,rows.filter(filters[f]).length,()=>go(3,f)]));
    panel("Most open jobs",existing.slice().sort((a,b)=>b.open-a.open).slice(0,7).map(r=>[r.name,r.open,()=>profile(r)]));
    panel("Permissions",["Not Reviewed","Contacted","Awaiting Response","Follow-Up Required","Permission Granted","Permission Granted with Conditions","Do Not Collect"].map(s=>[s,rows.filter(r=>r.permission===s).length,()=>go(3,"",s)]));
    const types=[...new Set(existing.map(r=>r.type))];
    panel("Sources by type",types.map(t=>[t,existing.filter(r=>r.type===t).length,()=>go(1,"",t)]));
    const runs=health?.runs||[],results=[...new Set(runs.map(r=>r.result))];
    panel("Workflow runs in 14 days",results.map(s=>[s,runs.filter(r=>r.result===s).length,()=>page("health")]));
    if(!runs.length)panels.lastChild.append(el("p",health?.runsProblem||"No recent workflow records."));
    root.append(panels);
    const days=Object.entries(seed.history?.days||{}),total=box("js-trend");
    if(days.length){
      let cumulative=0;
      for(const [day,n] of days){
        cumulative+=n;const bar=el("i");bar.style.height=110*cumulative/seed.history.unique+"px";
        const item=box("",el("strong",fmt(cumulative)),bar,el("small",day.slice(5)));item.title=day+" · "+fmt(n)+" new keys";total.append(item);
      }
      root.append(el("h2","Unique job keys over time"),total);
    }
    root.append(el("h2","Recently added"));
    for(const r of rows.filter(r=>r.added||r.updated).sort((a,b)=>(b.added||b.updated).localeCompare(a.added||a.updated)).slice(0,6))
      root.append(box("row",button(r.name,()=>profile(r),"js-link"),el("small",(r.added||r.updated).slice(0,10))));
  }

  function directory(){
    const search=el("input");search.type="search";search.placeholder="Search employers, sites, tags or owners";search.value=query;
    search.setAttribute("aria-label","Search job sources");
    const key=view===1?"status":view===2?"stage":"permission",list=rows.filter(view===4?noEmail:r=>view===3||r.existing===(view===1));
    if(view===4)root.append(el("p","Employers on the board with no email saved. Phone them or use their contact page. Select a name to save an email, and the employer leaves this list."));
    const values=[...new Set(list.flatMap(r=>[r[key],r.type]).filter(Boolean))].sort();
    if(status&&!values.includes(status))values.push(status);
    const tools=box("js-actions"),results=box("js-results");
    function reset(){offset=0;selected.clear();draw()}
    let frame;
    search.oninput=()=>{
      query=search.value;selected.clear();offset=0;
      cancelAnimationFrame(frame);
      frame=requestAnimationFrame(()=>{if(results.isConnected&&!hidden&&!expired())draw()});
    };
    const choices=el("details");choices.append(el("summary","Columns"));
    for(const [k,l] of Object.entries(labels)){
      if(k==="name")continue;
      const input=el("input");input.type="checkbox";input.checked=columns.includes(k);
      input.onchange=()=>{columns=input.checked?[...columns,k]:columns.filter(v=>v!==k);draw()};
      const label=el("label");label.append(input,l);choices.append(label)
    }
    const saved=button("Save view",()=>{
      const name=prompt("Name this view for this session");if(!name?.trim())return;
      savedViews.set(name,{view,query,status,filter,columns:[...columns],sort,direction});render()
    });
    const load=select(["",...savedViews.keys()],"",n=>{
      if(n){({view,query,status,filter,columns,sort,direction}=savedViews.get(n));boardMode=false;selected.clear();offset=0;render()}
    },"Saved views");
    tools.append(search,select(["",...values],status,x=>{status=x;reset()},"All statuses & types"),
      select(["",...Object.keys(filters)],filter,x=>{filter=x;reset()},"All records"),saved);
    if(savedViews.size)tools.append(load);
    if(view===2)tools.append(button(boardMode?"Table":"Kanban",()=>{boardMode=!boardMode;offset=0;selected.clear();render()}));
    root.append(tools,choices,results);
    // Sort once per ordering, then filter in that order. Pagination, column
    // changes and checkbox clicks reuse the last matching list.
    let order,ordered,criteria,matches;
    function draw(){
      const term=normalize(query),nextOrder=sort+":"+direction;
      if(order!==nextOrder){
        order=nextOrder;criteria=null;
        ordered=list.slice().sort((a,b)=>{
          const x=a[sort],y=b[sort];if(x==null||x==="")return y==null||y===""?0:1;if(y==null||y==="")return -1;
          return direction*(typeof x==="number"?x-y:collator.compare(x,y))
        });
      }
      const nextCriteria=JSON.stringify([term,status,filter,date()]);
      if(criteria!==nextCriteria){
        criteria=nextCriteria;
        matches=ordered.filter(r=>(!term||r.search.includes(term))&&(!status||r[key]===status||r.type===status)&&(!filter||filters[filter](r)));
      }
      if(offset>=matches.length)offset=0;
      const subset=matches.slice(offset,offset+pageSize),prev=button("Previous",()=>{offset-=pageSize;draw()}),next=button("Next",()=>{offset+=pageSize;draw()});
      prev.disabled=!offset;next.disabled=offset+pageSize>=matches.length;
      const target=()=>selected.size?matches.filter(r=>selected.has(r.id)):matches;
      const tools=box("js-actions",button("CSV",()=>SourceFiles.download(target(),labels,false)),button("Excel",()=>SourceFiles.download(target(),labels,true)),
        button("Import",()=>importRows()));
      if(selected.size){
        const bulk=select(["",...priorities],"",async p=>{
          if(p&&confirm("Set priority to "+p+" for "+selected.size+" sources?"))await save(target().map(r=>change(r,{priority:p})));
        },"Set priority");
        tools.append(bulk,button("Clear selection",()=>{selected.clear();draw()}))
      }
      results.replaceChildren(box("row",el("strong",fmt(matches.length)+" records"+(selected.size?" · "+selected.size+" selected":"")),tools));
      if(!matches.length){results.append(el("p",view===4&&!list.length?"Every employer on the board has an email.":"No sources match these filters."));return}
      if(boardMode){
        const kanban=box("js-kanban");
        for(const stage of stages){
          const group=matches.filter(r=>r.stage===stage),lane=box("js-lane",el("strong",stage+" ("+fmt(group.length)+")"));
          let pos=0;
          function more(){
            lane.querySelector(".js-more")?.remove();
            for(const r of group.slice(pos,pos+20)){
              const tile=box("js-tile",button(r.name,()=>profile(r),"js-link"),el("small",[r.priority,r.owner,r.target].filter(Boolean).join(" · ")),
                select(stages,stage,v=>save([change(r,{stage:v})]),"Move "+r.name));
              lane.append(tile)
            }
            pos+=20;if(pos<group.length)lane.append(button("Show more",more,"js-more"))
          }
          more();kanban.append(lane);
        }
        results.append(kanban);return
      }
      const table=el("table"),tr=table.createTHead().insertRow(),check=el("input");
      check.type="checkbox";check.setAttribute("aria-label","Select this page");check.checked=subset.every(r=>selected.has(r.id));
      check.onchange=()=>{for(const r of subset)check.checked?selected.add(r.id):selected.delete(r.id);draw()};
      tr.insertCell().append(check);
      for(const k of ["name",...columns]){
        const th=el("th");th.scope="col";
        if(sort===k)th.setAttribute("aria-sort",direction===1?"ascending":"descending");
        th.append(button(labels[k]+(sort===k?(direction===1?" ↑":" ↓"):""),()=>{direction=sort===k?-direction:1;sort=k;offset=0;draw()}));tr.append(th)
      }
      const body=table.createTBody();
      for(const r of subset){
        const line=body.insertRow(),pick=el("input");pick.type="checkbox";pick.checked=selected.has(r.id);pick.setAttribute("aria-label","Select "+r.name);
        pick.onchange=()=>{pick.checked?selected.add(r.id):selected.delete(r.id);draw()};line.insertCell().append(pick);
        const name=line.insertCell();name.append(button(r.name,()=>profile(r),"js-link"),el("small",r.domain||r.location||r.id));
        for(const k of columns){
          const v=r[k],td=line.insertCell();
          if(!v&&v!==0)td.textContent="—";
          else if(["status","stage","permission","priority","health"].includes(k))td.append(badge(v));
          else if(/^https?:\/\//.test(v))td.append(link(v,labels[k]));
          else if(["legal","partner","email","recruit","providerEmail"].includes(k))td.append(copy(v));
          else if(k==="phone"){const a=el("a",v);a.href="tel:"+v.split("x")[0].replace(/\D/g,"");td.append(a)}
          else td.textContent=["at","updated","next"].includes(k)?v.slice(0,16).replace("T"," ")+" UTC":fmt(v);
        }
      }
      results.append(box("js-scroll",table),box("js-actions",prev,el("span",fmt(offset+1)+"–"+fmt(offset+subset.length)+" of "+fmt(matches.length)),next));
    }
    draw()
  }
  const limits={stage:stages,priority:priorities,permission:permissions,difficulty:["Low","Medium","High"],removal:["None","Requested","Resolved"],mode:["Scheduled","Paused","Completed","Discontinued"]};
  const sections=[
    ["Source",["name","type","website","url","location","industry","tags","notes"]],
    ["Permissions & outreach",["permission","legal","email","partner","person","phone","address","contact","terms","first","last","follow","response","restrictions","expires","removal","evidence"]],
    ["Development",["stage","priority","owner","estimate","method","difficulty","target","progress","reason","blockers"]]
  ];
  const editable=new Set(sections.flatMap(x=>x[1]));
  function change(r,fields){
    return {id:r.id,version:r.version||0,fields:{name:r.name,website:r.website||"",...fields}}
  }
  async function save(changes,release=false,dialog){
    try{
      const updates=await api("sourceSave",{changes,release});
      for(const item of updates){
        store.rows=store.rows.filter(r=>r.id!==item.id);store.rows.push(item);
        (store.history[item.id]??=[]).push({at:item.at,keys:"Profile updated"});
      }
      dialog?.close();selected.clear();merge();notice=updates.length===1?"Source saved.":fmt(updates.length)+" source records saved.";render();return true
    }catch(e){if(dialog)dialog.querySelector('[role="alert"]').textContent=e.message;else{notice=e.message;render()}return false}
  }
  function duplicate(r,all){
    return all.find(x=>(!r.id||x.id!==r.id)&&(normalize(x.name)===normalize(r.name)||host(r.website)&&host(r.website)===(x.domain||host(x.website))))
  }
  function profile(record){
    const r=record||{id:"manual-"+crypto.randomUUID(),name:"",permission:"Not Reviewed",stage:"Backlog"};
    const dlg=el("dialog"),form=el("form"),err=el("p"),fields={};
    err.setAttribute("role","alert");
    const close=button("Close",()=>dlg.close());
    dlg.onclose=()=>dlg.remove();root.append(dlg);dlg.append(form);
    form.append(box("row",el("h2",record?r.name:"Add a pending source"),close));
    if(record){
      const info=box("js-actions",badge(r.status),badge(r.stage),badge(r.permission));
      for(const k of ["website","url","terms","contact","evidence"])if(r[k])info.append(link(r[k],labels[k]));
      form.append(info);
      if(r.inherited){
        const original=store.rows.find(x=>x.id===r.inherited);
        form.append(el("p","A hold on the original prospect also applies. Review it before restarting."),
          button("Review original hold",()=>{dlg.close();profile({...original.fields,id:original.id,version:original.version})}));
      }
      if(r.duplicate)form.append(el("p","Another source has this employer name or domain. Check both records before making changes."));
      const facts=el("dl");
      for(const k of ["id","type","sector","method","health","issue","frequency","open","total","saved","at","next","added","updated","origin","provider","providerEmail",
        "providerContact","legal","legalScope","legalProof","email","emailProof","partner","partnerProof","recruit","recruitProof","found"]){
        if(!r[k]&&r[k]!==0)continue;
        const dd=el("dd");dd.append(/^https?:\/\//.test(r[k])?link(r[k],"Open page"):String(r[k]).includes("@")?copy(r[k]):fmt(r[k]));
        facts.append(el("dt",labels[k]),dd)
      }
      form.append(facts);
      if(r.enabled!==undefined){
        const history=box("js-history");
        const load=button("Recent collection snapshots",async()=>{
          load.disabled=true;
          try{
            const log=await api("sourceLog",{id:r.id});
            history.replaceChildren(el("h3","Recent saved collections"));
            for(const v of log)history.append(box("row",link(v.url,v.at),el("span",v.count==null?"Count unavailable":fmt(v.count)+" saved jobs")));
            if(!log.length)history.append(el("p","No saved runs found."));
          }catch(e){history.textContent=e.message}finally{load.disabled=false}
        });
        form.append(load,history);
        if(!r.enabled)form.append(el("p","Disabled in the repository. A portal change cannot enable this collector."));
      }
    }
    function field(k,wrap){
      const label=el("label",labels[k]);
      const input=limits[k]?select(k==="priority"||k==="difficulty"?["",...limits[k]]:limits[k],r[k]||({mode:"Scheduled",removal:"None"})[k]||"",()=>{},labels[k]):
        el(["notes","response","restrictions","reason","blockers"].includes(k)?"textarea":"input");
      if(!limits[k])input.value=r[k]??"";
      if(["first","last","follow","target","expires"].includes(k))input.type="date";
      if(["email","legal","partner"].includes(k))input.type="email";
      if(["website","url","terms","contact","evidence"].includes(k))input.type="url";
      if(k==="phone")input.type="tel";
      if(k==="name")input.required=true;
      if(["estimate","progress"].includes(k)){input.type="number";input.min=0;if(k==="progress")input.max=100}
      input.name=k;label.append(input);wrap.append(label);fields[k]=[input,input.value]
    }
    for(const [title,keys] of sections){
      const section=el("details"),grid=box("js-grid");
      section.open=title===(view>=3?"Permissions & outreach":view===2&&record?"Development":"Source");
      section.append(el("summary",title),grid);
      for(const k of keys){
        if(k==="stage"&&r.existing||k==="method"&&r.enabled!==undefined)continue;
        field(k,grid)
      }
      if(title==="Source"&&record)field("mode",grid);
      form.append(section)
    }
    const draft=el("textarea");draft.rows=7;draft.readOnly=true;draft.hidden=true;draft.setAttribute("aria-label","Email draft");
    const templates={
      "Permission request":"May EasyJobFind.ca periodically collect open roles from your careers page and display titles, locations, closing dates and links to the original postings? Please let us know the permitted fields, frequency, attribution and removal process.",
      "Copyright inquiry":"Who handles permission to reuse job listing content? We would like to confirm which material, if any, we may reproduce and how you would like us to credit it.",
      "Partnership proposal":"Does your team offer an authorized feed or API for job listings? We would like to discuss a partnership and your distribution requirements.",
      "Follow-up":"I’m following up on my earlier message about permission to share your job openings. Could you direct me to the right contact or let me know your decision?"
    };
    form.append(el("h3","Draft an email"),select(["",...Object.keys(templates)],"",k=>{
      draft.hidden=!k;draft.value=k?k+" — EasyJobFind.ca\n\nHello "+(fields.person[0].value||fields.name[0].value+" team")+",\n\n"+templates[k]+"\n\n"+fields.url[0].value+"\n\nThank you,\nEasyJobFind.ca":""
    },"Choose a template"),draft,el("small","Draft only. Nothing is sent."));
    for(const id of [r.id,r.predecessor].filter(Boolean)){
      const log=store.history[id]||[];
      if(log.length){form.append(el("h3","Edit history"));for(const h of [...log].reverse())form.append(el("p",h.at+" · "+h.keys))}
    }
    const submit=button("Save changes",null,"primary");submit.type="submit";
    form.append(err,box("js-footer",submit,button("Cancel",()=>dlg.close())));
    form.onsubmit=async e=>{
      e.preventDefault();
      const values={};
      for(const [k,[input,original]] of Object.entries(fields))if(!record||input.value!==original)values[k]=input.value.trim();
      const next={...r,...values};
      if((!record||values.name||values.website)&&duplicate(next,rows)){err.textContent="That employer or website is already listed. Open the existing profile.";return}
      const release=(restricted(r)||["Paused","Completed","Discontinued"].includes(r.mode))&&!restricted(next)&&(!next.mode||next.mode==="Scheduled");
      if(release&&!confirm("Remove the portal hold for this source? Scheduled collection can resume if enabled."))return;
      submit.disabled=true;await save([change(r,values)],release,dlg);submit.disabled=false;
    };
    dlg.showModal()
  }
  function importRows(){
    const file=el("input");file.type="file";file.accept=".csv,.xlsx";
    file.onchange=async()=>{
      try{
        if(!file.files.length)return;
        const data=await SourceFiles.read(file.files[0],labels);
        const byId=new Map(rows.map(r=>[r.id,r])),changes=[],added=[];
        for(const line of data){
          const r=byId.get(line.id);
          if(line.id&&!r)throw Error("Unknown source ID. Leave the ID blank for a new prospect.");
          if(!r&&(!line.name||duplicate(line,rows)||duplicate(line,added)))throw Error("Missing or duplicate employer name.");
          const values={};
          for(const [k,v] of Object.entries(line)){
            if(!v||!editable.has(k)||v===String(r?.[k]??"")||r?.existing&&k==="stage")continue;
            if(limits[k]&&!limits[k].includes(v))throw Error("Invalid "+labels[k]+": "+v);
            values[k]=v
          }
          if(!r)added.push(line);
          if(Object.keys(values).length)changes.push(change(r||{id:"manual-"+crypto.randomUUID(),name:line.name},values));
        }
        if(!changes.length)throw Error("No new or changed fields.");
        if(changes.length>250)throw Error("Import at most 250 changed rows at once.");
        if(confirm("Save "+changes.length+" changed records, including "+added.length+" new prospects? Blank cells are ignored. Denials and removal requests block collection."))await save(changes)
      }catch(e){notice=e.message;render()}
    };file.click()
  }
  return {open:()=>{if(!live)refresh();else if(!loading)render()},clear,list,normalize};
})();
