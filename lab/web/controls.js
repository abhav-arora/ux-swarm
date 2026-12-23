// Included in the live dashboard only. No keys are rendered or stored by the browser.
const services={auto:"Auto",ollama:"Ollama",openai:"OpenAI",anthropic:"Claude",deterministic:"Scripted"};
const sources={dotenv:".env file",environment:"Environment variable",session:"Current session",windows:"Windows vault",missing:"No key"};
const paid=p=>p==="openai"||p==="anthropic";
const options=(entries,value)=>Object.entries(entries).map(([k,v])=>
  `<option value="${esc(k)}" ${k===value?"selected":""}>${esc(v)}</option>`).join("");
const gear='<svg viewBox="0 0 24 24" class="ico" aria-hidden="true"><path d="M3 6h4m4 0h10M3 12h10m4 0h4M3 18h3m4 0h11"/><circle cx="9" cy="6" r="2"/><circle cx="15" cy="12" r="2"/><circle cx="8" cy="18" r="2"/></svg>';
let prefs, draftURL="",sending=false,demoTarget="";
const minimum=rate=>Math.ceil((rate.input_per_m*rate.context+512*rate.output_per_m)/10000)/100;

async function api(path,body){
  const response=await fetch("/api/"+path,body===undefined?{cache:"no-store"}:{
    method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)
  });
  const result=await response.json();
  if(!response.ok)throw Error(result.error||"The local server rejected this request.");
  return result;
}
async function startLab(){
  screen="launch";
  $("modal").addEventListener("close",()=>{
    if(!$("modal").open)$("dialogBody").replaceChildren();
  });
  try{
    prefs=await api("settings");
    render();
    refresh();
  }catch(e){
    $("view").textContent="Cannot open the dashboard. Restart Start-Lab.cmd and reload. "+e.message;
  }
}
function decorateNavigation(){
  const active=screen==="launch";
  $("nav").insertAdjacentHTML("afterbegin",`<button class="sidebtn ${active?"active":""}" data-do="new">${icon("globe")}Test a website</button>`);
  $("nav").insertAdjacentHTML("beforeend",`<button class="sidebtn" data-do="settings">${gear}Settings</button>`);
  if(!data)$("nav").querySelectorAll("button[disabled]").forEach(b=>b.hidden=true);
  $("export").hidden=active||!data;
  const top=document.querySelector("header .tools button:last-child");
  top.dataset.do=active?"settings":"new";
  top.className=active?"secondary":"primary";
  top.innerHTML=active?gear+"Settings":icon("plus")+"New run";
  document.querySelector('aside [data-do="about"]').hidden=active||!data;
  document.title="UX Swarm · "+(active?"Test a website":nav[screen]);
}
function launchWebsite(){
  const d=prefs.defaults;
  $("view").innerHTML=`
    <section class="hero launchHero">${art}<div class="content">
      <div class="eyebrow">Browser testing</div><h1>Test a website</h1>
      <p>Paste a link to discover tasks, match personas and check the results in Chrome.</p>
    </div></section>
    <form class="panel launch" id="runForm" autocomplete="off">
      <div class="head"><h2><label id="urlTitle" for="website">Website URL</label></h2>
        <div class="switch"><button type="button" id="useUrl">Your website</button>
        <button type="button" id="useDemo">Try a demo</button></div></div>
      <div class="inputs">
        <div id="urlBox">${icon("globe")}<input id="website" inputmode="url" maxlength="2048" required
           spellcheck="false" autocomplete="off" autocapitalize="none" placeholder="https://example.com"></div>
        <select id="demo" hidden><option value="fixture">Campus events · working filter</option>
          <option value="broken">Campus events · broken filter</option></select>
        <p class="small" id="urlHelp"></p>
        <div class="limits">
          <label>Provider<select id="runProvider">${options(services,d.provider)}</select></label>
          <label>Session limit<input id="sessions" type="number" min="1" max="50" required value="${d.sessions}"></label>
          <label>Steps per session<input id="steps" type="number" min="1" max="30" required value="${d.steps}"></label>
        </div>
        <div id="providerInfo" class="detailbar"></div>
        <div id="billing" hidden>
          <label>Run budget in USD<input id="cap" type="number" step="0.01" max="${d.budget_usd}" value="${d.budget_usd}"></label>
          <p class="small" id="rateHint"></p>
          <label class="tick"><input type="checkbox" id="consent"><span id="notice"></span></label>
        </div>
        <div role="alert" class="bad" id="runError"></div>
        <div class="detailbar launchFoot"><span class="note">${icon("lock","violet")}Read-only discovery · Isolated browser sessions</span>
          <button class="primary" id="go" type="submit">Start run ${icon("next")}</button></div>
      </div>
    </form>
    <div class="cards stages">${[
      ["globe","Discover","Inspect public pages and supported controls."],
      ["people","Test","Run the tasks with relevant personas."],
      ["check","Verify","Check outcomes against browser evidence."]
    ].map(([i,t,s])=>`<section class="panel">${icon(i,i==="people"?"violet":"pink")}<h3>${t}</h3><p>${s}</p></section>`).join("")}</div>`;
  $("website").value=draftURL;
  if(demoTarget)$("demo").value=demoTarget;
  function toggle(demo){
    demoTarget=demo?$("demo").value:"";
    $("urlTitle").textContent=demo?"Demo website":"Website URL";
    $("urlTitle").htmlFor=demo?"demo":"website";
    $("urlBox").hidden=$("website").disabled=demo;
    $("demo").hidden=$("demo").disabled=!demo;
    $("useDemo").classList.toggle("chosen",demo);
    $("useUrl").classList.toggle("chosen",!demo);
    $("useDemo").setAttribute("aria-pressed",demo);
    $("useUrl").setAttribute("aria-pressed",!demo);
    $("urlHelp").textContent=demo?"Use a built-in sample to check the tester.":"Use a public page you have permission to test. Leave out passwords and private links.";
    if(!demo&&window.innerWidth>700)$("website").focus();
    changed();
  }
  function changed(){
    draftURL=$("website").value;
    $("consent").checked=false;
    $("runError").textContent="";
    syncLaunch();
  }
  $("useDemo").onclick=()=>toggle(true);
  $("useUrl").onclick=()=>toggle(false);
  $("demo").onchange=()=>toggle(true);
  for(const id of ["website","sessions","steps","cap"])$(id).oninput=changed;
  $("consent").onchange=syncLaunch;
  $("runProvider").onchange=providerDetails;
  $("runForm").onsubmit=submitLab;
  toggle(Boolean(demoTarget));
  providerDetails();
}
function currentProvider(){
  const selected=$("runProvider").value;
  if(selected==="auto")return prefs.auto;
  return paid(selected)&&prefs.keys[selected]==="missing"?"ollama":selected;
}
function providerDetails(){
  const p=currentProvider(),selected=$("runProvider").value,d=prefs.defaults;
  const fallback=paid(selected)&&selected!==p;
  const info=fallback?"No "+services[selected]+" key. Using local Ollama.":
    paid(p)?sources[prefs.keys[p]]:p==="ollama"?"Local inference · No API charges":"No model required";
  $("runError").textContent="";
  $("providerInfo").innerHTML=`<div class="identity">${icon(paid(p)?"chip":"monitor","violet")}
      <span>${esc(services[p])}${d[p]?" · "+esc(d[p]):""}<small>${esc(info)}</small></span></div>
      <button type="button" class="link" data-do="settings">${fallback?"Add API key":"Configure"}${icon("next")}</button>`;
  $("billing").hidden=$("cap").disabled=$("consent").disabled=!paid(p);
  $("consent").required=$("cap").required=paid(p);
  $("consent").checked=false;
  if(paid(p)){
    const min=minimum(prefs.models[p][d[p]]);
    $("cap").min=String(min);
    $("rateHint").textContent="Each request needs at least $"+min.toFixed(2)+" available. The estimate is updated using token counts.";
    $("notice").textContent="Allow paid "+services[p]+" calls for this run. Page text, URLs, tasks, personas and actions go to the provider. Screenshots stay in the project.";
  }
  syncLaunch();
}
function syncLaunch(){
  if(!$("go"))return;
  const cloud=paid(currentProvider()),low=cloud&&Number($("cap").min)>prefs.defaults.budget_usd;
  $("go").disabled=sending||busy||low||(cloud&&!$("consent").checked);
  $("go").innerHTML=busy?"Run in progress":sending?"Starting…":"Start run "+icon("next");
  if(low)$("runError").textContent="Increase the maximum budget in Settings to cover one request.";
}
async function submitLab(event){
  event.preventDefault();
  if(sending||busy||$("go").disabled)return;
  const target=demoTarget||$("website").value.trim();
  if(!demoTarget&&(!target||["fixture","broken"].includes(target))){
    $("runError").textContent="Paste a website link or choose Try a demo.";return;
  }
  const p=currentProvider();
  const body={target,provider:p,model:prefs.defaults[p]||"scripted-v1",
    sessions:Number($("sessions").value),steps:Number($("steps").value),
    allow_paid:paid(p)&&$("consent").checked,budget_usd:paid(p)?Number($("cap").value):0};
  sending=true;syncLaunch();$("runError").textContent="";
  try{
    await api("run",body);
    busy=true;draftURL="";demoTarget="";
    if($("consent"))$("consent").checked=false;
    await refresh();
  }catch(e){if($("runError"))$("runError").textContent=e.message}
  finally{sending=false;syncLaunch()}
}

function showSettings(){
  const d=prefs.defaults;
  const selected=$("runProvider")?.value||d.provider;
  dialog("Settings",`<form id="config" class="stack" autocomplete="off">
    <label>Default provider<select id="service">${options(services,selected)}</select></label>
    <div class="stack" id="fields"></div>
    <div class="row">
      <label>Session limit<input id="maxSessions" type="number" min="1" max="50" required value="${d.sessions}"></label>
      <label>Steps per session<input id="maxSteps" type="number" min="1" max="30" required value="${d.steps}"></label>
    </div>
    <div id="feedback" role="status"></div>
    <div class="row"><button type="button" class="secondary" data-do="close">Cancel</button>
      <button class="primary" type="submit" id="saveSettings">Save settings</button></div>
  </form>`);
  const form=$("config");
  let revision=0;
  function status(message,error=false){
    if(!form.isConnected)return;
    $("feedback").textContent=message;
    $("feedback").className=error?"bad":"good";
  }
  function fields(){
    revision++;status("");
    const p=$("service").value;
    if(!paid(p)){
      $("fields").innerHTML=p==="deterministic"?"<p>Scripted mode uses fixed browser actions. No inference or API key is required.</p>":
        `${p==="auto"?`<p>Auto currently selects <b>${services[prefs.auto]}</b>. It follows SWARM_PROVIDER in .env. With auto, OpenAI takes priority over Claude. With no keys it uses Ollama.</p>
        <div class="detailbar"><small>OpenAI · ${sources[prefs.keys.openai]}</small><small>Claude · ${sources[prefs.keys.anthropic]}</small></div>`:""}
        <label>Local Ollama model<input id="configModel" maxlength="110" required value="${esc(d.ollama)}"></label>
        <p>Use an installed model from <code>ollama list</code>. Select OpenAI or Claude above to configure an API key.</p>`;
      return;
    }
    const source=prefs.keys[p];
    $("fields").innerHTML=`
      <label>Model<select id="configModel">${options(Object.fromEntries(Object.keys(prefs.models[p]).map(k=>[k,k])),d[p])}</select></label>
      <p id="prices"></p>
      <div class="detailbar"><label for="secret">${services[p]} API key</label><small>${sources[source]}</small></div>
      <input type="password" id="secret" autocomplete="new-password" spellcheck="false" maxlength="1024"
          placeholder="${source==="missing"?"Optional · falls back to Ollama":"Leave blank to keep current key"}">
      ${prefs.windows?'<label class="tick"><input type="checkbox" id="remember">Remember new key with Windows encryption</label>':""}
      <p>New keys last until the dashboard stops unless saved with Windows encryption. You can also set <code>${p.toUpperCase()}_API_KEY</code> in .env and restart.</p>
      <div class="detailbar"><button class="secondary" type="button" id="probe">Test key</button>
        ${["windows","session"].includes(source)?'<button class="link" id="forget" type="button">Remove stored key</button>':""}</div>
      <p>Test key checks model access without generating content.</p>
      <label>Maximum per run in USD<input id="budget" type="number" step="0.01" required value="${d.budget_usd}"></label>`;
    function price(){
      revision++;status("");
      const rate=prefs.models[p][$("configModel").value];
      $("budget").min=String(minimum(rate));
      $("prices").textContent="Per million tokens · $"+rate.input_per_m+" input / $"+rate.output_per_m+
        " output. Minimum request hold $"+minimum(rate).toFixed(2)+".";
    }
    price();
    $("configModel").onchange=price;
    $("secret").oninput=()=>{revision++;status("")};
    $("probe").onclick=async()=>{
      const key=$("secret").value.trim(),btn=$("probe"),token=++revision;
      if(!key&&source==="missing"){status("Enter a key first.",true);return}
      btn.disabled=true;status("Checking model access…");
      try{
        await api("settings/check",{provider:p,model:$("configModel").value,api_key:key||null});
        if(token===revision)status("Model access confirmed.");
      }catch(e){if(token===revision)status(e.message,true)}
      finally{btn.disabled=false}
    };
    if($("forget"))$("forget").onclick=async()=>{
      revision++;
      try{
        prefs=await api("settings/forget",{provider:p});
        if(form.isConnected){fields();status("Removed stored key. Environment and .env keys are unchanged.")}
        if($("runProvider"))providerDetails();
      }catch(e){status(e.message,true)}
    };
  }
  $("service").onchange=fields;
  fields();
  form.onsubmit=async e=>{
    e.preventDefault();
    const p=$("service").value,key=$("secret")?.value.trim();
    const defaults={...d,provider:p,steps:Number($("maxSteps").value),sessions:Number($("maxSessions").value)};
    if($("configModel"))defaults[p==="auto"?"ollama":p]=$("configModel").value.trim();
    if(paid(p))defaults.budget_usd=Number($("budget").value);
    revision++;$("saveSettings").disabled=true;
    try{
      prefs=await api("settings",{defaults,api_key:key||null,remember:Boolean(key&&$("remember")?.checked)});
      if(form.isConnected){if($("secret"))$("secret").value="";$("modal").close()}
      if(screen==="launch")launchWebsite();
      $("toast").textContent="Settings saved";
      setTimeout(()=>$("toast").textContent="",2500);
    }catch(e){status(e.message,true);if(form.isConnected)$("saveSettings").disabled=false}
  };
}
