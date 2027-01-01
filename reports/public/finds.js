// "Ready for review" in Job sources: new employers that wait for the owner (reports/finds.gs). Calm, in very easy words, one thing at a time.
// The owner's choices wait on this page until they are sent together: each message starts a robot that needs some minutes. Names, titles
// and warnings are other people's words, so they are only ever shown as plain text.
window.newEmployers=(()=>{
  const el=node,number=n=>n.toLocaleString("en-CA"),many=n=>number(n)+(n===1?" employer":" employers"),pageSize=25;
  const parts=[["ready","Ready"],["closer","Look closer"],["unsure","Unsure"],["going","How it is going"]];
  let place,data=null,part="ready",query="",offset=0,at=0,asList=false,note="",busy=false,turn=0;
  const picks=new Map();                                   // {key: [choice, print, website, name]}, as they were shown. Not sent yet
  const button=(text,fn,cls)=>{const b=el("button",text,cls);b.type="button";b.onclick=fn;b.disabled=busy;return b};
  const box=(cls,...children)=>{const b=el("div",null,cls);b.append(...children.filter(Boolean));return b};
  const fold=s=>String(s||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
  const when=t=>new Date(t).toLocaleString("en-CA",{dateStyle:"medium",timeStyle:"short"});
  // Only ordinary web addresses. The words of a link are the site it really leads to.
  function link(url,words){
    let to;
    try{to=new URL(url)}catch{return null}
    if(!/^https?:$/.test(to.protocol)||to.username||to.password)return null;
    const a=el("a",(words?words+": ":"")+to.hostname.replace(/^www\./,"")+" ↗");
    a.href=to.href;a.target="_blank";a.rel="noopener noreferrer";return a;
  }
  const lists=()=>({ready:data.rows.filter(r=>r.clean),closer:data.rows.filter(r=>!r.clean),unsure:data.unsure});
  function matching(){
    const words=fold(query).split(/\s+/).filter(Boolean),all=lists()[part]||[];
    return words.length?all.filter(r=>{r.search??=fold(r.name+" "+(r.site||"")+" "+(r.titles||[]).flat().join(" "));return words.every(w=>r.search.includes(w))}):all;
  }

  // ---- words
  function jobs(r){
    const out=[r.jobs?number(r.jobs)+(r.jobs===1?" job":" jobs")+" in Canada.":"No open jobs right now. New ones come on your site by themselves."];
    if(r.away)out.push(number(r.away)+(r.away===1?" job":" jobs")+" outside Canada: these stay off your site.");
    if(r.old)out.push(number(r.old)+" old: these stay off your site.");
    return out.join(" ");
  }
  function warnings(r){
    const out=[],titles=[],people=[];
    for(const f of r.flags||[]){
      if(f.startsWith("title: "))titles.push("“"+f.slice(7)+"”");
      else if(f.startsWith("person: "))people.push("“"+f.slice(8)+"”");
      else if(f.startsWith("address: "))out.push("The web address of its job page does not look like a job page.");
      else if(f.startsWith("places: "))out.push("We do not know most of the places. Are the jobs in Canada?");
      else if(f==="another name on the board")out.push("The job page shows another name. Is it the same employer?");
      else if(!f.startsWith("its website moved"))out.push("The computer wrote down: "+f);
    }
    if(r.moved)out.unshift("Its website moved from "+r.moved.from+" to "+r.moved.to+". Is it the same employer?");
    if(titles.length)out.push((titles.length===1?"This does not look like a job title: ":"These do not look like job titles: ")+titles.join(", ")+".");
    if(people.length)out.push("A job text may be about one private person, because it says "+people.join(", ")+". Is it a normal job posting?");
    if(r.note)out.push("It was switched off before. Our note says: "+r.note);
    if(r.told)out.unshift("You approved it before, but the robot stopped. It says: "+r.told+".");
    out.push(...r.warnings||[]);
    return out.length?out:["The computer was not sure about this one."];
  }
  const sentence=s=>s?s[0].toUpperCase()+s.slice(1)+(/[.!?]$/.test(s)?"":"."):"";

  // ---- choosing
  const print=r=>r.print||"";
  const choice=(r,what)=>what==="reject"?[what,"","",""]:[what,what==="approve"?print(r):"",r.to||"",r.name];
  function pick(r,what){picks.set(r.key,choice(r,what));note=""}
  const said={approve:"Approved",reject:"Rejected",same:"You said yes"};
  const canSay=r=>data.canDecide&&!!print(r);
  function choose(r,then,names){                            // the buttons of one employer, or what was chosen
    const row=box("fr-choose"),chosen=picks.get(r.key);
    if(chosen){
      row.append(el("strong",said[chosen[0]]),button("Change",()=>{picks.delete(r.key);draw()}));
      row.lastChild.setAttribute("aria-label","Change your choice for "+r.name);return row;
    }
    for(const [what,text,cls,can] of names){
      const b=button(text,()=>{pick(r,what);then()},cls);
      b.setAttribute("aria-label",text+": "+r.name);b.disabled=busy||!can;row.append(b);
    }
    return row;
  }
  async function send(choices,question){
    if(busy||!choices.length||question&&!confirm(question))return;
    busy=true;note="Sending…";draw();
    const mine=turn;
    try{
      const got=await api("findsSend",{choices});
      if(mine!==turn)return;
      const gone=new Set(choices.slice(0,got.sent).map(c=>c[0])),tally=what=>choices.slice(0,got.sent).filter(c=>c[1]===what).length;
      for(const key of gone)picks.delete(key);
      data.rows=data.rows.filter(r=>!gone.has(r.key));data.unsure=data.unsure.filter(r=>!gone.has(r.key));
      const go=gone.has("experiments");
      if(go)data.going.asked=true;
      data.sent.push({at:Date.now(),approve:tally("approve"),reject:tally("reject"),same:tally("same"),go});
      note=got.problem?"Only "+number(got.sent)+" of "+number(choices.length)+" were sent. "+got.problem+" Then send the rest.":"Sent. Thank you.";
      return true;
    }catch(e){if(mine===turn)note=e.message}
    finally{if(mine===turn){busy=false;if(!hidden)draw()}}
  }

  // ---- what became of the last choices
  const tally=(yes,no,same,go)=>[yes&&number(yes)+" approved",no&&number(no)+" rejected",
    same&&number(same)+(same===1?" website":" websites")+" confirmed",go&&"the experiments go on"].filter(Boolean).join(", ")||"nothing";
  function news(){
    const out=[];
    // A long list goes to GitHub in parts. The owner pressed once, so what is on its way is told in one line.
    for(const lost of [true,false]){
      const some=data.sent.filter(m=>!!m.lost===lost),sum=what=>some.reduce((n,m)=>n+m[what],0);
      if(!some.length)continue;
      const what=when(some.at(-1).at)+": "+tally(sum("approve"),sum("reject"),sum("same"),some.some(m=>m.go))+". ";
      out.push(el("p",lost?"These choices were not carried out. "+what+"Nothing was changed. The employers are on the list again, so please choose once more. "+
        "If it happens twice, ask a chat to look.":
        "Sent "+what+"The robot checks each one again and saves it. That takes about 5 minutes. Then press Refresh to see what was done.","js-note"));
    }
    if(data.done.length){
      const [last,...older]=data.done;
      const tell=m=>{
        const b=box("",el("p",when(m.at)+": "+tally(m.approved,m.rejected,m.same,m.go)+". "+(m.left.length?"":"All done. ")+
          (m.approved?"Their jobs come on your site within a few hours.":"")));
        if(m.left.length){
          const list=el("ul");
          for(const x of m.left){const li=el("li");li.append(el("strong",x.name+": "),sentence(x.why));list.append(li)}
          const more=el("details");more.append(el("summary",number(m.left.length)+(m.left.length===1?" was":" were")+" not done. See why"),list);b.append(more);
        }
        return b;
      };
      const card=box("fr-news",el("h3","Your last choices"),tell(last));
      if(older.length){const more=el("details");more.append(el("summary","Earlier choices"),...older.map(tell));card.append(more)}
      out.push(card);
    }
    return out;
  }

  // ---- the four parts
  function search(){
    const input=el("input");input.type="search";input.placeholder="Search by name";input.value=query;input.setAttribute("aria-label","Search these employers");
    let frame;
    input.oninput=()=>{query=input.value;offset=at=0;cancelAnimationFrame(frame);frame=requestAnimationFrame(()=>{if(!hidden&&place?.isConnected)drawList()})};
    return box("fr-search",input);
  }
  function titles(r){
    if(!r.titles?.length)return null;
    const list=el("ul",null,"fr-titles");
    for(const [title,town] of r.titles){const li=el("li",title);if(town)li.append(el("small",town));list.append(li)}
    return list;
  }
  const nobody=()=>query.trim()?"Nobody here has that name.":part==="ready"?"Nobody is waiting here. The computer keeps looking.":
    part==="unsure"?"No questions for you right now.":"Nobody is waiting here.";
  function pages(target,found,page,show){                    // 25 employers, each with its own buttons, and Back and Next
    const list=box("fr-list");
    for(const r of page){
      if(show){const parts=show(r,draw).filter(Boolean),buttons=parts.pop();list.append(box("fr-item",box("",el("h3",r.name),...parts),buttons));continue}
      const check=el("ul",null,"fr-check");
      if(!r.clean)for(const w of warnings(r))check.append(el("li",w));
      list.append(box("fr-item",box("",el("h3",r.name),box("fr-links",link("https://"+(r.site||"-")+"/","Website"),link(r.url,"Jobs")),!r.clean&&check,el("p",jobs(r)),titles(r)),
        choose(r,draw,[["approve","Approve","primary",canSay(r)],["reject","Reject","",data.canDecide]])));
    }
    target.append(list);
    if(found.length>pageSize){
      const move=by=>()=>{offset+=by;drawList();place.scrollIntoView()},back=button("Back",move(-pageSize)),next=button("Next",move(pageSize));
      back.disabled=busy||!offset;next.disabled=busy||offset+pageSize>=found.length;
      target.append(box("turn",back,el("span",number(offset+1)+" to "+number(offset+page.length)+" of "+number(found.length)),next));
    }
  }
  function shown(){                                          // those on the page right now
    const found=matching();
    if(offset>=found.length)offset=Math.max(0,Math.ceil(found.length/pageSize)-1)*pageSize;
    return [found,found.slice(offset,offset+pageSize)];
  }
  function ready(target){
    const [found,page]=shown(),open=r=>!picks.has(r.key)&&print(r),free=found.filter(open),here=page.filter(open);
    const group=(rows,text,cls)=>button(text,()=>send(rows.map(r=>[r.key,...choice(r,"approve")]),
      "Approve "+many(rows.length)+"? Their jobs go on your site over the next hours. You can hide an employer again at any time."),cls);
    if(!found.length){target.append(el("p",nobody()));return}
    target.append(el("p",query.trim()?many(found.length)+" found.":
      many(found.length)+" passed every check. Nothing goes on your site before you press Approve. Reject leaves an employer out for good."));
    if(data.canDecide&&free.length)target.append(box("decide",group(free,free.length===1?"Approve this one":"Approve all "+number(free.length),"primary"),
      here.length>0&&here.length<free.length&&group(here,"Approve only the "+number(here.length)+" below")));
    pages(target,found,page);
  }
  // Look closer as a list, for when hundreds wait. Only those on the page can be rejected together. An approval is always for one employer.
  function closerList(target){
    const [found,page]=shown(),here=page.filter(r=>!picks.has(r.key));
    if(!found.length){target.append(el("p",nobody()));return}
    target.append(el("p",many(found.length)+(query.trim()?" found.":" with a warning.")+" Approve the good ones. At the end of the page you can reject the others together."));
    pages(target,found,page);
    if(!data.canDecide||!here.length)return;
    const words=here.length<page.length?"Reject the other "+number(here.length):here.length===1?"Reject this one":"Reject these "+number(here.length);
    target.append(box("decide",button(words,async()=>{       // after the list, so that they were seen
      if(await send(here.map(r=>[r.key,...choice(r,"reject")]),"Reject "+many(here.length)+"? These are the ones on this page that you did not choose yet. They stay out for good."))
        place?.scrollIntoView();
    })));
  }
  // Unsure as a list. Yes may be said together to those on the page whose address only got another ending: nothing goes live by it.
  function unsureList(target){
    const [found,page]=shown(),here=page.filter(r=>r.ending&&!picks.has(r.key));
    if(!found.length){target.append(el("p",nobody()));return}
    target.append(el("p",many(found.length)+(query.trim()?" found.":". Is the new website still theirs?")+" Yes puts nothing on your site: the computer looks for the jobs there, "+
      "and the employer comes back for your Approve. First come those whose address only got another ending, such as .ca for .com."));
    pages(target,found,page,brief);
    if(data.canDecide&&here.length>1)target.append(box("decide",button("Yes to the "+number(here.length)+" here with another ending",async()=>{
      if(await send(here.map(r=>[r.key,...choice(r,"same")]),"Say yes to "+many(here.length)+" on this page whose address only got another ending? Nothing goes on your site by this."))
        place?.scrollIntoView();
    })));
  }
  const brief=(r,then)=>[el("p",r.moved?r.moved.from+" now leads to "+r.moved.to:sentence(r.why)),
    box("fr-links",r.to?link("https://"+r.to+"/",r.moved?"New website":"Website"):r.site&&link("https://"+r.site+"/","Website")),
    choose(r,then,[...r.to?[["same",r.moved?"Yes, same employer":"Yes, try it","primary",data.canDecide]]:[],["reject",r.moved&&r.to?"No":"Leave it out","",data.canDecide]])];
  function one(target,show){                                // one employer at a time, as in Code review
    const found=matching();
    if(!found.length){target.append(el("p",nobody()));return}
    if(at>=found.length)at=0;
    const r=found[at],card=el("article"),step=(text,to)=>{const b=button(text,()=>{at=to;drawList();focus()});b.disabled=!found[to];return b};
    const focus=()=>place.querySelector("article h2")?.focus({preventScroll:true});
    const then=()=>{if(found[at+1])at++;draw();focus()};
    if(found.length>1)card.append(box("turn",step("Back",at-1),el("span",number(at+1)+" of "+number(found.length)),step("Next",at+1)));
    const head=el("h2",r.name);head.tabIndex=-1;card.append(head,...show(r,then).filter(Boolean));
    target.append(card);
  }
  const closer=(r,then)=>{
    const check=el("ul");
    for(const w of warnings(r))check.append(el("li",w));
    return [box("fr-links",link("https://"+(r.site||"-")+"/","Website"),link(r.url,"Jobs")),el("h3","Please check"),check,el("h3","What we found"),el("p",jobs(r)),titles(r),
      el("h3","What to do"),el("p","Open its job page. Real jobs of this employer, in Canada? Press Approve. Something wrong? Press Reject. Not sure? Press Next. It can wait."),
      choose(r,then,[["approve","Approve","primary",canSay(r)],["reject","Reject","",data.canDecide]])];
  };
  const doubt=(r,then)=>{
    if(!r.moved){                                            // Scouting found it on one of the owner's lists, and was not sure
      const other=r.to&&r.to!==r.site;
      return [r.to&&el("p",other?"Its website now leads to "+r.to+". Is that still them?":"Is this the right employer?","fr-question"),
        box("fr-links",...[r.site&&link("https://"+r.site+"/","Website"),other&&link("https://"+r.to+"/","New website")]),el("h3","Why we ask"),el("p",sentence(r.why)),
        el("h3","What to do"),el("p",r.to?"Open the website. The right employer, with real jobs? Press Yes, try it: the computer looks for its jobs. "+
          "Nothing goes on your site. It comes back under Ready or Look closer, and waits for your Approve. Not sure? Press Next. It can wait.":
          "You do not have to do anything. It is not on your site. Do you never want it? Press the button."),
        choose(r,then,[...r.to?[["same","Yes, try it","primary",data.canDecide]]:[],["reject","Leave it out","",data.canDecide]])];
    }
    const shared=!r.to;
    return [el("p","Its website now leads to "+r.moved.to+". Is that still them?","fr-question"),box("fr-links",link("https://"+r.moved.to+"/","New website")),
      el("h3","Why we ask"),el("p",sentence(r.why)+" Its old website was "+r.moved.from+"."),el("h3","What to do"),
      el("p",shared?"Many organizations share that website, so it cannot be its own. You can leave this employer out, or press Next.":
        "Open the new website. The same employer? Press Yes: the computer looks for its jobs there, and then it comes back to Look closer. "+
        "Somebody else? Press No: we leave it out. Not sure? Press Next. It can wait."),
      choose(r,then,[...shared?[]:[["same","Yes, same employer","primary",data.canDecide]],["reject","No","",data.canDecide]])];
  };
  function going(target){
    const g=data.going,card=el("article");
    card.append(el("h2","This week"));
    if(g.text)for(const p of g.text.split(/\n{2,}/))card.append(el("p",p.trim(),"fr-text"));
    else card.append(el("p","The first weekly report is not here yet. It comes by itself."));
    card.append(el("h3","Trying new ways"),
      el("p",g.paused?"Paused. Why: "+sentence(g.paused):g.tries?"On. The computer tries new ways to read job pages and keeps only what works better.":"Not started yet."));
    if(g.paused&&g.asked)card.append(el("p","You said that they may go on. The computer hears it at its next turn."));
    else if(g.paused){
      const b=button("Let the experiments go on",()=>send([["experiments","go on","",""]]),"primary");
      b.disabled=busy||!data.canDecide;
      card.append(el("p","This is only about trying new ways. Your site stays as it is."),box("decide",b));
    }
    card.append(el("h3","Problems that need a programmer"),
      el("p",g.problems?number(g.problems)+(g.problems===1?" problem":" problems")+", for "+many(g.employers)+". You do not have to do anything.":"None."));
    target.append(card);
  }

  // ---- the page
  let body,bar;
  function drawList(){
    body.replaceChildren();
    if(part==="ready")ready(body);else if(part==="going")going(body);else if(part==="closer"&&asList)closerList(body);else if(part==="unsure"&&asList)unsureList(body);else one(body,part==="closer"?closer:doubt);
    const n=picks.size;
    bar.hidden=!n;
    bar.replaceChildren(el("strong",number(n)+(n===1?" choice":" choices")+" not sent yet"),
      button(n===1?"Send it":"Send them",()=>send([...picks].map(([key,c])=>[key,...c])),"primary"),button("Undo",()=>{picks.clear();note="";draw()}));
  }
  function draw(){
    if(!place||hidden||expired())return;
    if(!data){place.replaceChildren(el("p",note||"Loading the new employers…"),...note?[button("Try again",refresh)]:[]);return}
    const nav=el("nav",null,"tabs sub"),all=lists();nav.setAttribute("aria-label","New employers");
    for(const [name,text] of parts){
      const b=button(text,()=>{part=name;query="";offset=at=0;note="";draw()});
      if(all[name])b.append(" ",el("span",number(all[name].length)));
      b.disabled=false;b.setAttribute("aria-pressed",String(part===name));nav.append(b);
    }
    const message=el("p",note,"fr-said");message.setAttribute("role","status");
    body=box("fr-body");bar=box("es-bar");
    place.replaceChildren(message,...news(),nav,
      ...[!data.canDecide&&el("p","The buttons are not set up yet. Ask a chat to help you add REVIEW_KEY and GITHUB_REVIEW_TOKEN.","js-note"),
        data.rows.some(r=>!print(r))&&el("p","The computer has not sent the newer list yet. You can look around and press Reject. Approve works in a few hours.","js-note"),
        part!=="going"&&(all[part].length>1||query)&&search(),
        (part==="closer"||part==="unsure")&&all[part].length>1&&box("fr-how",button(asList?"See one at a time":"See them as a list",()=>{asList=!asList;offset=at=0;draw()}))].filter(Boolean),body,bar);
    drawList();
  }
  async function refresh(){
    if(busy)return;
    const mine=++turn;
    note="";busy=true;
    if(!data)draw();else{note="Looking again…";draw()}
    try{
      const got=await api("finds");
      if(mine!==turn)return;
      data=got;note="";
      const rows=new Map([...data.rows,...data.unsure].map(r=>[r.key,r]));         // a choice counts for what was shown when it was made
      for(const [key,c] of picks){const r=rows.get(key);if(!r||choice(r,c[0]).join("\n")!==c.join("\n"))picks.delete(key)}
    }catch(e){if(mine===turn)note=e.message}
    finally{if(mine===turn){busy=false;draw()}}
  }
  return {show(target){place=target;if(data||busy)draw();else refresh()},refresh,
    clear(){turn++;place=data=null;busy=false;note=query="";part="ready";asList=false;offset=at=0;picks.clear()}};
})();
