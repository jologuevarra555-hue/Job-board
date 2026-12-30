"use strict";
// The list of employers on the Show or hide jobs page. Changes wait here until the owner publishes them together: publishing takes
// minutes. What is saved, and how an employer is written there, is explained in pipeline/employer_choices.py.
window.employerSwitches=(()=>{
  const root=$("employerSwitches"),pageSize=50,number=n=>n.toLocaleString("en-CA");
  const many=n=>number(n)+(n===1?" employer":" employers");
  let employers=null,rest,flipped,saved,extra,version,offset=0,timer=0,turn=0,busy=false,parts=null;
  const button=(text,fn,cls)=>{const b=node("button",text,cls);b.type="button";b.onclick=fn;return b};
  const shown=(e,by={rest,flipped})=>(by.rest==="show")!==by.flipped.has(e);
  const changes=()=>employers.filter(e=>shown(e)!==shown(e,saved));
  const dirty=()=>!!saved&&(rest!==saved.rest||changes().length>0);

  // One line per employer, also when it has several job sites.
  function group(rows){
    const {normalize}=window.jobSources,byName=new Map(),out=[];
    for(const r of rows){
      const name=normalize(r.company||r.name),current=!!r.company;
      let e=current&&byName.get(name);
      if(!e){
        e={name:r.name,domain:r.domain||"",current,open:0,saved:0,off:true,search:"",permission:r.permission,keys:[],match:new Set()};
        out.push(e);if(current)byName.set(name,e);
      }
      e.open+=r.open||0;e.saved+=r.saved||0;e.off&&=!r.enabled;e.search+=" "+r.search+normalize(r.company);
      e.keys.push(current?r.id:r.domain?"@"+r.domain:name?"="+name:r.id);
      for(const key of [r.id,"@"+r.domain,"="+name])e.match.add(key);
    }
    return out.sort((a,b)=>b.current-a.current||a.name.localeCompare(b.name,"en",{sensitivity:"base",numeric:true}));
  }
  function take(got){
    const except=new Set(got.except),known=new Set();
    flipped=new Set();
    for(const e of employers)for(const key of e.match)if(except.has(key)){flipped.add(e);known.add(key)}
    extra=got.except.filter(key=>!known.has(key));       // employers no longer on any list: their choice is kept
    rest=got.rest;version=got.version;
    saved={rest,flipped:new Set(flipped)};
  }
  function detail(e){
    const jobs=e.open?number(e.open)+(e.open===1?" open job":" open jobs"):
      !e.current?"Planned, not collected yet":e.saved?number(e.saved)+(e.saved===1?" collected job":" collected jobs"):
      e.off?"Collection is off":"No open jobs now";
    return [e.domain,jobs,e.permission!=="Not Reviewed"&&e.permission].filter(Boolean).join(" · ");
  }
  function build(){
    const search=node("input"),filter=node("select"),status=node("p"),count=node("p"),list=node("div",null,"es-list");
    const said=node("p"),bar=node("div",null,"es-bar"),waiting=node("strong"),pager=node("div",null,"decide");
    search.type="search";search.placeholder="Search employers";search.setAttribute("aria-label","Search employers to show or hide");
    filter.setAttribute("aria-label","Which employers to list");
    for(const [value,text] of [["","All employers"],["current","Current employers"],["future","Future employers"],["shown","Shown or set to show"],["hidden","Hidden or set to hide"]])
      filter.add(new Option(text,value));
    search.oninput=filter.onchange=()=>{offset=0;draw()};
    status.setAttribute("role","status");said.setAttribute("role","status");count.setAttribute("aria-live","polite");
    const all=[button("Hide all employers",()=>everyone("hide"),"reject"),button("Show all employers",()=>everyone("show"))];
    const publish=button("Publish changes",save,"primary"),undo=button("Undo changes",()=>{rest=saved.rest;flipped=new Set(saved.flipped);said.textContent="";draw()});
    const previous=button("Previous employers",()=>{offset-=pageSize;draw()}),next=button("Next employers",()=>{offset+=pageSize;draw()});
    const tools=node("div",null,"row filters"),both=node("div",null,"decide");
    tools.append(search,filter);both.append(...all);bar.append(waiting,publish,undo);pager.append(previous,next);
    parts={search,filter,status,count,list,said,bar,waiting,all,publish,undo,previous,next,pager};
    root.replaceChildren(node("p","Choose who visitors see. Current employers are already collected. Future employers are on your list to add: "+
      "your choice waits until their jobs are collected."),status,both,tools,count,list,pager,bar,said);
  }
  function draw(){
    const p=parts,term=window.jobSources.normalize(p.search.value),pick=p.filter.value;
    const found=employers.filter(e=>(!term||e.search.includes(term))&&
      (!pick||(pick==="current"?e.current:pick==="future"?!e.current:shown(e)===(pick==="shown"))));
    if(offset>=found.length)offset=0;
    const page=found.slice(offset,offset+pageSize),tally=(current,yes)=>number(employers.filter(e=>e.current===current&&shown(e)===yes).length);
    p.count.textContent="Current employers: "+tally(true,true)+" shown, "+tally(true,false)+" hidden. Future employers: "+
      tally(false,true)+" set to show, "+tally(false,false)+" set to hide. "+
      (rest==="show"?"An employer added later is shown.":"An employer added later stays hidden until you show it.")+
      (found.length?" Listing "+number(offset+1)+" to "+number(offset+page.length)+" of "+number(found.length)+".":"");
    p.list.replaceChildren(...page.map(e=>{
      const line=node("div",null,"es-item"),text=node("div"),visible=shown(e),moved=visible!==shown(e,saved);
      text.append(node("strong",e.name),node("small",detail(e)));
      const flip=button(visible?"Hide":"Show",()=>{
        const at=page.indexOf(e);
        flipped.has(e)?flipped.delete(e):flipped.add(e);parts.said.textContent="";draw();
        (p.list.children[at]||p.list.lastElementChild)?.querySelector("button")?.focus();       // the list was drawn anew
      });
      flip.setAttribute("aria-label",(visible?"Hide ":"Show ")+e.name);flip.disabled=busy;
      line.append(text,node("span",moved?(visible?"Will be shown":"Will be hidden"):e.current?(visible?"Shown":"Hidden"):visible?"Set to show":"Set to hide","status "+(moved?"s-Partial":visible?"s-Healthy":"s-Failed")),flip);
      return line;
    }));
    if(!page.length)p.list.append(node("p","No employers match."));
    p.previous.disabled=!offset;p.next.disabled=offset+pageSize>=found.length;p.pager.hidden=found.length<=pageSize;
    const n=changes().length;
    p.bar.hidden=!dirty();
    p.waiting.textContent=n?number(n)+(n===1?" change":" changes")+" not published yet":"Change for employers added later, not published yet";
    for(const b of [...p.all,p.publish,p.undo])b.disabled=busy;
  }
  function everyone(to){rest=to;flipped=new Set();parts.said.textContent="";offset=0;draw()}
  function tell(live){
    parts.status.textContent=live===null?"Your site could not be checked just now, so this shows only what you chose.":
      live?"Your site matches this list.":"Your site is being updated to this list. It usually takes 5 to 10 minutes, and this page checks again by itself.";
    clearTimeout(timer);
    if(live===false)timer=setTimeout(check,30000);
  }
  async function check(){
    if(hidden||$("postingsPage").hidden||!saved||busy)return;
    const mine=++turn;
    try{
      const got=await api("employers");
      if(mine!==turn||!got.ready)return;
      if(got.version!==version&&!dirty()){take(got);draw()}
      tell(got.live);
    }catch(e){if(mine===turn)parts.status.textContent=e.message}
  }
  async function load(fresh){
    const mine=++turn;clearTimeout(timer);
    if(!employers)root.replaceChildren(node("p","Loading your employers…"));
    try{
      const [rows,got]=await Promise.all([window.jobSources.list(fresh),api("employers")]);
      if(mine!==turn||hidden)return;
      if(!got.ready){root.replaceChildren(node("p","To use this list, add SOURCE_VARIABLE_TOKEN in the dashboard's Script properties (see the setup guide)."));return}
      if(!parts)build();
      employers=group(rows);take(got);draw();tell(got.live);
    }catch(e){
      if(mine!==turn||hidden)return;
      employers=saved=parts=null;root.replaceChildren(node("p",e.message),button("Try again",()=>load()));
    }
  }
  async function save(){
    const moved=changes(),show=moved.filter(e=>shown(e)).length,hide=moved.length-show;
    const what=[show&&"Show "+many(show),hide&&"Hide "+many(hide)].filter(Boolean).join(". ")||"Save the change for employers added later";
    if(!confirm(what+". Publish this to your site?"))return;
    busy=true;turn++;clearTimeout(timer);parts.said.textContent="Sending to GitHub…";draw();
    // After Hide all or Show all everybody starts afresh; otherwise the choices for employers on no list stay.
    const kept=rest===saved.rest?extra:[],except=[...new Set([...[...flipped].flatMap(e=>e.keys),...kept])];
    try{
      const got=await api("employersSet",{rest,except,version});
      version=got.version;saved={rest,flipped:new Set(flipped)};extra=kept;
      parts.said.textContent=got.started?"Saved. Your site is being published again now.":
        "Saved, but GitHub did not start publishing (error "+got.code+"). It happens at the next collection. To do it now, "+
        "press Run workflow on Publish site in GitHub's Actions tab.";
      tell(false);
    }catch(e){parts.said.textContent=e.message}
    finally{busy=false;if(!hidden)draw()}
  }
  $("postingsRefresh").addEventListener("click",()=>{
    if(saved&&dirty())parts.said.textContent="Publish or undo your changes first, then refresh the list of employers.";
    else if(!busy)load(true);
  });
  return {open(){if(busy)return;if(saved&&dirty())check();else load()},
    clear(){turn++;clearTimeout(timer);employers=saved=parts=null;root.replaceChildren()}};
})();
