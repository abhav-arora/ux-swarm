"use strict";
const $=id=>document.getElementById(id);
const esc=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const shapes={
 layers:"M12 3 2 8l10 5 10-5z M2 12l10 5 10-5 M2 16l10 5 10-5",
 home:"M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
 cases:"M8 5H5a1 1 0 0 0-1 1v15h16V5h-4 M8 3h8v4H8z M8 14l3 3 5-6",
 people:"M15 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2 M12.5 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M16 3a4 4 0 0 1 0 8 M18 14q4 1 4 6",
 images:"M3 3h18v18H3z M3 17l5-5 3 3 5-5 5 5 M10 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0",
 clock:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 7v5l3.5 2",
 info:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 11v5 M12 7.5v.3",
 check:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M8 12l3 3 5-6",
 globe:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M3 12h18 M12 3C6 8 6 16 12 21 18 16 18 8 12 3Z",
 plus:"M12 5v14M5 12h14",next:"M9 5l7 7-7 7",close:"M6 6l12 12M18 6 6 18",
 menu:"M3 5h18M3 12h18M3 19h18",download:"M12 3v12M7 10l5 5 5-5M4 15v5h16v-5",
 monitor:"M2 4h20v13H2z M8 21h8M12 17v4",
 keyboard:"M2 5h20v14H2z M5 9h.1M9 9h.1M13 9h.1M17 9h.1M5 12h.1M9 12h.1M13 12h.1M17 12h.1M8 15h8",
 cursor:"M4 3l6 18 3-8 8-3z", chip:"M5 5h14v14H5z M9 9h6v6H9z M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3",
 bug:"M7 8h10v8a5 5 0 0 1-10 0z M9 8V6a3 3 0 0 1 6 0v2 M7 12H3l-1-2M17 12h4l1-2M7 16H3l-1 3M17 16h4l1 3M12 13v8",
 pulse:"M2 12h5l3-8 4 16 3-8h5", calendar:"M3 5h18v16H3zM3 10h18M8 3v4M16 3v4",
 lock:"M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3",
 history:"M3 12a9 9 0 1 1 2 6 M3 5v7h6 M12 7v5l4 2"
};
const icon=(name,cls="")=>`<svg aria-hidden="true" class="ico ${cls}" viewBox="0 0 24 24"><path d="${shapes[name]}"/></svg>`;
document.querySelectorAll("[data-i]").forEach(e=>e.outerHTML=icon(e.dataset.i));
const nav={home:"Run overview",cases:"Test cases",people:"Personas",images:"Evidence",history:"Run history"};
const verdicts={PASSED:["Passed","good"],FUNCTIONAL_FAILURE:["Failed","bad"],BLOCKED:["Blocked","warn"],INCONCLUSIVE:["Inconclusive","violet"],USER_ABANDONED:["Abandoned","warn"],INFRASTRUCTURE_ERROR:["Infra error","warn"]};
const badge=(name,cls)=>`<span class="badge ${cls}"><i class="dot"></i>${esc(name)}</span>`;
const verdict=v=>badge(...(verdicts[v]||["Unassigned","violet"]));
const date=s=>new Date(s).toLocaleString("en-GB",{day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit"});
const pct=(a,b)=>b?Math.round(100*a/b)+"%":"—";
const displayName=s=>s.target==="fixture"?"Campus events":s.target==="broken"?"Campus events":new URL(s.target).hostname;
const variant=s=>s.target==="fixture"?"Local fixture":s.target==="broken"?"Broken filter":"Read-only website";
const provider=s=>({deterministic:"Scripted",ollama:"Ollama",openai:"OpenAI",anthropic:"Claude"})[s.provider]||s.provider;
const duration=n=>n>=60?Math.floor(n/60)+"m "+Math.round(n%60)+"s":n.toFixed(1)+"s";
const archive=Array.isArray(embedded)?embedded:null;
let data=archive?archive[0]:embedded,items=archive?archive.map(d=>({...d.manifest,metrics:d.metrics})):[],screen="home",filter="All",job={},busy=false,timer;
const people=()=>data.personas.personas,cases=()=>data.cases.cases,results=()=>data.results;
const by=(list,id)=>list.find(x=>x.id===id);
const assignment=r=>by(data.plan.assignments,r.assignment_id);
const person=r=>by(people(),assignment(r).persona_id);
const task=r=>by(cases(),assignment(r).case_id);
const feature=c=>by(data.capabilities.features,c.feature_ids[0]);
const title=c=>({upcoming:"Filter upcoming events",read:"Identify the main heading",restricted:"Access "+feature(c).name,detail:feature(c).name,navigation:"Open "+feature(c).name})[feature(c).kind];
const imagePath=path=>embedded?data.images[path]:"/run/"+data.manifest.run_id+"/"+path;
const colors=[["#61304f","#ffadcd"],["#493279","#d5baff"],["#234957","#8ce1df"],["#64352e","#ffbf9f"],["#333960","#b6c0ff"]];
function avatar(p){
 const [b,fg]=colors[(parseInt(p.id.slice(1))||0)%colors.length];
 const letters=p.label.split(/[\s-]+/).slice(0,2).map(s=>s[0]).join("").toUpperCase();
 return `<span class="avatar" style="--b:${b};--fg:${fg}" title="${esc(p.label)}">${esc(letters)}</span>`;
}
function wave(){
 let lines="",dots="",seed=5;
 const rnd=()=>((seed=seed*16807%2147483647)/2147483647);
 const point=(u,t)=>[u*660,111+59*Math.sin(u*7.3+t*2.22+1.32)+31*Math.cos(u*11.8-t*1.5)+t*36-30*u];
 for(let i=0;i<52;i++){
   let path="";
   for(let j=0;j<=110;j++){
     let [x,y]=point(j/110,i/51);
     path+=(j?"L":"M")+x.toFixed(1)+" "+y.toFixed(1);
   }
   lines+=`<path d="${path}" opacity="${.22+.4*Math.pow(Math.cos(i/10),2)}"/>`;
 }
 for(let i=0;i<1200;i++){
   let t=rnd(),u=rnd(),[x,y]=point(u,t);
   y+=(rnd()-.5)*(i<300?200:45);
   dots+=`<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${(rnd()**4*1.35+.28).toFixed(2)}" opacity="${(.2+.8*rnd()).toFixed(2)}" fill="${u<.6?"#ff598b":"#d59bff"}"/>`;
 }
 return `<svg class="art" viewBox="0 0 660 204" preserveAspectRatio="none" aria-hidden="true"><defs>
 <linearGradient id="threads"><stop stop-color="#ff0f37"/><stop offset=".36" stop-color="#ff1b44"/><stop offset=".56" stop-color="#ff197e"/><stop offset=".82" stop-color="#b64eff"/><stop offset="1" stop-color="#8140fd"/></linearGradient>
 <linearGradient id="fade"><stop stop-color="black"/><stop offset=".41" stop-color="white"/></linearGradient>
 <mask id="mask"><rect width="660" height="204" fill="url(#fade)"/></mask>
 <filter id="glow" x="-40%" width="190%" y="-70%" height="250%"><feGaussianBlur stdDeviation="14"/></filter>
 <g id="lines" fill="none" stroke="url(#threads)" stroke-width=".85">${lines}</g></defs>
 <g mask="url(#mask)"><use href="#lines" filter="url(#glow)" opacity=".85"/><use href="#lines"/>${dots}</g></svg>`;
}
const art=wave();
function sidebar(){
 const counts=data?{cases:cases().length,people:people().length,images:data.capabilities.evidence.length}:{};
 $("nav").innerHTML=Object.entries(nav).filter(([key])=>!embedded||archive||key!=="history").map(([key,name])=>
 `<button data-do="nav" data-id="${key}" class="sidebtn ${screen===key?"active":""}" ${!data&&key!=="history"?"disabled":""}>${icon(key)}${name}${counts[key]!=null?`<span class="count">${counts[key]}</span>`:""}</button>`).join("");
 $("crumb").textContent=screen==="launch"?"Test a website":nav[screen];
 if(!embedded) decorateNavigation();
 $("export").disabled=!data;
 $("local").innerHTML=icon(embedded?"layers":"monitor")+`<div>${embedded?"Saved report":"Local workspace"}<small>${embedded?"Offline review":"Chrome · Playwright"}</small></div>`;
 $("history").innerHTML=archive?'<label class="eyebrow">Compare runs</label>'+items.map(i=>`<button class="recent ${data.manifest.run_id===i.run_id?"active":""}" data-do="load" data-id="${i.run_id}"><i class="dot ${i.metrics.passes===i.metrics.planned?"good":i.metrics.failures?"bad":"warn"}"></i><span>${i.settings.target==="broken"?"Broken filter":i.settings.target==="fixture"?"Working filter":esc(displayName(i.settings))}<small>${esc(provider(i.settings))} · ${i.metrics.passes}/${i.metrics.planned} passed</small></span></button>`).join(""):embedded?`<label class="eyebrow">Run details</label><div style="padding:0 13px"><p>${esc(variant(data.manifest.settings))}</p><small>${esc(date(data.manifest.started))}</small></div>`:
   `<label class="eyebrow">Recent runs</label>`+items.filter(i=>i.phase==="Complete").slice(0,4).map(i=>`<button class="recent ${data?.manifest.run_id===i.run_id?"active":""}" data-do="load" data-id="${i.run_id}"><i class="dot ${i.metrics.passes===i.metrics.planned?"good":i.metrics.failures?"bad":"warn"}"></i><span>${esc(displayName(i.settings))}<small>${esc(provider(i.settings))} · ${esc(date(i.started))}</small></span></button>`).join("");
}
function hero(){
 const m=data.manifest, s=m.settings;
 const url=["fixture","broken"].includes(s.target)?"events.test":s.target;
 return `<div class="hero">${art}<div class="content">
 <div class="row"><span class="eyebrow">${esc(variant(s))}</span>${badge("Completed","good")}</div>
 <h1>${esc(displayName(s))}</h1><div class="url">${icon("globe")}${esc(url)}</div>
 <div class="meta"><span>${icon("chip")}${esc(provider(s))}${s.provider==="deterministic"?" run":" · "+esc(s.model)}</span>
 <span>${icon("monitor")}${s.channel==="chrome"?"Chrome":"Chromium"}</span><span>${icon("clock")}${duration((Date.parse(m.finished)-Date.parse(m.started))/1000)}</span>
 <span>${icon("calendar")}${esc(date(m.started))}</span></div></div></div>`;
}
function metrics(){
 const m=data.metrics, p=data.plan, count=people().length;
 const rate=m.passes/(m.planned||1);
 const ring=`<svg viewBox="0 0 42 42" class="ring" aria-hidden="true"><circle cx="21" cy="21" r="17" fill="none" stroke="#302b3e" stroke-width="4"/><circle cx="21" cy="21" r="17" fill="none" stroke="#f53377" stroke-width="4" pathLength="100" stroke-dasharray="${rate*100} 100" stroke-linecap="round" transform="rotate(-90 21 21)"/></svg>`;
 const [covered,total]=p.overall.split("/").map(Number);
 const segments=`<div class="segments">${Array.from({length:Math.min(total,9)},(_,i)=>`<b class="${i<covered/total*Math.min(total,9)?"on":""}"></b>`).join("")}</div>`;
 const tile=(i,color,label,n,extra,sub)=>`<div class="tile"><div class="tile-top">${icon(i,color)}${label}</div><div class="row"><div class="big">${n}</div>${extra}</div><small>${sub}</small></div>`;
 return `<div class="tiles">${tile("check","pink","Verified pass rate",pct(m.passes,m.planned),ring,m.passes+" of "+m.planned+" sessions passed")}
 ${tile("cases","violet","Case coverage",covered+'<span class="subnum">/ '+total+'</span>',segments,m.blocked+" blocked · "+pct(covered,total)+" planned")}
 ${tile("people","pink","Personas",count,`<div class="avatars">${people().slice(0,4).map(avatar).join("")}</div>`,m.planned+" isolated sessions")}
 ${tile("bug","bad","Functional failures",m.failures,"",m.false_done+" unverified completion"+(m.false_done===1?"":"s"))}</div>`;
}
function sessions(){
 const rows=results().filter(r=>filter==="All"||(filter==="Passed"?r.verdict==="PASSED":r.verdict!=="PASSED"));
 return `<div class="panel"><div class="head"><h2>Test sessions <span class="count">${results().length}</span></h2>
 <div class="switch">${["All","Passed","Needs review"].map(f=>`<button data-do="filter" data-id="${f}" class="${filter===f?"chosen":""}">${f}</button>`).join("")}</div></div>
 <div class="scroller"><table><thead><tr><th>Test case</th><th>Persona</th><th class="optional">Input</th><th class="num optional">Steps</th><th class="hide">Duration</th><th>Outcome</th><th></th></tr></thead><tbody>
 ${rows.map(r=>{const c=task(r),p=person(r),kb=p.behavior==="keyboard";return `<tr data-do="session" data-id="${r.assignment_id}" tabindex="0">
 <td><strong>${esc(title(c))}</strong><small>${c.id} · ${r.assignment_id}</small></td>
 <td><div class="identity">${avatar(p)}<b>${esc(p.label)}</b></div></td>
 <td class="optional">${icon(kb?"keyboard":"cursor")} &nbsp;${kb?"Keyboard":"Pointer"}</td><td class="num optional">${r.actions.length}</td>
 <td class="hide">${duration(r.seconds)}</td><td>${verdict(r.verdict)}</td><td>${icon("next")}</td></tr>`}).join("")}
 </tbody></table></div>${rows.length?"":'<p class="empty">No sessions match this filter.</p>'}
 <div class="foot detailbar"><span>${mRatio()} evaluable attempts passed</span><button class="link" data-do="nav" data-id="cases">View test cases ${icon("next")}</button></div></div>`;
}
function mRatio(){return data.metrics.passes+" / "+data.metrics.evaluable}
function notes(){
 const failures=results().filter(r=>r.verdict==="FUNCTIONAL_FAILURE");
 const observations=[...data.plan.gaps,...data.metrics.notes];
 if(data.manifest.settings.provider==="deterministic") observations.push("Scripted actions validate orchestration and independent checks. They do not measure human usability.");
 return (failures.length?`<div class="box alert"><div class="row">${icon("bug","bad")}<h3>Reproduced filter defect</h3></div><p>${esc(failures[0].reason)} Reproduced in ${failures.length} sessions.</p><button class="link" data-do="session" data-id="${failures[0].assignment_id}">Review replay ${icon("next")}</button></div>`:"")+
 (observations.length?`<div class="box"><h3>Coverage notes</h3>${observations.map(x=>`<p>${esc(x)}</p>`).join("")}</div>`:"");
}

function heading(title,sub){return `<div class="heading"><h1>${title}</h1><p>${sub}</p></div>`}
function caseList(){
 return heading("Test cases","Case coverage includes restricted workflows. Select a case to inspect its source and checks.")+
 `<div class="panel scroller"><table><thead><tr><th>Case</th><th class="hide">Basis</th><th class="optional">Priority</th><th>Sessions</th><th>Coverage</th><th></th></tr></thead>
 <tbody>${cases().map(c=>{
  const n=results().filter(r=>task(r).id===c.id).length;
  return `<tr data-do="case" data-id="${c.id}" tabindex="0"><td><strong>${esc(title(c))}</strong><small>${c.id} · ${c.feature_ids[0]}</small></td><td class="hide">${esc(c.basis)}</td><td class="optional">${["","Low","Normal","Critical"][c.priority]}</td><td>${n}</td><td>${c.blocked?verdict("BLOCKED"):n===c.behaviors.length?badge("Planned","good"):badge("Gap","warn")}</td><td>${icon("next")}</td></tr>`;
 }).join("")}</tbody></table></div>`+notes();
}
function peopleView(){
 return heading("Personas","Selected for the observed tasks and required navigation methods.")+
 `<div class="cards">${people().map(p=>`<section class="person">
 <div class="identity">${avatar(p)}<div><h3>${esc(p.label)}</h3><small>${p.id} · ${p.expertise} · ${p.behavior}</small></div></div>
 <h3>Objective</h3><p>${esc(p.objective)}</p><br>
 <h3>Strategy</h3><p>${esc(p.strategy)} · ${esc(p.constraints.join(". "))}</p><br>
 <h3>May leave when</h3><p>${esc(p.abandon)}</p>
 <div class="chips">${p.eligible.map(k=>`<button class="link" data-do="case" data-id="${k}">${k} ${icon("next")}</button>`).join("")}</div></section>`).join("")}</div>`;
}
function gallery(){
 return heading("Evidence","Captured states from discovery. Open a screenshot for controls, network responses and console errors.")+
 `<div class="cards">${data.capabilities.evidence.map(e=>`<button class="shot" data-do="shot" data-id="${e.id}"><img loading="lazy" src="${esc(imagePath(e.screenshot))}" alt="${esc(e.heading)}"><div>${e.id} · ${esc(e.heading||e.url)}<small>${esc(e.state)} · HTTP ${e.status}</small></div></button>`).join("")}</div>`;
}
function historyView(){
 return heading("Run history","Local results are stored in the artifacts folder for each run.")+
 `<div class="panel scroller"><table><thead><tr><th>Website</th><th>Provider</th><th class="optional">Run ID</th><th>Passed</th><th>Status</th></tr></thead><tbody>${items.map(i=>`<tr ${i.phase==="Complete"?`data-do="load" data-id="${i.run_id}" tabindex="0"`:""}><td><strong>${esc(displayName(i.settings))}</strong><small>${esc(variant(i.settings))}</small></td><td>${esc(provider(i.settings))}<small>${esc(i.settings.model)}</small></td><td class="mono optional">${i.run_id}</td><td>${i.metrics?i.metrics.passes+"/"+i.metrics.planned:"—"}</td><td>${badge(i.phase,i.phase==="Complete"?"good":"warn")}</td></tr>`).join("")}</tbody></table></div>`;
}
function render(){
 sidebar();
 if(!embedded && screen==="launch"){launchWebsite();return;}
 $("view").innerHTML=screen==="history"?historyView():!data?
 `<div class="hero">${art}<div class="content"><div class="eyebrow">UX Swarm</div><h1>Start your first run</h1><p>Explore a website with independent browser sessions.</p><br><button class="primary" data-do="new">${icon("plus")}New run</button></div></div>`:
 screen==="cases"?caseList():screen==="people"?peopleView():screen==="images"?gallery():
 hero()+metrics()+sessions()+notes();
}
function dialog(name,content,wide=false){
 $("modal").classList.toggle("wide",wide);
 $("dialogBody").innerHTML=`<div class="head"><h2>${esc(name)}</h2><button class="icon" data-do="close" aria-label="Close">${icon("close")}</button></div><div class="dialog">${content}</div>`;
 if(!$("modal").open)$("modal").showModal();
 $("modal").scrollTop=0;
}
const details=rows=>`<dl>${rows.map(([k,v])=>`<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>`;
const checks=values=>Object.entries(values).map(([k,v])=>`<div class="detailbar"><span>${esc(k.replaceAll("_"," "))}</span>${badge(v?"Passed":"Failed",v?"good":"bad")}</div>`).join("");
function sessionView(id){
 const r=results().find(r=>r.assignment_id===id), c=task(r), p=person(r);
 dialog(id+" · "+title(c),`<div class="detailbar"><div class="identity">${avatar(p)}${esc(p.label)} · ${p.behavior}</div>${verdict(r.verdict)}</div>
 <div><h3>${esc(c.goal)}</h3><p>${esc(r.reason||"Completion independently verified.")}</p></div>
 ${r.answer?details([["Tester answer",r.answer]]):""}
 <div class="box stack">${checks(r.checks)||"No final checks recorded."}</div>
 ${r.replay.steps?`<div class="box"><h3>Independent replay</h3><p>${esc(r.replay.steps.join(" → "))}</p>${checks(r.replay.checks)}</div>`:""}
 <section><h3>Session evidence</h3>
 ${r.actions.map((a,i)=>`<p>${i+1}. ${esc(a.description)} · Focus on ${esc(a.focus)} ${a.seconds==null?"· stopped":"· "+a.seconds+"s"}</p>`).join("")}
 </section>
 ${r.evidence.length?`<div class="chips">${r.evidence.map((path,i)=>`<button class="secondary ${i===r.evidence.length-1?"chosen":""}" data-do="frame" data-id="${esc(path)}">${path.includes("replay")?"Replay":path.includes("final")?"Final":"Step "+(i+1)}</button>`).join("")}</div>
 <img class="image" id="frame" src="${esc(imagePath(r.evidence.at(-1)))}" alt="Selected session screenshot">`:""}
 ${details([["Tester claim",r.claim||"None"],["Duration",duration(r.seconds)],["Attempt",r.attempt],["Model calls",r.usage.calls],["Friction",r.friction.join(" • ")||"None recorded"]])}
 <button class="secondary" data-do="case" data-id="${c.id}">Inspect test case ${c.id}</button>`,true);
}
function showCase(id){
 const c=by(cases(),id), f=feature(c);
 dialog(c.id+" · "+title(c),`<h3>${esc(c.goal)}</h3>${details([["Observed action",f.action],["Source",f.start],["Target",f.url],["Basis",c.basis],["Requires",c.preconditions.join(", ")],["Checks",c.checks.join(", ")],["Behavior",c.behaviors.join(", ")],["Step limit",c.steps]])}
 <h3>Source evidence</h3><div class="chips">${f.evidence.map(k=>`<button class="secondary" data-do="shot" data-id="${k}">${icon("images")}${k}</button>`).join("")}</div>
 <h3>Assignments</h3>${results().filter(r=>task(r).id===id).map(r=>`<button class="secondary" data-do="session" data-id="${r.assignment_id}">${r.assignment_id} · ${esc(person(r).label)} ${verdict(r.verdict)}</button>`).join("")||"<p>No eligible assignment. See coverage notes.</p>"}`);
}
function showShot(id){
 const e=by(data.capabilities.evidence,id);
 dialog(id+" · "+(e.heading||e.state),`<p>${esc(e.url)} · ${esc(e.state)}</p>
 <img class="image" src="${esc(imagePath(e.screenshot))}" alt="Discovery screenshot">
 ${e.mobile_overflow===null?"":`<details><summary>390 px viewport · ${e.mobile_overflow?"overflow detected":"no horizontal overflow"}</summary><img class="image" src="${esc(imagePath(e.screenshot.replace(".png","-mobile.png")))}" alt="Mobile screenshot"></details>`}
 ${details([["Visible controls",e.controls.map(x=>x.name).join(", ")||"None"],["Network",e.network.map(x=>x.method+" "+x.path+" · "+x.status).join(", ")||"None"],["Console errors",e.errors.join(", ")||"None"]])}`,true);
}
function about(){
 if(!data)return dialog("Local workspace","Choose New run to collect a report.");
 const m=data.manifest, s=m.settings, u=m.usage;
 dialog("About this run",details([["Run ID",m.run_id],["Revision",m.revision],["Provider",provider(s)],["Model",s.model],["Time zone",s.timezone],["Duration",duration((Date.parse(m.finished)-Date.parse(m.started))/1000)],["Planned coverage",data.plan.overall],["Critical coverage",data.plan.critical],["Coverage targets",data.plan.target_met?"Met":"Missed"],["Step limit",s.steps],["Calls",u.calls],["Input / output tokens",u.input_tokens+" / "+u.output_tokens],["Spend","$"+u.spend_usd.toFixed(6)],["Unsettled","$"+u.reserved_usd.toFixed(6)]])+
 "<p>Evaluable sessions include verified passes, reproduced failures and user abandonment. Browser observations are synthetic. Keyboard input does not simulate a screen reader.</p>");
}
function newRun(){
 if(embedded)return dialog("Start a local run","<p>Open Start-Lab.cmd in the project folder. The live dashboard lets you paste a website link and configure Ollama, OpenAI or Claude. This exported report is for offline review.</p>");
 demoTarget="";screen="launch";filter="All";render();window.scrollTo(0,0);$("website").focus();
}
function download(name,content,type){
 const a=document.createElement("a");a.download=name;
 const url=URL.createObjectURL(new Blob([content],{type}));a.href=url;a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);
}
function exportRun(){
 dialog("Export report",`<p>Choose a local copy for this run. The interactive report includes the captured screenshots. Review them before sharing.</p>
 <button class="primary" data-do="html">${icon("download")}Interactive HTML</button>
 <button class="secondary" data-do="md">Markdown summary</button>
 <button class="secondary" data-do="json">JSON results</button>`);
}
async function loadRun(id){
 if(archive){
  data=archive.find(d=>d.manifest.run_id===id);
  screen="home";filter="All";render();window.scrollTo(0,0);return;
 }
 const response=await fetch("/run/"+id);
 if(!response.ok) throw Error("Run unavailable");
 data=await response.json();screen="home";filter="All";render();window.scrollTo(0,0);
}
async function refresh(){
 if(embedded)return;
 clearTimeout(timer);
 try{
  const res=await (await fetch("/api/history")).json(),wasBusy=busy;
  items=res.items;job=res.job;busy=res.busy;
  const finished=items.find(x=>x.run_id===job.run_id&&x.phase==="Complete");
  if(finished&&wasBusy&&job.phase==="Complete"&&finished.run_id!==data?.manifest.run_id)await loadRun(finished.run_id);
  else if(screen==="history")render();
  else sidebar();
  if(screen==="launch")syncLaunch();
  const error=items.find(i=>i.run_id===job.run_id)?.notice;
  $("progress").textContent=job.phase==="Error"?(error||"Run failed. Check the input and browser installation."):busy?"Current run · "+job.phase:"";
  timer=setTimeout(refresh,busy?1300:7000);
 }catch{$("progress").textContent="Local dashboard disconnected. Reconnecting…";timer=setTimeout(refresh,5000)}
}
document.addEventListener("click",async e=>{
 const el=e.target.closest("[data-do]");
 if(document.body.classList.contains("show")&&!e.target.closest("aside")){document.body.classList.remove("show");return}
 if(!el)return;
 const action=el.dataset.do,id=el.dataset.id;
 if(action==="menu"){document.body.classList.add("show");return}
 document.body.classList.remove("show");
 try{
 switch(action){
  case "close":$("modal").close();break;
  case "nav":screen=id;filter="All";render();window.scrollTo(0,0);break;
  case "load":await loadRun(id);break;
  case "filter":filter=id;render();break;
  case "session":sessionView(id);break;
  case "frame":$("frame").src=imagePath(id);el.parentElement.querySelectorAll("button").forEach(b=>b.classList.toggle("chosen",b===el));break;
  case "case":showCase(id);break;
  case "shot":showShot(id);break;
  case "new":newRun();break;
  case "settings":showSettings();break;
  case "about":about();break;
  case "export":exportRun();break;
  case "md":download("summary.md",data.summary,"text/markdown");$("modal").close();break;
  case "json":download("results.json",JSON.stringify(results(),null,2),"application/json");$("modal").close();break;
  case "html":{
   $("modal").close();
   if(embedded){
    const clone=document.documentElement.cloneNode(true);
    clone.querySelector("#dialogBody").innerHTML="";
    clone.querySelector("#view").innerHTML="";
    download(archive?"UX-Swarm-Results.html":"report.html","<!doctype html>"+clone.outerHTML,"text/html");
   }else{
    const a=document.createElement("a");a.href="/run/"+data.manifest.run_id+"/report.html";a.download="report.html";a.click();
   }
  }
 }
 }catch{$("toast").textContent="Could not open this result.";setTimeout(()=>$("toast").textContent="",3500)}
});
document.addEventListener("keydown",e=>{
 if(e.key==="Escape")document.body.classList.remove("show");
 if((e.key==="Enter"||e.key===" ")&&e.target.matches("tr[data-do]")){e.preventDefault();e.target.click()}
});
if(embedded)render();else startLab();
