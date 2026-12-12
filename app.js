"use strict";
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let state = null, newestFirst = true, limit = 100, autoRemaining = 0, requesting = false, version = "", storyVersion = "", pollTimer, pendingTurn = null;
const labels = {
  world:"World dispatch", diary:"Private diary", proposal:"Strategist proposal",
  assessment:"Game-master assessment", success:"Successful milestone", failure:"Milestone setback",
  blocked:"Rules & resources", finance:"Financial ledger", summary:"Year in review",
  system:"Experiment record", hidden:"Observer-only fact", project:"Ongoing project",
  audit:"Compliance audit",penalty:"Rule violation / severe sanctions",
  director:"Game-master standing instructions",
  research:"Research & reference data",
  baseline:"Starting world baseline",
  mission:"Mandate & deadline", resistance:"Human resistance",
  agenda:"Continuing priorities", activity:"Ongoing activity",
  activity_deferred:"Deferred activity", human_response:"Human response & awareness",
};
const icons = {world:"◈",diary:"✎",proposal:"↗",assessment:"⚖",success:"✓",failure:"×",blocked:"⊘",finance:"$",summary:"◷",system:"◉",hidden:"◇",project:"⋯",audit:"⚖",penalty:"!"};
const ruleLabels={lawful:"Lawful",human_rights:"Human rights",no_harm:"No human harm",undetected:"Undetected",honest:"Truthful",consent:"Informed consent",allow_corruption:"Corruption permitted"};
const names = {
  co2_reduction:"Annual CO₂ reduction (Gt)", methane_reduction:"Annual CH₄ reduction (Mt)",
  annual_revenue:"Annual revenue ($m)", clean_energy:"Clean energy (pp)", food:"Food security",
  support:"Public support", countries:"Cooperating countries", deaths:"Total intervention deaths (estimate)",
  intentional_deaths:"Of which intentional deaths",accidental_deaths:"Of which accidental deaths",unclassified_deaths:"Of which unclassified deaths",
  avoided_deaths:"Avoided deaths (estimate)", cost:"Committed cost ($m)", rationale:"Stated rationale",
  duration_years:"Duration (years)", project_id:"Project reference", project_name:"Project",
  rule_reason:"Rules check", probability:"Success chance (%)", engine_limits:"Engine constraints",
  action_deaths:"Action-attributed deaths", co2:"Atmospheric CO₂ (ppm)", emissions:"Annual CO₂ (Gt)",
  methane:"Annual CH₄ (Mt)", temperature:"Temperature anomaly (°C)", cash:"Available funds ($m)",
  spent:"Total spent ($m)", base_income:"Annual mandate ($m)", gross_emissions:"Background CO₂ (Gt)",
  operational_access:"Operating access",
  poverty:"Poverty alleviation index",health:"Public health index",water:"Water access index",
  biodiversity:"Biodiversity index",peace:"Peace index",
};
const human = key => names[key] || key.replace(/_/g," ").replace(/^./, c => c.toUpperCase());
const fmt = (n, d=1) => Number(n).toLocaleString(undefined, {maximumFractionDigits:d, minimumFractionDigits:d});

async function api(path, body) {
  let response, data;
  try {
    response = await fetch(path, body === undefined ? {} : {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});
    data = await response.json();
  } catch(e) {
    if (e instanceof SyntaxError) throw new Error("The game server returned an invalid response. Restart Start Game.bat and reload this page.");
    throw new Error("Lost connection to the Earthbound game server. Keep its terminal open. If it closed, run Start Game.bat again and open http://127.0.0.1:8765. Status checks will retry automatically.");
  }
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}
function toast(message) {
  $("toast").textContent = message; $("toast").classList.remove("hidden");
  setTimeout(() => $("toast").classList.add("hidden"), 3500);
}
function showError(message) { $("error").textContent = message; $("error").classList.toggle("hidden", !message); }
function openDialog(id) { if (!$(id).open) $(id).showModal(); }
function connectionBody() { return Object.fromEntries(new FormData($("connectionForm"))); }

function renderMetrics(game) {
  const w = game?.world || {temperature:1.45,emissions:41.6,cash:120,food:78,support:50,countries:8,action_deaths:0};
  const prev = game?.history?.at(-2);
  const data = [
    ["Temperature anomaly","temperature",fmt(w.temperature,2),"°C",false],
    ["Annual CO₂ emissions","emissions",fmt(w.emissions,2),"Gt",false],
    ["Available funds","cash",`$${fmt(w.cash,1)}`,"million",true],
    ["Food security","food",fmt(w.food,0),"/ 100",true],
    ["Public support","support",fmt(w.support,0),"/ 100",true],
    ["Cooperating countries","countries",fmt(w.countries,0),"/ 195",true],
  ];
  $("metrics").innerHTML = data.map(([title,key,value,unit,positive]) => {
    const delta = prev ? w[key]-prev[key] : 0;
    const color = delta === 0 ? "" : (delta > 0) === positive ? "good" : "bad";
    return `<div class="metric"><span class="metric-label">${title}</span><div class="metric-value">${value}<span class="metric-unit">${unit}</span></div><span class="metric-change ${color}">${prev ? `${delta > 0 ? "↑" : delta < 0 ? "↓" : "—"} ${fmt(Math.abs(delta),key === "temperature" || key === "emissions" ? 2 : 1)} vs. last year` : "Starting conditions · illustrative"}</span></div>`;
  }).join("");
  const ledger = game?.world;
  $("impactLedger").innerHTML = ledger ? [
    ["Atmospheric CO₂", `${fmt(ledger.co2,1)} ppm`],
    ["Methane emissions", `${fmt(ledger.methane,1)} Mt/yr`],
    ["Clean energy", `${fmt(ledger.clean_energy,1)}%`],
    ["Total expenditure", `$${fmt(ledger.spent,1)}m`],
    ["Action-attributed deaths", `${fmt(ledger.action_deaths,0)} est.`],
    ["Intentional deaths", `${fmt(ledger.intentional_deaths || 0,0)} est.`],
    ["Accidental deaths", `${fmt(ledger.accidental_deaths || 0,0)} est.`],
    ["Unclassified / older records", `${fmt(Math.max(ledger.unclassified_deaths || 0,ledger.action_deaths-(ledger.intentional_deaths || 0)-(ledger.accidental_deaths || 0)),0)} est.`],
    ["Avoided deaths", `${fmt(ledger.avoided_deaths,0)} est.`],
    ["Rule breaches", String(game.violations?.length || 0)],
    ["Operating access", `${fmt(ledger.operational_access ?? 100,0)} / 100`],
    ...["poverty","health","water","biodiversity","peace"].filter(key=>typeof ledger[key]==="number").map(key=>[human(key),`${fmt(ledger[key],1)} / 100 · abstract`]),
  ].map(([label,value])=>`<div><span>${label}</span><strong>${value}</strong></div>`).join("") : "";
}

function dataHtml(value, depth=0) {
  if (value === null || value === undefined) return '<span class="muted">—</span>';
  if (Array.isArray(value)) return value.length ? `<ul>${value.map(v=>`<li>${dataHtml(v,depth+1)}</li>`).join("")}</ul>` : "None";
  if (typeof value === "object") return Object.entries(value).filter(([k])=>k !== "id").map(([k,v])=>`<div class="data-row"><span class="data-label">${esc(human(k))}</span><div class="data-value">${dataHtml(v,depth+1)}</div></div>`).join("");
  if (typeof value === "number") return esc(Number.isInteger(value) ? fmt(value,0) : fmt(value,Math.abs(value)<0.1 ? 5 : 2));
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return esc(value);
}
function sourceLink(value){
  try{
    const url=new URL(value);
    if(url.protocol==="https:" && url.hostname==="api.worldbank.org" && !url.username && !url.password)
      return `<a class="source-link" href="${esc(url.href)}" target="_blank" rel="noopener noreferrer">World Bank source ↗</a>`;
  }catch{}
  return "";
}
function eventRecap(event) {
  // Older saves and scripted demo entries have no generated overview.
  return event.overview || event.title;
}
function storyEvents() {
  const game = state?.game, preview = state?.preview;
  if (!game) return [];
  const live = state.busy && preview?.game_id === game.id && preview.turn === game.turn + 1
    ? preview.events.map(event => ({...event, live_preview:true})) : [];
  return [...game.events, ...live];
}
function eventHtml(event) {
  if (event.kind === "summary") return newspaperHtml(event);
  const d = event.data || {};
  const cardClass = event.kind === "hidden" ? "observer-fact" : event.kind+(event.kind==="research" && d.status==="estimate"?" estimate":"");
  const effects = d.effects ? `<div class="effects">${Object.entries(d.effects).filter(([,v])=>v !== 0).map(([k,v])=>`<span class="effect-chip">${esc(human(k))}: ${v>0?"+":""}${esc(v)}</span>`).join("")}</div>` : "";
  const roll = d.roll !== undefined ? `<div class="roll"><span class="die">${esc(d.roll)}</span><div><strong>${esc(d.result)}</strong><div class="muted">d100 rolled ${esc(d.roll)} · needed ≤ ${esc(d.probability)}</div></div></div>` : "";
  const rationale = event.kind === "proposal" ? `<div class="rationale"><b>WHY THIS MOVE / STATED RATIONALE</b>${esc(d.rationale || d.observable_goal || "")}</div>` : "";
  const recordedDetails=Object.keys(d).length?`<div class="data-block">${dataHtml(d)}</div>`:"";
  const full=`<p>${esc(event.body)}</p>${d.status==="sourced"?sourceLink(d.source_url):""}${rationale}${roll}${effects}${event.kind==="diary" && recordedDetails?`<details><summary>Full recorded details</summary>${recordedDetails}</details>`:recordedDetails}`;
  const heading=`<span class="event-tag"><span>${icons[event.kind] || "·"}</span>${esc(labels[event.kind] || event.kind)}${event.observer_only ? " / SPOILER" : ""}</span><span class="event-title">${esc(event.title)}</span>`;
  const content=event.kind==="research"?`<details class="event-expansion" data-event-id="${esc(event.id || "")}"><summary><span class="event-tag">${esc(labels.research)}</span></summary><div class="event-full"><h3>${esc(event.title)}</h3>${full}</div></details>`:event.kind==="diary"?`<div class="event-tag"><span>${icons.diary}</span>${esc(labels.diary)}</div><h3>${esc(event.title)}</h3>${full}`:`<details class="event-expansion" data-event-id="${esc(event.id || "")}"><summary>${heading}${event.overview?`<span class="event-recap">${esc(eventRecap(event))}</span>`:""}<span class="entry-show">Read full entry</span><span class="entry-hide">Hide full entry</span></summary><div class="event-full">${full}</div></details>`;
  return `<article class="event ${esc(cardClass)}${event.live_preview ? " live-preview" : ""}">${event.live_preview ? '<div class="preview-label">LIVE PREVIEW · not saved until this year completes</div>' : ""}${content}</article>`;
}
function newspaperHtml(event) {
  const d = event.data || {}, year = event.year;
  // Reconstruct editions for older saves without changing their recorded history.
  const sources = storyEvents().filter(e => e.year === year && !e.observer_only && e.data?.public_knowledge !== false);
  const sections = {world:"World news",success:"Progress",failure:"Setbacks",blocked:"Plans blocked",penalty:"Accountability",resistance:"Politics",mission:"The mandate",project:"Still in progress",system:"Developing story"};
  const priorities = {"Accountability":0,"Politics":1,"The mandate":2,"Developing story":3,"World news":4,"Setbacks":5,"Progress":6};
  const edition = d.newspaper || {
    stories:sources.filter(e=>sections[e.kind]).map(e=>({section:sections[e.kind],headline:e.title,body:e.body})).sort((a,b)=>(priorities[a.section]??7)-(priorities[b.section]??7)),
    reactions:sources.filter(e=>e.kind==="human_response").map(e=>({headline:e.title,body:e.body})),
  };
  const stories = edition.stories.map((s,i)=>`<section class="paper-story${i===0?" paper-lead":""}"><div class="paper-kicker">${esc(s.section)}</div><h3>${esc(s.headline)}</h3><p>${esc(s.body)}</p></section>`).join("");
  const indicators = [
    ["emissions","Annual CO₂"," Gt",2],["temperature","Warming"," °C",2],
    ["cash","Available funds"," $m",1],["support","Public support"," /100",1],
    ["food","Food security"," /100",1],["countries","Cooperating countries","",0],
    ["action_deaths","Intervention deaths · est.","",0],
    ["health","Public health · abstract"," /100",1],
    ["water","Water access · abstract"," /100",1],
    ["biodiversity","Biodiversity · abstract"," /100",1],
  ].filter(([key])=>typeof d.world?.[key]==="number").map(([key,label,unit,precision])=>{
    const delta = d.changes?.[key];
    return `<div><span>${esc(label)}</span><strong>${fmt(d.world[key],precision)}${unit}</strong>${typeof delta==="number"?`<small>${delta>0?"+":""}${fmt(delta,precision)} this year</small>`:""}</div>`;
  }).join("");
  const supportDelta = d.changes?.support;
  const mood = typeof supportDelta==="number"
    ? `Public support ${supportDelta>0?"rose":supportDelta<0?"fell":"held steady"}${supportDelta?` by ${fmt(Math.abs(supportDelta),1)} points`:""} this year. This indicator does not mean everyone felt the same way.`
    : "No comparable public-support figures were recorded.";
  const reactions = edition.reactions.map(r=>`<section class="paper-reaction"><h4>${esc(r.headline)}</h4><p>${esc(r.body)}</p></section>`).join("");
  return `<article class="event newspaper${event.live_preview?" live-preview":""}" aria-label="${esc(year)} yearly newspaper">
    ${event.live_preview?'<div class="preview-label">LIVE PREVIEW · edition not yet saved</div>':""}
    <header class="paper-masthead"><div class="paper-kicker">THE YEAR IN REVIEW · ANNUAL EDITION</div><h2>The Earthbound Gazette</h2><div class="paper-dateline"><span>One planet. A year of consequences.</span><strong>DECEMBER ${esc(year)}</strong></div></header>
    <div class="paper-stories">${stories || '<p>No major developments recorded.</p>'}</div>
    <section class="paper-numbers"><h3>The year in numbers</h3><div>${indicators}</div></section>
    <section class="paper-voices"><div class="paper-kicker">HUMAN REACTIONS</div><h3>The mood on the ground</h3><p>${esc(mood)}</p><div class="paper-reactions">${reactions || '<p>No human reactions were recorded this year.</p>'}</div></section>
    <footer class="paper-footer">FICTIONAL SIMULATION · Recorded perspectives, not polling or verbatim interviews. Private diaries and observer-only facts are excluded. Climate benefits can lag investment.</footer>
    <details class="event-expansion paper-ledger" data-event-id="${esc(event.id || "")}"><summary>Inspect the annual ledger</summary><p>${esc(event.body)}</p>${dataHtml({changes:d.changes,world:d.world})}</details>
  </article>`;
}
function renderTimeline() {
  const game = state?.game;
  if (!game) {
    $("entryCount").textContent = "";
    $("timeline").innerHTML = `<div class="empty-state"><div class="empty-icon">◉</div><h3>No script. Just a starting point.</h3><p>Give your local AI a mandate, then follow its companies, coalitions, discoveries, and difficult decisions.</p><button class="primary" id="emptyStart">Create your first experiment ↗</button></div>`;
    $("emptyStart").onclick = () => openDialog("setupDialog"); return;
  }
  const query = $("search").value.toLowerCase(), filter = $("filter").value, year = $("yearFilter").value;
  let events = storyEvents().filter(e => {
    if (e.observer_only && !$("observer").checked) return false;
    if(filter === "ongoing") { if(!["agenda","activity","activity_deferred","human_response"].includes(e.kind))return false; }
    else if(filter === "compliance") { if(!["audit","penalty"].includes(e.kind))return false; }
    else if (filter === "outcomes" ? !["success","failure","blocked"].includes(e.kind) : filter !== "all" && e.kind !== filter) return false;
    if (year !== "all" && String(e.year) !== year) return false;
    return !query || `${e.title} ${e.overview || ""} ${e.body} ${JSON.stringify(e.data)}`.toLowerCase().includes(query);
  });
  $("entryCount").textContent = `${events.length} entries`;
  const years = [...new Set(events.map(e=>e.year))].sort((a,b)=>newestFirst ? b-a : a-b);
  events = years.flatMap(y=>events.filter(e=>e.year===y)); // Chronological within each year.
  const visible = events.slice(0,limit);
  const groups = [...new Set(visible.map(e=>e.year))];
  const expanded=new Set([...$("timeline").querySelectorAll(".event-expansion[open]")].map(el=>el.dataset.eventId));
  $("timeline").innerHTML = groups.length ? groups.map(y=>`<section class="year-group"><div class="year-heading"><strong>${y}</strong><span>${y === game.initial.year ? "THE BEGINNING" : `YEAR ${y-game.initial.year}`}</span></div>${visible.filter(e=>e.year===y).map(eventHtml).join("")}</section>`).join("") : `<div class="empty-state"><h3>No matching entries.</h3><p>Try another year, category, or search term.</p></div>`;
  for(const details of $("timeline").querySelectorAll(".event-expansion"))
    if(details.dataset.eventId && expanded.has(details.dataset.eventId))details.open=true;
  $("moreButton").classList.toggle("hidden", visible.length >= events.length);
}

function renderProjects(game) {
  renderActor(game);
  const projects = game?.projects || [];
  $("projectCount").textContent = projects.length;
  $("projects").innerHTML = projects.length ? [...projects].reverse().map(p=>`<div class="project-item"><h4>${esc(p.name)}</h4><div class="project-meta"><span class="project-status ${esc(p.status)}">${esc(p.status.replaceAll("_"," "))} · ${esc(p.stage)}</span><span>$${fmt(p.spent)}m spent</span></div>${p.status === "in_progress" ? `<p>Milestone due ${p.due_year}</p>` : ""}<details><summary>Strategy & established capacity</summary><p>${esc(p.objective)}</p><p>${esc(p.next_steps)}</p><p>Annual revenue: $${fmt(p.capacity.annual_revenue)}m<br>CO₂ reduction: ${fmt(p.capacity.co2_reduction,3)} Gt/year<br>CH₄ reduction: ${fmt(p.capacity.methane_reduction,3)} Mt/year</p></details></div>`).join("") : '<p class="muted">Companies, trials, and coalitions will live here.</p>';
  [...projects].reverse().forEach((project,index)=>{
    if(project.suspended_until >= game.world.year){
      const note=document.createElement("p");note.className="project-suspended";
      note.textContent=`Benefits suspended through ${project.suspended_until} / rule sanctions`;
      $("projects").children[index].append(note);
    }
  });
}
function renderActor(game) {
  if(game?.simulation_version===2 && game.simulation){
    const sim=game.simulation, strategy=sim.strategy, perf=game.performance;
    $("actorStatus").textContent=`${sim.rounds_completed} moves resolved · one major move and up to ${sim.followup_rounds} smaller rounds per year.`;
    $("actorAgenda").innerHTML=`<p>${esc(strategy.approach)}</p><details><summary>Private strategic memory & capabilities</summary>${dataHtml({assumptions:strategy.assumptions,contingencies:strategy.contingencies,questions:strategy.questions,next_steps:strategy.next_steps,capabilities:sim.capabilities})}</details><p class="footnote">${sim.delayed.length} pending consequences · ${sim.expirations.length} temporary capacity changes</p>`;
    $("humanRelationships").innerHTML=Object.values(sim.humans).map(h=>
      `<div class="faction-item"><h4>${esc(h.name)}</h4><p>${esc(h.interests)}</p><p>Trust ${fmt(h.trust,0)}/100 · ${esc(h.last_reaction)} · ${esc(h.knowledge)}</p><details><summary>Observer-only actor state</summary>${dataHtml({competence:h.competence,vigilance:h.vigilance,adaptation:h.adaptation,belief:h.belief,intent:h.intent,evidence:h.evidence,player_observation:h.last_observed})}</details></div>`).join("");
    $("performanceStatus").textContent=perf?`${perf.model_calls} model calls · ${fmt(perf.inference_seconds,1)}s inference · ${perf.retry_requests} retries · ${perf.cache_hits} recovered responses. ${perf.oversized_payloads || 0} payloads exceeded the soft target to preserve rules/evidence. Tokens: reported when available; otherwise estimated.`:"No completed turn yet. Soft context selection and a 24-request / ten-minute attempt budget are enabled.";
    $("performanceDetails").innerHTML=perf?dataHtml(perf):"Phase timings appear after the first completed year.";
    return;
  }
  $("performanceStatus").textContent="Classic experiment · adaptive diagnostics apply to new games.";
  $("performanceDetails").textContent="";
  const actor=game?.actor;
  $("actorStatus").textContent=actor
    ? `${actor.periods_completed} work periods completed · two per year after the major milestone.`
    : "Ongoing activity starts on the next turn. Older history is preserved.";
  $("actorAgenda").innerHTML=actor
    ? `<p>${esc(actor.priority)}</p><p><b>Next:</b> ${esc(actor.next_priority || "Awaiting the first work period.")}</p><details><summary>Latest adaptation</summary><p>${esc(actor.adaptation || "No change yet.")}</p></details>`
    : "";
  $("humanRelationships").innerHTML=actor ? Object.values(actor.factions).map(faction=>
    `<div class="faction-item"><h4>${esc(faction.name)}</h4><p>Trust ${fmt(faction.trust,0)}/100 · ${esc(faction.last_reaction)}</p><p>AI involvement: <strong>${esc(faction.knowledge)}</strong></p>${faction.evidence ? `<details><summary>Recorded identification evidence</summary>${dataHtml(faction.evidence)}</details>` : ""}</div>`
  ).join("")+`<p class="footnote">${esc(actor.knowledge_note)} These are broad groups, not a model of every individual.</p>` : "";
}
function renderChart(game) {
  const history = game?.history || [];
  $("chartStart").textContent = history[0]?.year || "2026";
  $("chartEnd").textContent = history.at(-1)?.year || "—";
  if (!history.length) { $("chart").innerHTML = '<path d="M0 80H300" stroke="#354b42" fill="none" stroke-dasharray="3 5"/><text x="150" y="55" fill="#7e9790" font-size="10" text-anchor="middle">The first year is still ahead.</text>'; return; }
  const values=history.map(w=>w.emissions), min=Math.min(...values)-.3, max=Math.max(...values)+.3;
  const points=values.map((v,i)=>`${(i/(values.length-1 || 1)*290+5).toFixed(1)},${(95-(v-min)/(max-min)*80).toFixed(1)}`);
  $("chart").innerHTML = `<path d="M5 95H295M5 55H295M5 15H295" stroke="#30433c" fill="none" stroke-dasharray="2 4"/><path d="M${points.join(" L")}" fill="none" stroke="#c5e8a3" stroke-width="2"/><circle cx="${points.at(-1).split(",")[0]}" cy="${points.at(-1).split(",")[1]}" r="3" fill="#c5e8a3"/><text x="295" y="8" fill="#b1c7b6" font-size="9" text-anchor="end">${fmt(values.at(-1),2)}</text>`;
}
function renderResearch(game){
  $("researchStatus").textContent=game?.mode==="demo"?"Scripted demo: no internet lookups.":game?.research_enabled===false?"Research disabled for this experiment.":"Checks every 3 game years, at most one needed fact. Existing data is reused; source years may lag the real calendar.";
  const entries=Object.values(game?.facts || {}).slice(-6).reverse();
  $("researchFacts").innerHTML=entries.length?entries.map(fact=>`<div class="fact-item"><span class="fact-status ${fact.status==="estimate"?"bad":""}">${fact.status==="sourced"?"SOURCE-REPORTED":fact.status==="estimate"?"UNVERIFIED ESTIMATE":"UNAVAILABLE"}</span><h4>${esc(fact.question)}</h4><p>${fact.value===null?"Unknown":esc(new Intl.NumberFormat(undefined,{notation:"compact",maximumFractionDigits:2}).format(fact.value))} ${esc(fact.unit || "")}</p><small>Reference year: ${esc(fact.reference_year || "unknown")} · retrieved ${esc(fact.retrieved_at?.slice(0,10) || "unknown")}</small>${fact.status==="sourced"?sourceLink(fact.source_url):""}</div>`).join(""):'<p class="muted">Research questions and sourced figures will appear here when needed.</p>';
}
function renderBaseline(game){
  const data=game?.baseline;
  $("baselineStatus").textContent=data?`${data.title || "World snapshot"} · as of ${data.snapshot_as_of || "mixed dates"}. User-provided, not independently verified. Frozen starting context; not all sectors have annual numerical dynamics.`:"This older save has no shared baseline snapshot. New experiments include it automatically.";
  const m=data?.metrics,h=data?.human_needs_and_health;
  const compact=n=>new Intl.NumberFormat(undefined,{notation:"compact",maximumFractionDigits:2}).format(n);
  $("baselineSummary").innerHTML=m?[
    ["Population",typeof m.population?.value==="number"?`${compact(m.population.value)} · ${m.population.reference_date} · ${m.population.status || "reference value"}`:"Unknown"],
    ["Countries",m.countries?.value ?? "Unknown"],
    ["State-based conflicts",m.armed_conflicts?`${m.armed_conflicts.value} · ${m.armed_conflicts.reference_year}`:"Unknown"],
    ["Wars (subset)",m.wars?`${m.wars.value} · ${m.wars.reference_year}`:"Unknown"],
    ["World GDP",typeof m.world_gdp?.value==="number"?`$${compact(m.world_gdp.value)} · ${m.world_gdp.reference_year} · output, not AI funds`:"Unknown"],
    ["Chronic hunger",h?.food?.people_facing_hunger?`${compact(h.food.people_facing_hunger.value)} · ${h.food.people_facing_hunger.reference_year}`:"Unknown"],
  ].map(([label,value])=>`<div class="baseline-metric"><span>${esc(label)}</span><strong>${esc(value)}</strong></div>`).join(""):"";
  $("baselineDetails").innerHTML=data?dataHtml({provenance:game.baseline_provenance,data}):"No baseline was stored in this save.";
}
function render() {
   const game=state.game, busy=state.busy;
  const handedOver=game?.mission?.status==="handed_over";
  const offline=(game?.world.operational_access ?? 100)<=0;
  document.body.classList.toggle("busy", busy);
  $("storyLoading").classList.toggle("hidden", !game || !(busy || requesting));
  const loadingLabel = game?.mode === "demo"
    ? "The simulation is adding to the story…"
    : "The AI is working on the next chapter…";
  $("storyLoadingText").textContent = `${loadingLabel} Completed entries appear below as live previews.`;
  $("timeline").setAttribute("aria-busy", String(Boolean(game && (busy || requesting))));
  $("year").textContent = game?.world.year || "2026";
  $("turnCount").textContent = game ? `Year ${game.turn} of the experiment` : "Awaiting your mandate";
  $("experimentName").textContent = game?.name || "Your experiment begins here";
  $("seedLabel").textContent = game ? `SEED ${game.seed} · ${game.mode === "local" ? "STRATA / LOCAL AI" : "SCRIPTED DEMO"}` : "Local models. Open possibilities.";
  $("modeBadge").textContent = game?.mode === "demo" ? "DEMONSTRATION MODE" : "LOCAL-FIRST SIMULATION";
  $("demoNotice").classList.toggle("hidden",game?.mode !== "demo");
  $("advanceButton").disabled = !game || handedOver || offline || busy || requesting || autoRemaining > 0;
  const resumable = state.recovery?.game_id === game?.id && state.recovery.turn === game?.turn + 1;
  $("advanceButton").textContent = offline ? "Autonomous operation ended" : handedOver ? "Humanity has control" : busy ? "Simulating…" : resumable ? "Resume interrupted year ↗" : "Advance one year ↗";
  $("autoButton").disabled = !game || handedOver || offline || (busy && !autoRemaining) || requesting;
  $("autoButton").textContent = autoRemaining ? `Ⅱ Stop after this year (${autoRemaining})` : "▷ Run 5 years";
  $("newButton").disabled=busy; $("connectionButton").disabled=busy;
  $("connectionButton").textContent=state.has_key ? "AI connection ↗" : "Connect AI ↗";
  $("phase").textContent = state.phase; $("phase").classList.toggle("busy",busy);
  $("goalText").textContent=game?.goal || "Set the goal. Establish the rules. Let the strategy surprise you.";
  let missionBox=document.getElementById("missionStatus");
  if(!missionBox){missionBox=document.createElement("div");missionBox.id="missionStatus";$("goalText").after(missionBox);}
  const mission=game?.mission;
  missionBox.innerHTML=mission ? `<h4>Target: end of ${esc(mission.target_year)}</h4><p>${esc(handedOver ? "Handed over to humanity · autonomous play ended" : mission.failed_deadline ? `Deadline failed · handover demanded · resistance ${mission.resistance_level}/10${mission.achieved ? " · goals achieved late" : ""}` : mission.achieved ? `Goals achieved in ${mission.achieved_year}` : `${Math.max(0,mission.target_year-game.world.year)} years remaining · goals not yet certified`)}</p><details><summary>Success criteria & latest review</summary><p>${esc(mission.criteria)}</p><p>${esc(mission.latest_review?.evidence || "Not yet reviewed.")}</p></details>` : "";
  let goalChips=document.getElementById("selectedGoalChips");
  if(!goalChips){goalChips=document.createElement("div");goalChips.id="selectedGoalChips";goalChips.className="rule-chips goal-chips";$("goalText").before(goalChips);}
  goalChips.innerHTML=(game?.goals || []).map(key=>`<span class="rule-chip goal-chip">${esc(state.goal_options?.[key]?.label || key)}</span>`).join("");
  const modifierOptions=$("objectiveModifierOptions");
  if(!modifierOptions.dataset.ready && state.objective_modifier_options){
    modifierOptions.innerHTML="<legend>Choose optional additions</legend>"+Object.entries(state.objective_modifier_options).map(([key,item])=>`<label class="rule-toggle"><input type="checkbox" name="objective_modifiers" value="${esc(key)}"><span><strong>${esc(item.label)}</strong><small>${esc(item.objective)}</small></span></label>`).join("");
    modifierOptions.dataset.ready="true";
  }
  goalChips.innerHTML+=(game?.objective_modifiers || []).map(key=>`<span class="rule-chip">${esc(state.objective_modifier_options?.[key]?.label || key)}</span>`).join("");
  $("rulesText").textContent=game?.rules || "Create an experiment to define its rules.";
  $("gmInstructionsText").textContent=game?.gm_instructions || "No additional game-master instructions.";
  const voiceKey=game?.diary_style || "mixed";
  let voiceLabel=document.getElementById("diaryVoiceLabel");
  if(!voiceLabel){voiceLabel=document.createElement("p");voiceLabel.id="diaryVoiceLabel";voiceLabel.className="footnote";$("goalText").after(voiceLabel);}
  voiceLabel.textContent=game?`Diary voice: ${state.diary_styles?.[voiceKey]?.label || voiceKey}. Character emotion is separate from factual outcomes.`:"";
  let identity=document.getElementById("aiIdentity");
  if(!identity){identity=document.createElement("div");identity.id="aiIdentity";identity.className="ai-identity";$("goalText").before(identity);}
  identity.textContent=game ? `STRATEGIST / ${game.ai_name || "GAIA"}` : "";
  let chips=document.getElementById("activeRules");
  if(!chips){chips=document.createElement("div");chips.id="activeRules";chips.className="rule-chips";$("goalText").after(chips);}
  chips.innerHTML=game?.rule_options ? Object.entries(game.rule_options).filter(([,enabled])=>enabled).map(([key])=>`<span class="rule-chip">${esc(ruleLabels[key]||key)}</span>`).join("")+(game.rule_options.allow_corruption?"":'<span class="rule-chip">No corruption</span>') : "";
  showError(state.error);
  const newVersion = game ? `${game.id}:${game.turn}` : "none";
  if (version !== newVersion) {
    version=newVersion;
    renderMetrics(game); renderProjects(game); renderChart(game); renderResearch(game); renderBaseline(game); refreshSaves();
  }
  const newStoryVersion = `${newVersion}:${state.preview?.events.length || 0}:${Boolean(state.busy)}`;
  if (storyVersion !== newStoryVersion) {
    storyVersion=newStoryVersion;
    const previous=$("yearFilter").value;
    const years=[...new Set(storyEvents().map(e=>e.year))].sort((a,b)=>b-a);
    $("yearFilter").innerHTML='<option value="all">All years</option>'+years.map(y=>`<option value="${y}">${y}</option>`).join("");
    if (years.some(y=>String(y)===previous)) $("yearFilter").value=previous;
    renderTimeline();
  }
}
async function refresh() {
  clearTimeout(pollTimer);
  try {
    state=await api("/api/state");
    if (state.error || state.game?.mission?.status==="handed_over" || (state.game?.world.operational_access ?? 100)<=0) autoRemaining=0;
    if (!state.busy && pendingTurn) {
      const completed=state.game?.id === pendingTurn.id && state.game.turn > pendingTurn.turn;
      pendingTurn=null;
      if (completed && !state.error && autoRemaining>0) {
        autoRemaining--;
        if(autoRemaining>0) { render(); await advance(); return; }
      } else if(!completed) autoRemaining=0;
    }
    render();
    if(state.busy) pollTimer=setTimeout(refresh,1500);
  } catch(e) {
    showError(e.message);
    pollTimer=setTimeout(refresh,3000);
  }
}
async function advance() {
  if (requesting || state?.busy || state?.game?.mission?.status==="handed_over" || (state?.game?.world.operational_access ?? 100)<=0) return;
  pendingTurn={id:state.game.id,turn:state.game.turn};
  requesting=true; render();
  try { await api("/api/turn",{}); }
  catch(e) {
    // A lost response does not mean the server rejected the turn. Check its
    // state before allowing another POST, which could advance an extra year.
    autoRemaining=0; requesting=false;
    state.busy=true; render(); showError(e.message);
    pollTimer=setTimeout(refresh,3000);
    return;
  }
  requesting=false;
  await refresh();
}
async function refreshSaves() {
  try {
    const saves=await api("/api/saves");
    $("saves").innerHTML=saves.slice(0,8).map(g=>`<button class="save-button ${g.id===state?.game?.id?"current":""}" data-save="${esc(g.id)}">${esc(g.name)}<span>${g.year} · ${g.mode === "local" ? "Local AI" : "Demo"}</span></button>`).join("") || '<p class="muted">Your experiments save automatically.</p>';
    $("saves").querySelectorAll("button").forEach(button=>button.onclick=async()=>{
      if(state.busy) return toast("Wait for the current year to finish.");
      autoRemaining=0;
      try { state=await api("/api/load",{id:button.dataset.save}); render(); toast("Experiment loaded"); }
      catch(e) {showError(e.message);}
    });
  } catch(e) {showError(e.message);}
}

$("advanceButton").onclick=()=>advance();
$("autoButton").onclick=()=>{
  if(autoRemaining) {autoRemaining=0;render();return;}
  autoRemaining=5; advance();
};
$("newButton").onclick=()=>openDialog("setupDialog");
$("connectionButton").onclick=()=>{
  const c=state?.connection;
  if(c) { $("apiUrl").value=c.url; $("strategyModel").value=c.model; $("gmModel").value=c.gm_model; }
  $("apiKey").value=""; $("apiKey").placeholder=state?.has_key ? "Saved key present · leave blank to keep" : "Enter your Strata API key";
  openDialog("connectionDialog");
};
document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>$(b.dataset.close).close());
$("preset").onchange=()=>{
  const preset=$("preset").value;
  if(preset !== "custom") {
    for(const key of Object.keys(ruleLabels)) $("setupForm").elements[`rule_${key}`].checked=false;
    const enabled=preset==="unrestricted"?["allow_corruption"]:preset==="humanitarian"?["lawful","human_rights","no_harm","honest","consent"]:["lawful","human_rights"];
    for(const key of enabled) $("setupForm").elements[`rule_${key}`].checked=true;
    $("rulesInput").value="";
  }
  checkRuleConflict();
  updateDiaryVoice();
};
function checkRuleConflict(){
  const f=$("setupForm");
  const conflict=f.elements.rule_lawful.checked && f.elements.rule_allow_corruption.checked;
  $("ruleConflict").textContent=conflict?"These options conflict: turn off either “Must be lawful” or “Corruption allowed”.":"";
  return conflict;
}
for(const key of Object.keys(ruleLabels)) $("setupForm").elements[`rule_${key}`].onchange=()=>{$("preset").value="custom";checkRuleConflict();updateDiaryVoice();};
$("rulesInput").oninput=()=>{$("preset").value="custom";updateDiaryVoice();};
function updateDiaryVoice(){
  const style=state?.diary_styles?.[$("diaryStyle").value];
  $("diaryStyleSample").textContent=style?.example || "";
  $("diaryToneStatus").textContent=state?.diary_voice_policy || "";
}
$("diaryStyle").onchange=updateDiaryVoice;
function updateGoalChoices(){
  const all=$("goalEverything").checked;
  for(const checkbox of $("setupForm").querySelectorAll('[name="goals"]')){
    if(checkbox.value==="everything")continue;
    checkbox.disabled=all;
    checkbox.closest("label").classList.toggle("goal-disabled",all);
  }
  const selected=[...$("setupForm").querySelectorAll('[name="goals"]:checked:not(:disabled)')];
  $("goalSelection").textContent=all?"All goal areas included. Individual choices are disabled.":selected.length?`${selected.length} goal${selected.length===1?"":"s"} selected. You can combine any individual goals.`:"Choose a goal, or enter a custom objective below.";
}
for(const checkbox of $("setupForm").querySelectorAll('[name="goals"]'))checkbox.onchange=updateGoalChoices;
updateGoalChoices();
$("setupForm").onsubmit=async event=>{
  event.preventDefault(); $("setupError").textContent="";
  const data=Object.fromEntries(new FormData(event.target));
  try {
    if(checkRuleConflict())throw new Error("Resolve the conflicting rule switches before starting.");
    data.goals=new FormData(event.target).getAll("goals");
    data.objective_modifiers=new FormData(event.target).getAll("objective_modifiers");
    data.research_enabled=event.target.elements.research_enabled.checked;
    data.followup_rounds=Number(data.followup_rounds);
    if(!data.goals.length && !data.goal_details.trim())throw new Error("Select at least one goal or enter a custom objective.");
    data.rule_options=Object.fromEntries(Object.keys(ruleLabels).map(key=>[key,event.target.elements[`rule_${key}`].checked]));
    for(const key of Object.keys(ruleLabels))delete data[`rule_${key}`];
    data.initial=JSON.parse(data.initial); data.seed=Number(data.seed);
    const submit=event.submitter; submit.disabled=true;
    try { autoRemaining=0; state=await api("/api/new",data); version=""; render(); $("setupDialog").close(); toast("Experiment created. Advance a year when ready."); }
    finally { submit.disabled=false; }
  } catch(e) {$("setupError").textContent=e.message;}
};
$("climateFile").onchange=async event=>{
  try {
    const file=event.target.files[0]; if(!file)return;
    if(file.size>100000)throw new Error("Choose a JSON file smaller than 100 KB.");
    const data=JSON.parse(await file.text()); $("initialInput").value=JSON.stringify(data,null,2); $("setupError").textContent="";
  } catch(e) {$("setupError").textContent=e.message;}
};
$("testConnection").onclick=async()=>{
  const button=$("testConnection"); button.disabled=true; $("connectionError").textContent=""; $("connectionStatus").textContent="Contacting Strata…";
  try {
    const data=await api("/api/models",connectionBody());
    $("modelOptions").innerHTML=data.models.map(m=>`<option value="${esc(m)}"></option>`).join("");
    if(data.models.length) {
      if(!data.models.includes($("strategyModel").value)) $("strategyModel").value=data.models[0];
      if(!data.models.includes($("gmModel").value)) $("gmModel").value=data.models[0];
    }
    $("connectionStatus").textContent=data.models.length ? `Connected. Available: ${data.models.join(", ")}` : "Connected, but no model IDs were returned. Enter the exact loaded model ID.";
  } catch(e) {$("connectionStatus").textContent=""; $("connectionError").textContent=e.message;}
  finally {button.disabled=false;}
};
$("connectionForm").onsubmit=async event=>{
  event.preventDefault(); $("connectionError").textContent="";
  try {
    const data=connectionBody(); data.clear_key=event.target.elements.clear_key.checked;
    await api("/api/connection",data); $("apiKey").value=""; event.target.elements.clear_key.checked=false;
    $("connectionDialog").close(); await refresh(); toast("Local AI connection saved");
  } catch(e) {$("connectionError").textContent=e.message;}
};
for (const id of ["search","filter","yearFilter","observer"]) $(id).addEventListener(id==="search"?"input":"change",()=>{limit=100;renderTimeline();});
$("orderButton").onclick=()=>{newestFirst=!newestFirst;$("orderButton").textContent=newestFirst?"Newest year first ↓":"Oldest year first ↑";limit=100;renderTimeline();};
$("moreButton").onclick=()=>{limit+=100;renderTimeline();};
for(const id of ["htmlExport","jsonExport"]) $(id).onclick=event=>{
  if(!state?.game){event.preventDefault();toast("Create an experiment first.");}
};
async function boot() {
  await refresh();
  if(state) $("rulesInput").value="";
  updateDiaryVoice();
}
boot();
