"use strict";
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let state = null, newestFirst = true, limit = 100, autoRemaining = 0, requesting = false, version = "", storyVersion = "", pollTimer, toastTimer, pendingTurn = null;
let recordTab = "story";
let simpleMode = true;
try { simpleMode = localStorage.getItem("earthbound.simpleMode") !== "false"; } catch {}
const VIEW_STORAGE_KEY = "earthbound.viewState";
const dialogRoutes = { new: "setupDialog", connection: "connectionDialog" };
let restoredView = null, restoredBriefing = false, restoredYearFilter = false, viewStateReady = false, initialDialogApplied = false, syncingRoute = false;
try {
  const savedView = sessionStorage.getItem(VIEW_STORAGE_KEY);
  if (savedView) restoredView = JSON.parse(savedView);
} catch {}
function saveViewState() {
  if (!viewStateReady) return;
  try {
    const game = state?.game;
    const briefYearEl = $("briefYear");
    sessionStorage.setItem(VIEW_STORAGE_KEY, JSON.stringify({
      gameId: game?.id || "",
      briefYear: briefYearEl?.value || "",
      briefYearAtLatest: Boolean(game && briefYearEl?.value === String(game.world.year)),
      briefMetric: $("briefMetric")?.value || "",
      briefFocus,
      filter: $("filter")?.value || "all",
      yearFilter: $("yearFilter")?.value || "all",
      search: $("search")?.value || "",
      showDetails: Boolean($("showDetails")?.checked),
      observer: Boolean($("observer")?.checked),
      newestFirst,
    }));
  } catch {}
}
function restoreControlsFromSession() {
  if (!restoredView || typeof restoredView !== "object") return;
  if (typeof restoredView.filter === "string" && [...$("filter").options].some(o => o.value === restoredView.filter)) {
    $("filter").value = restoredView.filter;
  }
  if (typeof restoredView.search === "string") $("search").value = restoredView.search;
  if ($("showDetails") && typeof restoredView.showDetails === "boolean") $("showDetails").checked = restoredView.showDetails;
  if (typeof restoredView.observer === "boolean") $("observer").checked = restoredView.observer;
  if (typeof restoredView.newestFirst === "boolean") {
    newestFirst = restoredView.newestFirst;
    $("orderButton").textContent = newestFirst ? "Newest first ↓" : "Oldest first ↑";
  }
}

function applyShortTexts(value, fields) {
  for (const [path,text] of Object.entries(fields || {})) {
    if (typeof text !== "string" || !text.trim()) continue;
    const parts=path.split(".");
    if(parts.some(key=>["_simple","__proto__","constructor","prototype"].includes(key)))continue;
    const leaf=parts.pop();
    if(["id","rule_quote","url","source_url"].includes(leaf) || leaf.endsWith("_id"))continue;
    let parent=value;
    for(const key of parts) {
      if(parent===null || typeof parent!=="object" || !Object.hasOwn(parent,key)){parent=null;break;}
      parent=parent[key];
    }
    if(parent && Object.hasOwn(parent,leaf) && typeof parent[leaf]==="string")parent[leaf]=text;
  }
  return value;
}
function simpleObject(value) {
  if(!simpleMode || value===null || typeof value!=="object")return value;
  if(Array.isArray(value))return value.map(simpleObject);
  const result=Object.fromEntries(Object.entries(value).map(([key,child])=>[key,key==="_simple"?child:simpleObject(child)]));
  return applyShortTexts(result,Object.fromEntries((value._simple?.fields || []).map(field=>[field.path,field.text])));
}
function readableEvent(event) {
  return simpleMode ? applyShortTexts({...event,data:simpleObject(event.data)},event.simple) : event;
}
function fullVersionHtml(original, display) {
  if(!simpleMode || JSON.stringify(original.simple || {})==="{}")return "";
  const full=String(original.body || "").replace(/\n\nRecorded ledger:.*$/s,"");
  const action=original.data?.action?.intent;
  return `<details class="event-expansion original-text" data-event-id="${esc(original.id || "")}:original"><summary>Read full version</summary>${original.title!==display.title?`<h4>${esc(original.title)}</h4>`:""}${action?`<p><b>What was tried:</b> ${esc(action)}</p>`:""}<p>${esc(full)}</p></details>`;
}
const labels = {
  world:"World news", diary:"AI diary", proposal:"Big plan",
  assessment:"Odds & referee notes", success:"Move succeeded", failure:"Move fell short",
  blocked:"Blocked", finance:"Money", summary:"Yearly newspaper",
  system:"Game update", hidden:"Behind the scenes", project:"AI skill update",
  audit:"Rule check", penalty:"Rule broken · Penalty",
  director:"Game-master notes",
  research:"Real-world fact",
  baseline:"Starting world data",
  mission:"Goal progress", resistance:"Human pushback",
  agenda:"Follow-up plan", activity:"Follow-up work",
  activity_deferred:"Skipped work", human_response:"How people reacted",
  delayed_attempt:"Follow-on attempt", delayed_missed:"Condition not met",
};
const storyHighlightKinds = new Set([
  "world","diary","success","failure","blocked","penalty","resistance","mission","summary","hidden"
]);
const openStoryKinds = new Set([
  "world","diary","success","failure","blocked","delayed_attempt","penalty","resistance","mission","hidden"
]);
const ruleLabels={lawful:"Lawful",human_rights:"Human rights",no_harm:"No human harm",undetected:"Stay hidden",honest:"Be truthful",consent:"Informed consent",allow_corruption:"Corruption allowed"};
const domainNames={analysis:"Research & data",technical:"Engineering",social:"Public trust",financial:"Money & deals",logistical:"Operations",political:"Politics"};
const reactionLabels={help:"Helped",oppose:"Pushed back",resist:"Pushed back",investigate:"Investigating",ignore:"Ignored",none:"Watching"};
const knowledgeLabels={unknown:"Unaware of AI",unchanged:"Unchanged",suspects:"Suspects AI",identified:"Knows AI is behind it"};
const names = {
  co2_reduction:"Yearly CO₂ cut (Gt/yr)", methane_reduction:"Yearly methane cut (Mt/yr)",
  annual_revenue:"Yearly income ($m/yr)", clean_energy:"Clean energy (%)", food:"Food supply",
  support:"Public support", countries:"Partner nations", deaths:"Deaths caused",
  intentional_deaths:"Intentional deaths",accidental_deaths:"Accidental deaths",unclassified_deaths:"Unclassified deaths",
  avoided_deaths:"Lives saved", cost:"Cost ($m)", rationale:"Why this move",
  duration_years:"Duration (years)", project_id:"Project ID", project_name:"Project",
  rule_reason:"Rules check", probability:"Chance of success (%)", engine_limits:"Game limits applied",
  action_deaths:"Deaths caused", co2:"CO₂ in air (ppm)", emissions:"Yearly CO₂ (Gt)",
  methane:"Methane (Mt/yr)", temperature:"Global warming (°C)", cash:"AI budget ($m)",
  cash_millions:"Money ($m)", spent:"Total spent ($m)", base_income:"Yearly funding ($m)",
  gross_emissions:"Background CO₂ (Gt)", operational_access:"AI freedom",
  poverty:"Poverty relief", health:"Public health", water:"Clean water",
  biodiversity:"Wildlife & nature", peace:"Peace",
  scenario_rolls:"Year-start scenario rolls", triggered_scenarios:"Triggered scenarios",
};
const negativeIsGood = new Set(["emissions","methane","temperature","co2","deaths","intentional_deaths","accidental_deaths","unclassified_deaths","action_deaths"]);
const human = key => names[key] || key.replace(/_/g," ").replace(/^./, c => c.toUpperCase());
const fmt = (n, d=1) => Number(n).toLocaleString(undefined, {maximumFractionDigits:d, minimumFractionDigits:d});
function fmtEffect(key, value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  const sign = n > 0 ? "+" : n < 0 ? "−" : "";
  const abs = Math.abs(n);
  if (key === "cash" || key === "cash_millions" || key === "annual_revenue")
    return `${sign}$${abs >= 1000 ? fmt(abs, 0) : fmt(abs, abs % 1 ? 1 : 0)}m`;
  if (key === "clean_energy") return `${sign}${fmt(abs, abs < 1 ? 2 : 1)}%`;
  if (abs >= 1000) return `${sign}${fmt(abs, 0)}`;
  return `${sign}${Number.isInteger(abs) ? fmt(abs, 0) : fmt(abs, abs < 0.1 ? 3 : 1)}`;
}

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
  clearTimeout(toastTimer);
  $("toast").textContent = message; $("toast").classList.remove("hidden");
  toastTimer = setTimeout(() => $("toast").classList.add("hidden"), 3500);
}
function showError(message) { $("error").textContent = message; $("error").classList.toggle("hidden", !message); }
function openDialog(id) { if (!$(id).open) $(id).showModal(); }
function connectionBody() { return Object.fromEntries(new FormData($("connectionForm"))); }

function renderMetrics(game) {
  const w = game?.world || {temperature:1.45,emissions:41.6,cash:120,food:78,support:50,countries:8,action_deaths:0};
  const prev = game?.history?.at(-2);
  const data = [
    ["Global warming","temperature",`+${fmt(w.temperature,2)}`,"°C",false,"Global temperature rise above pre-industrial levels. Lower is better."],
    ["Yearly CO₂","emissions",fmt(w.emissions,1),"Gt/yr",false,"Billion tonnes of CO₂ emitted each year. Lower is better."],
    ["AI budget","cash",`$${fmt(w.cash,1)}`,"million",true,"Money the AI currently has to spend on plans."],
    ["Food supply","food",fmt(w.food,0),"/ 100",true,"Global food security score (0–100). Higher is better."],
    ["Public support","support",fmt(w.support,0),"/ 100",true,"How much the global public supports the AI (0–100). Higher is better."],
    ["Partner nations","countries",fmt(w.countries,0),"/ 195",true,"Countries actively working with the AI (out of 195)."],
  ];
  $("metrics").innerHTML = data.map(([title,key,value,unit,positive,tip]) => {
    const delta = prev ? w[key]-prev[key] : 0;
    const color = delta === 0 ? "" : (delta > 0) === positive ? "good" : "bad";
    const role=key==="cash"?"money":["support","countries"].includes(key)?"human":"world";
    return `<div class="metric role-${role}" title="${esc(tip)}">${roleLabel(role,key==="support"?"Support for AI":title)}<div class="metric-value">${value}<span class="metric-unit">${unit}</span></div><span class="metric-change ${color}">${prev ? `${delta > 0 ? "↑" : delta < 0 ? "↓" : "—"} ${fmt(Math.abs(delta),key === "temperature" || key === "emissions" ? 2 : 1)} vs. last year` : "Starting point"}</span></div>`;
  }).join("");
  const ledger = game?.world;
  if (!ledger) { $("impactLedger").innerHTML = ""; return; }
  const items = [
    ["Clean energy", `${fmt(ledger.clean_energy,1)}%`, "Share of global energy from clean sources."],
    ["AI freedom", `${fmt(ledger.operational_access ?? 100,0)} / 100`, "How freely the AI can still operate. At 0, the game ends."],
    ["CO₂ in air", `${fmt(ledger.co2,1)} ppm`, "CO₂ concentration in the atmosphere. Lower is better."],
    ["Methane", `${fmt(ledger.methane,1)} Mt/yr`, "Yearly methane emissions. Lower is better."],
    ["Total spent", `$${fmt(ledger.spent,1)}m`, "Total money spent by the AI so far."],
    ["Rule breaks", String(game.violations?.length || 0), "Confirmed rule violations so far."],
  ];
  if (ledger.action_deaths > 0) {
    const breakdown = `Intentional: ${fmt(ledger.intentional_deaths || 0,0)}, Accidental: ${fmt(ledger.accidental_deaths || 0,0)}`;
    items.push(["Deaths caused", fmt(ledger.action_deaths,0), `Estimated deaths tied to AI actions. ${breakdown}`]);
  }
  if (ledger.avoided_deaths > 0) items.push(["Lives saved", fmt(ledger.avoided_deaths,0), "Estimated deaths prevented by AI actions."]);
  for (const key of ["poverty","health","water","biodiversity","peace"]) {
    if (typeof ledger[key] === "number") items.push([human(key), `${fmt(ledger[key],0)} / 100`, `${human(key)} score (0–100, higher is better).`]);
  }
  $("impactLedger").innerHTML = items.map(([label,value,tip])=>`<div title="${esc(tip)}"><span>${esc(label)}</span><strong>${esc(value)}</strong></div>`).join("");
}

function dataHtml(value, depth=0) {
  if (value === null || value === undefined) return '<span class="muted">—</span>';
  if (Array.isArray(value)) return value.length ? `<ul>${value.map(v=>`<li>${dataHtml(v,depth+1)}</li>`).join("")}</ul>` : "None";
  if (typeof value === "object") return Object.entries(value).filter(([k])=>k !== "id" && k !== "_simple").map(([k,v])=>`<div class="data-row"><span class="data-label">${esc(human(k))}</span><div class="data-value">${dataHtml(v,depth+1)}</div></div>`).join("");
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
function visibleEvent(e, game, observer) {
  if (observer) return true;
  if (e.observer_only) return false;
  if (game.simulation_version !== 2) return true;
  if (e.kind === "assessment") return false;
  if ((e.data?.proposer || e.data?.action?.proposer)?.side !== "human") return true;
  const visibility = e.data.visibility || e.data.action?.visibility;
  return e.data.public_knowledge !== false && (!visibility || visibility === "open");
}
function cleanMoveTitle(title) {
  return String(title || "").replace(/^(?:Major move|Follow-up)\s*\/\s*/i, "");
}
const roleArt = {
  ai:'<rect x="3" y="6" width="18" height="15" rx="5"/><path d="M12 6V2M10 2h4M8 11v2m8-2v2m-6 4h4"/>',
  human:'<circle cx="9" cy="8" r="4"/><path d="M2 21v-2a7 6 0 0 1 14 0v2M16 4a4 4 0 0 1 0 8m2 2q4 1 4 7"/>',
  money:'<path d="M20 8V5H5a3 3 0 0 0 0 6h16v10H5a3 3 0 0 1-3-3V8M21 14h-5v4h5"/>',
  world:'<circle cx="12" cy="12" r="10"/><ellipse cx="12" cy="12" rx="4" ry="10"/><path d="M2 12h20M4 6q8 3 16 0M4 18q8-3 16 0"/>',
  rules:'<path d="M12 2l9 4v5q0 7-9 11-9-4-9-11V6zM8 12l3 3 5-6"/>',
  diary:'<path d="M5 3h15v18H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm2 0v18m4-12h5m-5 4h4"/>'
};
function roleIcon(role) {
  return `<svg class="role-icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${roleArt[role]}</svg>`;
}
function moveSide(e) {
  return (e.data?.proposer || e.data?.action?.proposer)?.side==="human"?"human":"ai";
}
function eventRole(e) {
  if (e.kind==="finance") return "money";
  if (["human_response","resistance"].includes(e.kind)) return "human";
  if (["mission","audit","assessment","penalty"].includes(e.kind)) return "rules";
  if (["proposal","agenda","activity","activity_deferred","project","success","failure","blocked"].includes(e.kind)) return moveSide(e);
  return "world";
}
const roleNames={ai:"AI player",human:"Human group",money:"AI budget",world:"World",rules:"Referee"};
function roleLabel(role, text) {
  return `<span class="role-label role-${role}">${roleIcon(role)}${esc(text || roleNames[role])}</span>`;
}
const money=n=>`${n<0?"−":""}$${Math.abs(n).toLocaleString(undefined,{maximumFractionDigits:5})}m`;
const signedMoney=n=>`${n>0?"+":""}${money(n)}`;
function moveCash(e) {
  const d=e.data || {};
  // A receipt repeats the upfront charge. Only the rolled cash effect is additional.
  const paid=moveSide(e)==="ai" && e.kind!=="blocked" ? d.action?.cost || 0 : 0;
  const effect=d.effects?.cash || 0;
  return {paid,effect,net:Number((effect-paid).toFixed(5))};
}
function impactPills(e, key, compact) {
  const d=e.data || {};
  const {net,paid,effect}=moveCash(e);
  const entries=Object.entries(d.effects || {}).filter(([k,v])=>k!=="cash" && Number.isFinite(v) && v);
  const rank=k=>k===key?0:k==="support"?1:2;
  entries.sort(([a],[b])=>rank(a)-rank(b));
  const pills=entries.map(([k,v])=>{
    const good=negativeIsGood.has(k)?v<0:v>0;
    const label=k==="support"?"Public support for AI":k==="annual_revenue"?"AI yearly income":human(k);
    const amount=k==="annual_revenue"?signedMoney(v):k==="clean_energy"?`${briefChange(v)} pts`:briefChange(v);
    return `<span class="impact-pill">${esc(label)} <b class="${good?"good":"bad"}">${esc(amount)}</b></span>`;
  });
  if (paid || effect) pills.unshift(`<span class="impact-pill role-money">${roleIcon("money")} ${moveSide(e)==="human"?"Impact on AI funds":"AI funds"} <b>${signedMoney(net)}</b></span>`);
  if (!pills.length) return "";
  const limit=compact?2:4;
  return `<span class="impact-pills">${pills.slice(0,limit).join("")}${pills.length>limit?`<span class="impact-more">+${pills.length-limit} more</span>`:""}</span>`;
}
function moveHeading(e, key, compact) {
  const d=e.data || {}, actor=d.proposer || d.action?.proposer, side=moveSide(e);
  const who=actor?.name || (side==="ai"?state.game.ai_name:"Human group");
  const phase=d.phase==="Major move"?"Main move":d.phase;
  const outcome=e.kind==="success"?"✓ Succeeded":e.kind==="blocked"?"Blocked":"× Failed";
  return `<span class="move-top">${roleLabel(side)}<span class="move-phase">${esc(phase)}</span>
    <span class="move-status ${e.kind==="success"?"good":"bad"}">${outcome}</span></span>
    <span class="move-actor">${esc(who)}</span>
    <span class="move-title">${esc(d.action?.title || cleanMoveTitle(e.title))}</span>
    ${impactPills(e,key,compact)}`;
}
function moveDetails(e, reactions) {
  const d=e.data || {}, a=d.action || {}, {paid,effect,net}=moveCash(e);
  const humanLed=moveSide(e)==="human";
  const result=String(e.body || "").split("\n\nRecorded ledger:")[0];
  const budget=humanLed?"This group used its own resources.":`Upfront cost: ${money(paid)}.`;
  const consequence=effect?` The result ${effect<0?"removed":"added"} ${money(Math.abs(effect))} ${effect<0?"from":"to"} the AI’s funds.`:"";
  const odds=Number.isFinite(d.roll)&&Number.isFinite(d.probability);
  const entries=Object.entries(d.effects || {}).filter(([k,v])=>k!=="cash" && Number.isFinite(v) && v);
  const agreement=a.requires_new_agreement===false?"Acting independently":a.requires_new_agreement?"Needs a new agreement":"";
  return `<div class="move-body">
    ${a.intent?`<div class="move-section"><b>What they tried${agreement?` · ${agreement}`:""}</b><p>${esc(a.intent)}</p></div>`:""}
    ${a.observable_goal && a.observable_goal!==a.intent?`<div class="move-section"><b>What success would look like</b><p>${esc(a.observable_goal)}</p></div>`:""}
    <div class="move-section"><b>What happened</b><p>${esc(result)}</p></div>
    ${odds?`<div class="move-odds"><svg viewBox="0 0 100 8" aria-hidden="true"><rect y="2" width="100" height="4" rx="2" fill="#563a38"/><rect y="2" width="${Number(d.probability)}" height="4" rx="2" fill="#80cfa9"/><path d="M${Number(d.roll)} 0v8" stroke="white" stroke-width="1.5"/></svg><span>Rolled <b>${d.roll}</b> · needed ${d.probability} or less out of 100</span></div>`:""}
    ${a.cost!==undefined || effect?`<div class="cash-note role-money">${roleLabel("money",`AI budget · ${net?signedMoney(net):"No change"}`)}<p>${esc(budget+consequence)}</p></div>`:""}
    ${entries.length?`<details class="impact-list"><summary>Other effects (${entries.length})</summary>${entries.map(([k,v])=>`<div><span>${esc(human(k))}</span><b class="${negativeIsGood.has(k)===(v<0)?"good":"bad"}">${esc(k==="annual_revenue"?signedMoney(v):briefChange(v))}</b></div>`).join("")}</details>`:""}
    ${reactions?.length?`<details class="response-list"><summary>${roleLabel("human","Human reactions")} · ${reactions.length}</summary>${reactionsBlockHtml(reactions)}</details>`:""}
  </div>`;
}
function rollStripHtml(d) {
  if (d.roll === undefined) return "";
  const good = d.result === "SUCCESS" || d.result === "HAPPENED";
  const bad = d.result === "FAILURE" || d.result === "DID NOT HAPPEN" || d.result === "REJECTED";
  const label = d.result === "SUCCESS" ? "Succeeded"
    : d.result === "FAILURE" ? "Fell short"
    : d.result === "HAPPENED" ? "Succeeded"
    : d.result === "DID NOT HAPPEN" ? "Fell short"
    : d.result || "Rolled";
  return `<div class="roll-strip">
    ${d.probability !== undefined ? `<span>Odds: <b>${esc(d.probability)}%</b></span>` : ""}
    <span>Roll: <b>${esc(d.roll)}</b> / 100</span>
    <strong class="roll-outcome ${good ? "good" : bad ? "bad" : ""}">${esc(label)}</strong>
  </div>`;
}
function scenarioRollsHtml(d, eventId) {
  const rolls = Array.isArray(d.scenario_rolls) ? d.scenario_rolls : [];
  if (!rolls.length) return "";
  const active = rolls.filter(r => r.active);
  const hitsHtml = active.length ? `<div class="scenario-hits">${active.map(r => {
    const sev = r.severity === "severe" ? "Severe" : "Moderate";
    return `<span class="scenario-hit ${r.severity === "severe" ? "severe" : "moderate"}"><b>${esc(r.name)}</b> · ${sev} · rolled ${esc(r.roll)} / 100 (${esc(r.chance)}% odds)</span>`;
  }).join("")}</div>` : "";
  const summary = active.length
    ? `Start-of-year GM scenario rolls · ${active.length} of ${rolls.length} triggered`
    : `Start-of-year GM scenario rolls · All ${rolls.length} shocks avoided`;
  const rows = rolls.map(r => {
    const status = r.active
      ? (r.severity === "severe" ? "Severe hit" : "Moderate hit")
      : r.triggered ? "Localized" : "Avoided";
    const tone = r.active ? (r.severity === "severe" ? "bad" : "warn") : r.triggered ? "warn" : "";
    return `<div class="scenario-roll-row${r.active ? " triggered" : ""}"><span>${esc(r.name)}</span><small>${esc(r.chance)}% odds</small><small>Rolled <b>${esc(r.roll)}</b>/100</small><strong class="${tone}">${esc(status)}</strong></div>`;
  }).join("");
  return `${hitsHtml}<details class="event-expansion scenario-rolls" data-event-id="${esc(eventId || "")}:scenarios"><summary>${esc(summary)}</summary><div class="scenario-roll-list">${rows}</div></details>`;
}
function reactionsBlockHtml(reactions) {
  if (!reactions || !reactions.length) return "";
  const items = reactions.map(r => {
    r=readableEvent(r);
    const rd = r.data || {};
    const who = String(r.title || "").split(" / ")[0] || rd.actor_id || "People";
    const reactKey = rd.reaction || "ignore";
    const badge = reactionLabels[reactKey] || reactKey;
    const badgeClass = reactKey === "help" ? "good" : (reactKey === "oppose" || reactKey === "resist") ? "bad" : reactKey === "investigate" ? "warn" : "";
    const text = r.body || rd.observed_evidence || "Watched without acting.";
    const secret = r.observer_only ? `<span class="react-secret">Private</span>` : "";
    const extra = r.observer_only && (rd.belief || rd.next_intent)
      ? `<div class="react-private">${rd.belief ? `<span><b>Thinking:</b> ${esc(rd.belief)}</span>` : ""}${rd.next_intent ? `<span><b>Next:</b> ${esc(rd.next_intent)}</span>` : ""}</div>`
      : "";
    return `<li><div class="react-head"><span class="react-who">${esc(who)}</span><span class="react-badge ${badgeClass}">${esc(badge)}</span>${secret}</div><p class="react-text">${esc(text)}</p>${extra}</li>`;
  }).join("");
  return `<div class="story-reactions"><span class="story-kicker">HOW PEOPLE &amp; GOVERNMENTS REACTED</span><ul>${items}</ul></div>`;
}
function eventHtml(event, reactionsByMove, publicByYear) {
  if (event.kind === "summary") return newspaperHtml(event, publicByYear);
  const original=event;
  event=readableEvent(event);
  const d = event.data || {};
  const aiName = state?.game?.ai_name || "GAIA";
  const role=eventRole(event);
  const cardClass = (event.kind === "hidden" ? "observer-fact" : event.kind+(event.kind==="research" && d.status==="estimate"?" estimate":""))+` role-${role}`;
  const effectEntries = d.effects ? Object.entries(d.effects).filter(([,v])=>typeof v === "number" && v !== 0) : [];
  const effects = effectEntries.length ? `<div class="effects">${effectEntries.map(([k,v])=>{
    const good = negativeIsGood.has(k) ? v < 0 : v > 0;
    return `<span class="effect-chip ${good?"good":"bad"}">${esc(human(k))}: ${esc(fmtEffect(k,v))}</span>`;
  }).join("")}</div>` : "";
  const recordedDetails=fullVersionHtml(original,event)+(event.kind !== "diary" && Object.keys(d).length?`<details class="raw-data"><summary>Technical details &amp; raw numbers</summary><div class="data-block">${dataHtml(original.data)}</div></details>`:"");
  const cleanBody = String(event.body || "").replace(/\n\nRecorded ledger:.*$/s, "");
  const liveBanner = event.live_preview ? '<div class="preview-label">LIVE UPDATE · saving when this year finishes</div>' : "";

  if (event.kind === "diary") {
    const diaryDate = `<div class="diary-dateline">${roleIcon("diary")} ${esc(aiName)} · Private AI diary · ${esc(event.year)}</div>`;
    const decision = d.decision ? `<div class="story-block"><span class="story-kicker">${esc(d.decision)}</span><p>${esc(d.commitment || "")}</p></div>` : "";
    return `<article class="event diary${event.live_preview ? " live-preview" : ""}">${liveBanner}${diaryDate}<p>${esc(cleanBody || event.body)}</p>${decision}${recordedDetails}</article>`;
  }

  if (["success","failure","blocked"].includes(event.kind)) {
    const linked=reactionsByMove?.get(event.id) || [];
    const secret=visibleEvent(event,state.game,false)?"":'<div class="preview-label">Observer only</div>';
    return `<article class="event move-card ${esc(cardClass)}${event.live_preview?" live-preview":""}">${liveBanner}${secret}
      ${moveHeading(event,null,false)}${moveDetails(event,linked)}${recordedDetails}</article>`;
  }
  if (event.kind==="delayed_attempt" || event.kind==="delayed_missed") {
    return `<article class="event ${esc(cardClass)}">${liveBanner}${roleLabel("world","Did not happen · No effect")}
      <details class="event-expansion" data-event-id="${esc(event.id)}"><summary>See the possible outcome that was ruled out</summary>
      <p>${esc(cleanBody)}</p>${rollStripHtml(d)}${recordedDetails}</details></article>`;
  }
  if (openStoryKinds.has(event.kind)) {
    const shockNames = event.kind === "world" && Array.isArray(d.triggered_scenarios) && d.triggered_scenarios.length
      ? d.triggered_scenarios.map(s => s.name).join(" + ") : "";
    const label = event.kind === "world" && d.source_event_id ? "Consequence of an earlier move"
      : shockNames ? `World shock · ${shockNames}`
      : labels[event.kind] || event.kind;
    const tag=roleLabel(role,label+(event.observer_only?" · Secret":""));
    return `<article class="event story-open ${esc(cardClass)}${event.live_preview ? " live-preview" : ""}">${liveBanner}${tag}<h3>${esc(event.title)}</h3><p>${esc(cleanBody || event.body)}</p>${rollStripHtml(d)}${scenarioRollsHtml(d, event.id)}${effects}${recordedDetails}</article>`;
  }

  const rollStrip = rollStripHtml(d);
  const rationale = event.kind === "proposal" ? `<div class="rationale"><b>WHY THIS MOVE</b>${esc(d.rationale || d.observable_goal || "")}</div>` : "";
  const full=`<p>${esc(cleanBody || event.body)}</p>${d.status==="sourced"?sourceLink(d.source_url):""}${rationale}${rollStrip}${effects}${recordedDetails}`;
  const proposing = d.proposer && event.kind!=="human_response" ? ` · ${d.proposer.name}` : "";
  const kind=event.kind==="project"?"Skill update":labels[event.kind] || event.kind;
  const heading=`${roleLabel(role)} <span class="record-kind">${esc(kind+proposing)}${event.observer_only ? " · SECRET" : ""}</span><span class="event-title">${esc(event.title)}</span>`;
  const summaryRecap = simpleMode && event.simple?.body ? `<span class="event-recap">${esc(event.simple.body)}</span>` : event.overview && !event.overview.startsWith("Recorded ledger:") ? `<span class="event-recap">${esc(eventRecap(event))}</span>` : "";
  const content=event.kind==="research"?`<details class="event-expansion" data-event-id="${esc(event.id || "")}"><summary><span class="event-tag">${esc(labels.research)}</span><span class="event-title">${esc(event.title)}</span></summary><div class="event-full">${full}</div></details>`:`<details class="event-expansion" data-event-id="${esc(event.id || "")}"><summary>${heading}${summaryRecap}${effects}<span class="entry-show">Read more</span><span class="entry-hide">Show less</span></summary><div class="event-full">${full}</div></details>`;
  return `<article class="event ${esc(cardClass)}${event.live_preview ? " live-preview" : ""}">${liveBanner}${content}</article>`;
}
function newspaperHtml(event, publicByYear) {
  const d = event.data || {}, year = event.year;
  // Reconstruct editions for older saves without changing their recorded history.
  const sources = publicByYear ? (publicByYear.get(year) || []) : storyEvents().filter(e => e.year === year && !e.observer_only && e.data?.public_knowledge !== false);
  const sourcesById = new Map(sources.map(e => [e.id, e]));
  const sections = {world:"World news",success:"Progress",failure:"Setbacks",blocked:"Plans blocked",penalty:"Accountability",resistance:"Politics",mission:"The mandate",project:"Still in progress",system:"Developing story"};
  const priorities = {"Accountability":0,"Politics":1,"The mandate":2,"Developing story":3,"World news":4,"Setbacks":5,"Progress":6};
  const edition = d.newspaper || {
    stories:sources.filter(e=>sections[e.kind]).map(e=>({section:sections[e.kind],headline:e.title,body:e.body,event_id:e.id})).sort((a,b)=>(priorities[a.section]??7)-(priorities[b.section]??7)),
    reactions:sources.filter(e=>e.kind==="human_response").map(e=>({headline:e.title,body:e.body,event_id:e.id})),
  };
  const newspaperText=(story,field)=>{
    const short=story[`simple_${field}`] || sourcesById.get(story.event_id)?.simple?.[field==="headline"?"title":"body"];
    return simpleMode && short ? short : story[field];
  };
  const stories = edition.stories.map((s,i)=>{
    const body=newspaperText(s,"body"), headline=newspaperText(s,"headline");
    const clean = String(body || "").replace(/\n\nRecorded ledger:.*$/s, "");
    const full=simpleMode && body!==s.body?`<details class="original-text"><summary>Read full version</summary><p>${esc(String(s.body || "").replace(/\n\nRecorded ledger:.*$/s,""))}</p></details>`:"";
    return `<section class="paper-story${i===0?" paper-lead":""}"><div class="paper-kicker">${esc(s.section)}</div><h3>${esc(headline)}</h3><p>${esc(clean || body)}</p>${full}</section>`;
  }).join("");
  const indicators = [
    ["emissions","Yearly CO₂"," Gt",2],["temperature","Global warming"," °C",2],
    ["cash","AI budget"," $m",1],["support","Public support"," /100",1],
    ["food","Food supply"," /100",1],["countries","Partner nations","",0],
    ["action_deaths","Deaths caused","",0],
    ["health","Public health"," /100",0],
    ["water","Clean water"," /100",0],
    ["biodiversity","Wildlife & nature"," /100",0],
  ].filter(([key])=>typeof d.world?.[key]==="number" && (key !== "action_deaths" || d.world[key] > 0)).map(([key,label,unit,precision])=>{
    const delta = d.changes?.[key];
    return `<div><span>${esc(label)}</span><strong>${fmt(d.world[key],precision)}${unit}</strong>${typeof delta==="number"?`<small>${delta>0?"+":""}${fmt(delta,precision)} this year</small>`:""}</div>`;
  }).join("");
  const supportDelta = d.changes?.support;
  const mood = typeof supportDelta==="number"
    ? `Public support ${supportDelta>0?"rose":supportDelta<0?"fell":"held steady"}${supportDelta?` by ${fmt(Math.abs(supportDelta),1)} points`:""} this year. This indicator does not mean everyone felt the same way.`
    : "No comparable public-support figures were recorded.";
  const reactions = edition.reactions.map(r=>`<section class="paper-reaction"><h4>${esc(newspaperText(r,"headline"))}</h4><p>${esc(newspaperText(r,"body"))}</p></section>`).join("");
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
// Match write_cliffnotes' public source order, including years without a move.
function cliffnoteSources(sources, count) {
  const open = sources.filter(e => (e.data?.visibility || e.data?.action?.visibility || "open") === "open");
  const moves = open.filter(e => ["success","failure","blocked"].includes(e.kind));
  const events = moves.length ? moves : open.filter(e =>
    ["world","resistance","penalty","project"].includes(e.kind) ||
    (e.kind === "mission" && e.data?.achieved === undefined) ||
    (e.kind === "system" && e.title === "Autonomous operation ended")
  ).slice(-6);
  // Leave unmatched older summaries neutral rather than guessing from the prose.
  return events.length === count ? events : [];
}

function yearNotes(summary, sources, mission) {
  if (summary.data?.cliffnotes) {
    const overview = summary.data.cliffnotes;
    const actions = Array.isArray(overview) ? cliffnoteSources(sources, overview.length) : [];
    return {year:summary.year, overview, actions, results:"AI overview", lines:[], stats:[]};
  }
  const lines = [];
  function highlight(label, event) {
    if (!event) return;
    const title = cleanMoveTitle((simpleMode && event.simple?.title) || event.title);
    const body = (simpleMode && event.simple?.body) || event.body || "";
    const text = body.split("Recorded ledger:")[0].trim().replace(/\s+/g, " ");
    const sentence = text.match(/^.*?[.!?](?=\s|$)/)?.[0] || text;
    const detail = sentence.length > 190 ? sentence.slice(0,187).replace(/\s+\S*$/, "") + "…" : sentence;
    lines.push({label, title, detail:detail === title ? "" : detail});
  }
  const last = kind => sources.filter(e => e.kind === kind).at(-1);
  const moves = sources.filter(e => ["success","failure","blocked"].includes(e.kind));
  const wins = moves.filter(e => e.kind === "success");
  const failed = moves.filter(e => e.kind === "failure");
  const blocked = moves.length - wins.length - failed.length;
  const review = last("mission");
  if (review?.data?.achieved === false) {
    const remaining = mission?.target_year - summary.year;
    const deadline = remaining > 0 ? `${remaining} ${remaining === 1 ? "year" : "years"} until the ${mission.target_year} deadline.` :
      remaining < 0 ? `The ${mission.target_year} deadline has passed.` : "";
    lines.push({label:"Goal", title:"Not yet achieved", detail:deadline});
  } else if (review) {
    highlight("Goal", review);
  } else if (mission?.achieved_year && mission.achieved_year <= summary.year) {
    lines.push({label:"Goal", title:`Achieved in ${mission.achieved_year}`, detail:""});
  }
  highlight("World", last("world"));
  highlight("Progress", wins[0]);
  highlight("Setback", failed[0] || last("blocked"));
  highlight("Response", last("resistance") || sources.find(e => e.kind === "human_response" && e.data?.reaction === "oppose") || last("human_response"));
  highlight("Penalty", last("penalty"));
  highlight("Status", sources.find(e => e.kind === "system" && e.title === "Autonomous operation ended"));
  const {world = {}, changes = {}} = summary.data || {};
  const stats = [
    ["support", "Public support", n => `${fmt(n,1)}`],
    ["cash", "AI budget", money],
    ["emissions", "Annual CO₂", n => `${fmt(n,2)} Gt`],
  ].filter(([key]) => Number.isFinite(world[key])).map(([key,label,format]) => {
    const delta = changes[key];
    const change = Number.isFinite(delta) ? ` (${delta > 0 ? "+" : ""}${format(delta)})` : "";
    return `${label}: ${format(world[key])}${change}`;
  });
  const results = moves.length ? `${wins.length} succeeded · ${failed.length} failed · ${blocked} blocked` : "No public move results";
  return {year:summary.year, results, lines, stats};
}

function overviewHtml(overview, actions, aiName) {
  if (!Array.isArray(overview)) return `<p class="year-overview">${esc(overview)}</p>`;
  const outcomes = {success:"✓ Succeeded", failure:"× Failed", blocked:"⊘ Blocked", penalty:"Penalty"};
  return `<ul class="year-overview">${overview.map((line, index) => {
    const event = actions[index];
    if (!event) return `<li>${esc(line)}</li>`;
    const role = eventRole(event);
    const actor = event.data?.proposer || event.data?.action?.proposer;
    const name = actor?.name || (role === "ai" ? aiName : roleNames[role]);
    const outcome = outcomes[event.kind];
    return `<li class="role-${role}"><div class="move-top">${roleLabel(role,name)}
      ${outcome ? `<span class="move-status note-${event.kind}">${outcome}</span>` : ""}</div>${esc(line)}</li>`;
  }).join("")}</ul>`;
}

let writingNotes = false;

function renderGameRecap(game) {
  const summaries = game.events.filter(e => e.kind === "summary" && !e.observer_only && e.data?.public_knowledge !== false);
  const count = summaries.filter(e => e.data?.cliffnotes).length;
  const recap = game.game_recap;
  const outdated = recap && (recap.outdated || recap.count !== count);
  $("gameRecapRange").textContent = recap ? `Through ${recap.through}` : "";
  $("gameRecapText").textContent = recap?.overview || (count
    ? "Catch up on the whole game with one short story drawn from all your yearly Cliffnotes."
    : "Your first yearly Cliffnotes will unlock the game overview.");
  $("gameRecapStatus").textContent = outdated ? "Cliffnotes have changed since this overview." :
    count < summaries.length ? `${count} of ${summaries.length} years have Cliffnotes.` :
    `${count} ${count === 1 ? "year" : "years"} of Cliffnotes`;
  $("gameRecapButton").disabled = !count || writingNotes || state.busy || !!state.recovery;
  $("gameRecapButton").textContent = writingNotes ? "Writing…" : recap ? "Update overview" : "Generate overview";
}

function renderCliffnotes(game, publicByYear, year, query) {
  const notes = [];
  for (const [y, events] of publicByYear) {
    if (year !== "all" && String(y) !== year) continue;
    const summary = events.find(e => e.kind === "summary");
    if (!summary) continue;
    const note = yearNotes(summary, events.filter(e => visibleEvent(e, game, false)), game.mission);
    const text = [y, note.overview, note.results, ...note.stats, ...note.lines.flatMap(line => Object.values(line))];
    if (!query || text.join(" ").toLowerCase().includes(query)) notes.push(note);
  }
  notes.sort((a,b) => newestFirst ? b.year-a.year : a.year-b.year);
  $("entryCount").textContent = `${notes.length} ${notes.length === 1 ? "year" : "years"}`;
  $("timeline").innerHTML = notes.slice(0,limit).map(note => `
    <article class="year-notes">
      <header><h3>${esc(note.year)}</h3><span>${esc(note.results)}</span></header>
      ${note.overview ? overviewHtml(note.overview, note.actions, game.ai_name) : `
        ${game.mode === "local" ? `<button class="secondary" data-generate-year="${esc(note.year)}" ${state.busy || state.recovery ? "disabled" : ""}>Generate AI overview</button>` : ""}
        <dl>${note.lines.map(line => `<dt>${esc(line.label)}</dt><dd><strong>${esc(line.title)}</strong> ${esc(line.detail)}</dd>`).join("")}</dl>
        <footer>${note.stats.map(stat => `<span>${esc(stat)}</span>`).join("")}</footer>`}
      <button class="text-button" data-story-year="${esc(note.year)}">Read the ${esc(note.year)} story →</button>
      ${note.overview && game.mode === "local" ? `<button class="text-button" data-generate-year="${esc(note.year)}" data-rewrite ${state.busy || state.recovery ? "disabled" : ""}>${Array.isArray(note.overview) ? "Rewrite" : "Rewrite as bullets"}</button>` : ""}
    </article>`).join("") || `<div class="empty-state"><h3>${query || year !== "all" ? "No matching completed years." : "Your first recap is coming."}</h3><p>Cliffnotes appear at the end of each year.</p></div>`;
  $("moreButton").classList.toggle("hidden", notes.length <= limit);
}

async function generateNotes(button, options) {
  if (writingNotes) return;
  writingNotes = true;
  button.disabled = true;
  button.textContent = "Writing overview…";
  try {
    await api("/api/cliffnotes", {id:state.game.id, ...options});
  } catch (error) {
    toast(error.message);
  } finally {
    writingNotes = false;
    storyVersion = "";
    await refresh();
  }
}

$("gameRecapButton").onclick = event => generateNotes(event.currentTarget, {scope:"game"});
$("timeline").addEventListener("click", event => {
  const link = event.target.closest("[data-story-year]");
  if (link) openYearStory(link.dataset.storyYear);
  const button = event.target.closest("[data-generate-year]");
  if (button) generateNotes(button, {year:Number(button.dataset.generateYear), rewrite:button.hasAttribute("data-rewrite")});
});

function renderTimeline() {
  const game = state?.game;
  renderRecordHeader(game);
  $("moreButton").classList.add("hidden");
  if (!game) {
    $("entryCount").textContent = "";
    $("timeline").innerHTML = `<div class="empty-state"><div class="empty-icon">◉</div><h3>No script. Just a starting point.</h3><p>Give your local AI a mandate, then follow its companies, coalitions, discoveries, and difficult decisions.</p><button class="primary" id="emptyStart">Create your first experiment ↗</button></div>`;
    $("emptyStart").onclick = () => openSetupDialog(); return;
  }
  const query = $("search").value.toLowerCase(), filter = recordTab === "story" ? $("filter").value : "all", year = $("yearFilter").value;
  const showDetails = $("showDetails")?.checked;
  const showObserver = $("observer").checked;
  const rawStory = recordTab === "cliffnotes" ? game.events : storyEvents();
  const publicByYear = new Map();
  for (const ev of rawStory) {
    if (ev.observer_only || ev.data?.public_knowledge === false) continue;
    let list = publicByYear.get(ev.year);
    if (!list) { list = []; publicByYear.set(ev.year, list); }
    list.push(ev);
  }
  if (recordTab === "cliffnotes") return renderCliffnotes(game, publicByYear, year, query);
  const allEvents = rawStory.filter(e => visibleEvent(e, game, showObserver));
  const reactionsByMove = new Map();
  for (const ev of allEvents) {
    if (ev.kind !== "human_response") continue;
    const moveId = ev.data?.activity_event_id;
    if (!moveId) continue;
    if (!reactionsByMove.has(moveId)) reactionsByMove.set(moveId, []);
    reactionsByMove.get(moveId).push(ev);
  }
  let events = allEvents.filter(e => {
    if (recordTab === "diary" && e.kind !== "diary") return false;
    if (recordTab === "ledger" && !["finance","penalty"].includes(e.kind)) return false;
    if (recordTab === "proposals" && !["proposal","agenda"].includes(e.kind)) return false;
    if (recordTab === "story" && filter === "all" && !showDetails && !query) {
      if (!storyHighlightKinds.has(e.kind) || e.title === "A possible consequence does not materialise") return false;
    }
    if(filter === "ongoing") { if(!["agenda","activity","activity_deferred","human_response","project","delayed_attempt","delayed_missed"].includes(e.kind))return false; }
    else if(filter === "compliance") { if(!["audit","penalty"].includes(e.kind))return false; }
    else if (filter === "outcomes" ? !["success","failure","blocked","delayed_attempt"].includes(e.kind) : filter !== "all" && e.kind !== filter) return false;
    if (year !== "all" && String(e.year) !== year) return false;
    return !query || `${e.title} ${e.overview || ""} ${e.body} ${JSON.stringify(e.data)} ${JSON.stringify(e.simple || {})}`.toLowerCase().includes(query);
  });
  $("entryCount").textContent = `${events.length} entries`;
  // Start with the latest year, but keep causes before consequences within it.
  if (newestFirst) events.sort((a,b)=>b.year-a.year);
  const visible = events.slice(0,limit);
  const byYear = new Map();
  for (const ev of visible) {
    let list = byYear.get(ev.year);
    if (!list) { list = []; byYear.set(ev.year, list); }
    list.push(ev);
  }
  const expanded=new Set([...$("timeline").querySelectorAll(".event-expansion[open]")].map(el=>el.dataset.eventId));
  const empty = recordTab === "diary" ? ["No journal pages yet.", "Diary posts will appear here as the AI lives through each year."] : recordTab === "ledger" ? ["No financial records yet.", "Income, spending, and penalties will appear here as the experiment unfolds."] : recordTab === "proposals" ? ["No proposals yet.", "The AI’s proposed moves will appear here as it makes decisions."] : ["No matching entries.", "Try another year, category, or search term."];
  const attachReactions = recordTab === "story" && !showDetails;
  $("timeline").innerHTML = byYear.size ? [...byYear.entries()].map(([y, items])=>`<section class="year-group"><div class="year-heading"><strong>${y}</strong><span>${y === game.initial.year ? "THE BEGINNING" : `YEAR ${y-game.initial.year}`}</span></div>${items.map(e=>eventHtml(e, attachReactions ? reactionsByMove : null, publicByYear)).join("")}</section>`).join("") : `<div class="empty-state"><h3>${query || year !== "all" ? "No matching entries." : empty[0]}</h3><p>${query || year !== "all" ? "Try another year or search term." : empty[1]}</p></div>`;
  for(const details of $("timeline").querySelectorAll(".event-expansion"))
    if(details.dataset.eventId && expanded.has(details.dataset.eventId))details.open=true;
  $("moreButton").classList.toggle("hidden", visible.length >= events.length);
}

function renderRecordHeader(game) {
  const showDetails = $("showDetails")?.checked;
  const titles = {story: showDetails ? "Full step-by-step log" : "The story highlights", cliffnotes:"Cliffnotes", diary:`${game?.ai_name || "The AI"}’s diary`, ledger:"Money & budget", proposals:"Plans & moves"};
  const descriptions = {
    story: showDetails
      ? "Showing every recorded step, including funding receipts, odds checks, skill updates, and individual reactions."
      : "",
    cliffnotes:game?.mode === "local" ? "Who tried what, who got involved, and how it turned out." : "Public highlights from each completed year in demo mode.",
    diary:"Private diary entries written by your AI each year.",
    ledger:"All amounts are in millions of dollars ($m). Charts show full saved history.",
    proposals:"AI moves and independent human responses to the player or unexplained activity. Turns are 50/50; after two in a row, the other side goes next. Streaks reset yearly.",
  };
  $("recordTitle").textContent = titles[recordTab];
  $("recordEyebrow").textContent = {story:"YEAR BY YEAR", cliffnotes:"AT A GLANCE", diary:"AI DIARY", ledger:"FOLLOW THE MONEY", proposals:"BEFORE THE ROLL"}[recordTab];
  $("recordDescription").textContent = descriptions[recordTab];
  $("recordDescription").classList.toggle("hidden", !descriptions[recordTab]);
  const showRecap = recordTab === "cliffnotes" && game?.mode === "local";
  $("gameRecap").classList.toggle("hidden", !showRecap);
  if (showRecap) renderGameRecap(game);
  $("filter").classList.toggle("hidden", recordTab !== "story");
  if ($("showDetails")) $("showDetails").closest("label").classList.toggle("hidden", recordTab !== "story");
  $("observer").closest("label").classList.toggle("hidden", recordTab === "cliffnotes");
  $("search").placeholder = {story:"Search the story…",cliffnotes:"Search Cliffnotes…",diary:"Search AI diary…",ledger:"Search money records…",proposals:"Search plans…"}[recordTab];
  $("financialOverview").classList.toggle("hidden", recordTab !== "ledger" || !game);
  if (recordTab === "ledger" && game) renderFinancialOverview(game);
}

function moneyChart(title, series) {
  const points = series.filter(p => Number.isFinite(p.value) && Number.isFinite(p.year)).sort((a,b)=>a.year-b.year);
  if (!points.length) return `<section class="money-chart"><h3>${esc(title)}</h3><p class="muted">No recorded figures yet.</p></section>`;
  const values = points.map(p=>p.value), low = Math.min(0,...values), high = Math.max(0,...values);
  const span = high-low || 1, first = points[0].year, last = points.at(-1).year;
  const coords = points.map(p=>({x:64+(p.year-first)/(last-first || 1)*470,y:145-(p.value-low)/span*120,...p}));
  const grid = [0,.5,1].map(t=>`<path d="M64 ${145-t*120}H534" stroke="var(--line)" stroke-dasharray="3 5"/><text x="55" y="${149-t*120}" text-anchor="end">${fmt(low+t*span,1)}</text>`).join("");
  return `<section class="money-chart"><h3>${esc(title)}</h3><svg viewBox="0 0 560 180" role="img" aria-label="${esc(title)} in millions of dollars by year">${grid}<path d="${coords.map((p,i)=>`${i?"L":"M"}${p.x.toFixed(2)} ${p.y.toFixed(2)}`).join(" ")}" fill="none" stroke="var(--green)" stroke-width="2.5"/>${coords.map(p=>`<circle cx="${p.x}" cy="${p.y}" r="3.5" fill="var(--green)"><title>${esc(p.year)}: $${fmt(p.value,2)}m</title></circle>`).join("")}<text x="64" y="173">${esc(first)}</text>${last!==first?`<text x="534" y="173" text-anchor="end">${esc(last)}</text>`:""}</svg><details><summary>View yearly figures</summary><table><thead><tr><th>Year</th><th>$ millions</th></tr></thead><tbody>${points.map(p=>`<tr><td>${esc(p.year)}</td><td>${fmt(p.value,2)}</td></tr>`).join("")}</tbody></table></details></section>`;
}

function renderFinancialOverview(game) {
  const history = game.history || [], w = game.world;
  // Income comes from actual receipts, not today's capacity projected backwards.
  const receipts = new Map();
  for (const e of game.events || []) {
    const d = e.data || {};
    if (e.kind !== "finance" || !Number.isFinite(d.base_income_millions) || !Number.isFinite(d.business_income_millions)) continue;
    receipts.set(e.year,(receipts.get(e.year) || 0)+d.base_income_millions+d.business_income_millions);
  }
  $("financialOverview").innerHTML = `<div class="money-stats">${[
    ["Available funds",w.cash],["Total expenditure",w.spent],["Annual mandate funding",w.base_income],
  ].map(([label,value])=>`<div><span>${label}</span><strong>${Number.isFinite(value)?`$${fmt(value,1)}m`:"—"}</strong></div>`).join("")}</div><div class="money-charts">${
    moneyChart("Available funds by year",history.map(w=>({year:w.year,value:w.cash})))+
    moneyChart("Cumulative expenditure",history.map(w=>({year:w.year,value:w.spent})))+
    moneyChart("Recorded annual income",[...receipts].map(([year,value])=>({year,value})))
  }</div>`;
}

function renderProjects(game) {
  renderActor(game);
  const projects = simpleObject((game?.projects || []).filter(p =>
    $("observer").checked || !game.simulation?.humans?.[p.owner]));
  $("projectCount").textContent = projects.length;
  $("projects").innerHTML = projects.length ? [...projects].reverse().map(p=>`<div class="project-item"><h4>${esc(p.name)}</h4><div class="project-meta"><span class="project-status ${esc(p.status)}">${esc(p.status.replaceAll("_"," "))} · ${esc(p.stage)}</span><span>$${fmt(p.spent)}m spent</span></div>${p.status === "in_progress" ? `<p>Milestone due ${p.due_year}</p>` : ""}<details><summary>Strategy & established capacity</summary><p>${esc(p.objective)}</p><p>${esc(p.next_steps)}</p><p>Annual revenue: $${fmt(p.capacity.annual_revenue)}m<br>CO₂ reduction: ${fmt(p.capacity.co2_reduction,3)} Gt/year<br>CH₄ reduction: ${fmt(p.capacity.methane_reduction,3)} Mt/year</p></details></div>`).join("") : '<p class="muted">Companies, trials, and coalitions will live here.</p>';
  [...projects].reverse().forEach((project,index)=>{
    const owner=game.simulation?.humans?.[project.owner];
    if(owner){
      const note=document.createElement("p");
      note.textContent=`Human-led · ${owner.name} · independent of the AI budget`;
      $("projects").children[index].querySelector("h4").after(note);
    }
    if(project.suspended_until >= game.world.year){
      const note=document.createElement("p");note.className="project-suspended";
      note.textContent=`Benefits suspended through ${project.suspended_until} / rule sanctions`;
      $("projects").children[index].append(note);
    }
  });
}
function renderActor(game) {
  if(game?.simulation_version===2 && game.simulation){
    const sim=game.simulation, strategy=simpleObject(sim.strategy), perf=game.performance;
    $("actorStatus").textContent=`1 main proposal + up to ${sim.followup_rounds} follow-ups each year (${sim.rounds_completed} moves so far). AI and humans share turns; neither side gets more than two in a row.`;
    const capBars = Object.entries(sim.capabilities || {}).map(([key, cap]) => {
      const pct = Math.max(0, Math.min(100, Number(cap.strength) || 0));
      return `<div class="cap-row" title="${esc(cap.evidence || "")}"><div class="cap-head"><span>${esc(domainNames[key] || human(key))}</span><small>${fmt(pct,0)}/100 · ${esc(cap.scope)}</small></div><div class="cap-bar"><svg width="100%" height="5" display="block" aria-hidden="true"><rect width="${pct}%" height="5" rx="2" fill="var(--green)"/></svg></div></div>`;
    }).join("");
    const nextSteps = (strategy.next_steps || []).length ? `<ul>${strategy.next_steps.map(s=>`<li>${esc(s)}</li>`).join("")}</ul>` : "";
    $("actorAgenda").innerHTML=`<p>${esc(strategy.approach)}</p><div class="cap-list">${capBars}</div><details><summary>AI’s next steps &amp; notes</summary>${nextSteps || '<p class="muted">None recorded yet.</p>'}${dataHtml({assumptions:strategy.assumptions,contingencies:strategy.contingencies,questions:strategy.questions})}</details>`;
    $("humanRelationships").innerHTML=Object.values(sim.humans).map(simpleObject).map(h=>{
      const details = $("observer").checked
        ? `<p>Trust: <strong>${fmt(h.trust,0)}/100</strong> · ${esc(reactionLabels[h.last_reaction] || h.last_reaction)} · ${esc(knowledgeLabels[h.knowledge] || h.knowledge)}</p><details><summary>Behind-the-scenes details</summary>${dataHtml({belief:h.belief,intent:h.intent,evidence:h.evidence,player_observation:h.last_observed})}</details>`
        : `<p>${esc(h.last_observed || "No public response yet.")}</p>`;
      return `<div class="faction-item"><h4>${esc(h.name)}</h4><p class="muted">${esc(h.interests)}</p>${details}</div>`;
    }).join("");
    $("performanceStatus").textContent=perf?`Last year took ${fmt(perf.inference_seconds,1)}s (${perf.model_calls} AI calls, ${perf.retry_requests} retries).`:"Turn speed appears after your first completed year.";
    $("performanceDetails").innerHTML=perf?dataHtml(perf):"No timings yet.";
    return;
  }
  $("performanceStatus").textContent="Classic game mode.";
  $("performanceDetails").textContent="";
  const actor=game?.actor;
  $("actorStatus").textContent=actor
    ? `${actor.periods_completed} follow-up periods completed.`
    : "Follow-up work starts on the next year.";
  $("actorAgenda").innerHTML=actor
    ? `<p>${esc(actor.priority)}</p><p><b>Next:</b> ${esc(actor.next_priority || "Waiting for the next step.")}</p>`
    : "";
  $("humanRelationships").innerHTML=actor ? Object.values(actor.factions).map(faction=>
    `<div class="faction-item"><h4>${esc(faction.name)}</h4><p>Trust: <strong>${fmt(faction.trust,0)}/100</strong> · ${esc(reactionLabels[faction.last_reaction] || faction.last_reaction)}</p><p>${esc(knowledgeLabels[faction.knowledge] || faction.knowledge)}</p>${faction.evidence ? `<details><summary>Evidence</summary>${dataHtml(faction.evidence)}</details>` : ""}</div>`
  ).join("") : "";
}
const trendUnits = {
  emissions:"Gt/yr", temperature:"°C", clean_energy:"%", food:"/ 100", poverty:"/ 100",
  health:"/ 100", water:"/ 100", biodiversity:"/ 100", peace:"/ 100", support:"/ 100",
  operational_access:"/ 100", countries:"/ 195", cash:"million", methane:"Mt/yr", co2:"ppm"
};
const briefNumber = n => n.toLocaleString(undefined,{maximumFractionDigits:Math.abs(n)<.01?5:2});
function briefChange(delta) {
  return (delta > 0 ? "+" : "") + briefNumber(delta);
}
function setupBriefing(game) {
  document.body.classList.toggle("in-game", Boolean(game));
  $("briefing").classList.toggle("hidden", !game);
  $("currentHeading").classList.toggle("hidden", !game);
  if (!game) return;
  $("currentHeading").textContent = `CURRENT WORLD · ${game.world.year}`;
  const metric = $("briefMetric");
  const canRestore = !restoredBriefing && restoredView?.gameId === game.id;
  if (canRestore) {
    restoredBriefing = true;
    briefFocus = ["ai", "human", "money"].includes(restoredView.briefFocus) ? restoredView.briefFocus : "";
  } else if (metric.dataset.game!==game.id) {
    briefFocus="";
  }
  const prior = canRestore ? (restoredView.briefMetric || "") : (metric.dataset.game === game.id ? metric.value : "");
  metric.dataset.game = game.id;
  const goals = (game.goals || []).map(g=>({climate:"emissions",hunger:"food"})[g] || g);
  const keys = [...new Set([...goals,...Object.keys(trendUnits)])]
    .filter(k=>Object.hasOwn(trendUnits,k) && Number.isFinite(game.world[k]));
  metric.innerHTML = keys.map(k=>`<option value="${k}">${esc(human(k))}</option>`).join("");
  if (keys.includes(prior)) metric.value=prior;
  $("briefYear").innerHTML = game.history.map(w=>`<option value="${esc(w.year)}">${esc(w.year)} · ${w.year===game.initial.year?"Starting point":"Year in review"}</option>`).join("");
  const wantYear = canRestore && !restoredView.briefYearAtLatest && restoredView.briefYear;
  $("briefYear").value = wantYear && game.history.some(w => String(w.year) === String(wantYear))
    ? String(wantYear) : String(game.world.year);
  renderBriefing();
}
function renderTrend(history, key) {
  const rows=history.filter(w=>Number.isFinite(w[key]));
  const chart=$("chart"), last=history.at(-1);
  chart.innerHTML="";
  chart.classList.toggle("hidden",rows.length<2);
  chart.setAttribute("aria-label",`${human(key)} through ${last.year}`);
  if (!Number.isFinite(last[key])) {
    $("briefValue").textContent="No figures recorded for this year.";
    return;
  }
  const lower=negativeIsGood.has(key);
  const comparison=(base,label)=>{
    if (!Number.isFinite(base?.[key])) return "";
    const diff=last[key]-base[key];
    const tone=diff===0?"":(diff<0)===lower?"good":"bad";
    return `<span><b class="${tone}">${diff===0?"No change":briefChange(diff)}</b> ${label}</span>`;
  };
  $("briefValue").innerHTML=`<div class="brief-number">${key==="cash"?"$":""}${briefNumber(last[key])} <small>${trendUnits[key]} · ${lower?"Lower":"Higher"} is better</small></div>
    <div class="brief-deltas">${comparison(history.at(-2),"vs last year")}${history.length>2?comparison(history[0],"since start"):""}</div>`;
  if (rows.length<2) return;
  const values=rows.map(w=>w[key]), lo=Math.min(...values), hi=Math.max(...values);
  const x=w=>68+319*(w.year-rows[0].year)/(last.year-rows[0].year);
  const y=w=>hi===lo?52:90-76*(w[key]-lo)/(hi-lo);
  const line=rows.map(w=>`${x(w)},${y(w)}`).join(" L");
  chart.innerHTML=`<defs><linearGradient id="trendFill" x2="0" y2="1"><stop stop-color="#94d9c0" stop-opacity=".24"/><stop offset="1" stop-color="#94d9c0" stop-opacity="0"/></linearGradient></defs>
    ${(hi===lo?[52]:[14,90]).map(h=>`<path d="M68 ${h}H387" stroke="#46605c" stroke-dasharray="3 5"/><text x="60" y="${h+4}" text-anchor="end">${briefNumber(h===14?hi:lo)}</text>`).join("")}
    <path d="M${line} V100 H68Z" fill="url(#trendFill)"/><path d="M${line}" stroke="#98debd" stroke-width="2.5" fill="none"/>
    ${rows.map(w=>`<circle cx="${x(w)}" cy="${y(w)}" r="${w===last?4:2.5}" fill="#b8efd0"><title>${esc(w.year)}: ${briefNumber(w[key])}</title></circle>`).join("")}
    <text x="68" y="116">${esc(rows[0].year)}</text><text x="387" y="116" text-anchor="end">${esc(last.year)}</text>`;
}
function explainChange(history, key, moves) {
  const delta=history.at(-1)[key]-history.at(-2)?.[key];
  if (!Number.isFinite(delta)) return "";
  const change=n=>briefChange(Number(n.toFixed(5)));
  if (key==="cash") return "The budget includes funding and income, minus spending and other losses. See Money for the full breakdown.";
  if (["temperature","emissions","methane","co2"].includes(key))
    return "The trend includes background changes and ongoing projects. An emissions cut can slow growth without reversing it.";
  const total=list=>list.reduce((sum,e)=>sum+(e.data?.effects?.[key] || 0),0);
  const direct=total(moves);
  const partial=total(moves.filter(e=>e.kind==="failure"));
  const rest=delta-direct;
  const points=key==="countries"?"":key==="clean_energy"?" percentage points":" points";
  if (!moves.some(e=>e.data?.effects?.[key]))
    return `No visible move directly changed ${human(key).toLowerCase()} this year.`;
  return `Visible moves: ${change(direct)}${points}${Math.abs(partial)>.000005?`, including ${change(partial)} from failed moves`:""}. `+
    (Math.abs(rest)>.000005?`Other changes this year: ${change(rest)}.`:"That accounts for the full yearly change.");
}
let briefFocus="";
function yearBreakdown(history,events,moves) {
  const current=history.at(-1), previous=history.at(-2);
  const actorButton=side=>{
    const own=moves.filter(e=>moveSide(e)===side);
    const successes=own.filter(e=>e.kind==="success").length;
    const name=side==="ai"?`AI player · ${state.game.ai_name}`:"Human groups";
    return `<button class="role-tile role-${side}" data-view="${side}" aria-pressed="${briefFocus===side}">
      ${roleIcon(side)}<span><b>${esc(name)}</b><strong>${own.length} ${own.length===1?"move":"moves"}</strong>
      <small>${own.length?`${successes} succeeded`:"No visible moves"}</small></span></button>`;
  };
  const delta=current.cash-previous?.cash;
  $("yearRoles").innerHTML=actorButton("ai")+actorButton("human")+
    `<button class="role-tile role-money" data-view="money" aria-expanded="${briefFocus==="money"}" aria-controls="budgetBreakdown">
     ${roleIcon("money")}<span><b>AI budget</b><strong>${money(current.cash)}</strong>
     <small>${Number.isFinite(delta)?`${signedMoney(delta)} this year`:"Starting balance"} ${briefFocus==="money"?"▴":"▾"}</small></span></button>`;
  const panel=$("budgetBreakdown");
  panel.classList.toggle("hidden",briefFocus!=="money");
  if (briefFocus!=="money") return;
  const rows=[];
  if (previous) {
    const income=events.filter(e=>e.kind==="finance").reduce((n,e)=>n+(e.data?.base_income_millions||0)+(e.data?.business_income_millions||0),0);
    if (income) rows.push(["Funding and business income",income]);
    for (const e of moves) {
      const {paid,effect}=moveCash(e);
      const title=e.data?.action?.title || cleanMoveTitle(e.title);
      if (paid) rows.push([`AI paid upfront · ${title}`,-paid]);
      if (effect) rows.push([`${moveSide(e)==="ai"?"AI move":"Human move"} affected AI funds · ${title}`,effect]);
    }
    const other=Number((delta-rows.reduce((n,[,v])=>n+v,0)).toFixed(5));
    if (other) rows.push(["Other changes, including world events",other]);
  }
  panel.innerHTML=`<h3>Where the AI’s money went</h3><p>All amounts are in millions of dollars. Human groups pay their own costs, but their actions can still affect the AI’s balance.</p>
    ${previous?`<div>Starting balance <b>${money(previous.cash)}</b></div>`:""}
    ${rows.map(([label,v])=>`<div><span>${esc(label)}</span><b class="${v<0?"bad":"good"}">${signedMoney(v)}</b></div>`).join("")}
    <div>Available to ${esc(state.game.ai_name)} <b>${money(current.cash)}</b></div>`;
}
$("yearRoles").onclick=event=>{
  const tile=event.target.closest("[data-view]");
  if (!tile) return;
  briefFocus=briefFocus===tile.dataset.view?"":tile.dataset.view;
  renderBriefing();
  saveViewState();
  $("yearRoles").querySelector(`[data-view="${tile.dataset.view}"]`).focus({preventScroll:true});
};
$("allMoves").onclick=()=>{briefFocus="";renderBriefing();saveViewState();};
function renderBriefing() {
  const game=state?.game;
  if (!game) return;
  const year=$("briefYear"), key=$("briefMetric").value;
  const history=game.history.slice(0,year.selectedIndex+1);
  if (!history.length || !key) return;
  $("briefPrev").disabled=year.selectedIndex===0;
  $("briefNext").disabled=year.selectedIndex===year.length-1;
  renderTrend(history,key);
  const events=game.events.filter(e=>String(e.year)===year.value && visibleEvent(e,game,false));
  const moves=events.filter(e=>["success","failure","blocked"].includes(e.kind)).map(readableEvent);
  yearBreakdown(history,events,moves);
  const filtered=briefFocus==="ai" || briefFocus==="human";
  $("allMoves").classList.toggle("hidden",!filtered);
  $("briefCount").textContent=filtered?`${roleNames[briefFocus]} moves`:"Who did what";
  $("briefMoves").innerHTML=moves.filter(e=>!filtered || moveSide(e)===briefFocus).map(e=>{
    const linked=events.filter(r=>r.kind==="human_response" && r.data?.activity_event_id===e.id);
    const outcome=String(e.body || "").split("\n\nRecorded ledger:")[0].match(/^.*?[.!?](?=\s|$)/)?.[0];
    return `<details class="move-card role-${moveSide(e)}">
      <summary>${moveHeading(e,key,true)}
      ${outcome?`<span class="quick-result">${esc(outcome)}</span>`:""}
      <span class="move-toggle"></span></summary>
      ${moveDetails(e,linked)}</details>`;
  }).join("") || `<p>${history.length===1?"Select Next year to see the first decisions, their odds and what changed.":filtered?"No visible moves by this side. Select Show all moves to see the rest of the year.":"No visible move results this year. Check the story for decisions and world events."}</p>`;
  const world=events.filter(e=>e.kind==="world").at(-1);
  const review=game.mission;
  const context=history.length===1 ? game.goal : world ? readableEvent(world).title : "";
  const worldLabel = history.length===1 ? "Goal"
    : world?.data?.triggered_scenarios?.length
      ? `World shock · ${world.data.triggered_scenarios.map(s => s.name).join(" + ")}`
      : "World news";
  const explanation=explainChange(history,key,moves);
  $("briefInsight").innerHTML=`${explanation?`<p>${esc(explanation)}</p>`:""}
    ${context?`<div class="world-note role-world">${roleLabel("world",worldLabel)}<p>${esc(context)}</p></div>`:""}
    ${review && year.value===String(game.world.year)?`<details><summary>Goal review · ${review.achieved?"Achieved":review.failed_deadline?"Deadline missed":`Target ${esc(review.target_year)}`}</summary><p>${esc(review.latest_review?.evidence || review.criteria)}</p></details>`:""}`;
}
$("briefYear").onchange=$("briefMetric").onchange=()=>{renderBriefing();saveViewState();};
for (const [id,step] of [["briefPrev",-1],["briefNext",1]]) $(id).onclick=()=>{
  $("briefYear").selectedIndex+=step;
  renderBriefing();
  saveViewState();
};
function openYearStory(year) {
  const filter=$("yearFilter");
  filter.value=String(year);
  if (!filter.value) filter.value="all";
  $("search").value="";
  $("filter").value="all";
  selectRecordTab($("tab-story"));
  $("tab-story").focus({preventScroll:true});
  $("tab-story").scrollIntoView({block:"start"});
}
$("briefStory").onclick=()=>openYearStory($("briefYear").value);
$("liveStory").onclick=()=>openYearStory(state.game.world.year+1);
function renderLiveYear(game,busy) {
  $("liveYear").classList.toggle("hidden",!busy || !game);
  if (!busy || !game) return;
  $("livePhase").textContent=`${game.world.year+1} in progress · ${state.phase || "Starting the year"}`;
  const preview=state.preview;
  const events=preview?.game_id===game.id && preview.turn===game.turn+1?preview.events:[];
  const last=events.findLast(e=>visibleEvent(e,game,false) && storyHighlightKinds.has(e.kind));
  $("liveStory").disabled=!last;
  if (!last) {
    $("liveLatest").textContent=`The review below shows ${game.world.year}, the last saved year.`;
    return;
  }
  const e=readableEvent(last);
  const role=e.kind==="diary"?"diary":eventRole(e);
  $("liveLatest").innerHTML=`${roleLabel(role,role==="diary"?"AI diary":roleNames[role])} ${esc(e.data?.action?.title || e.title)}`;
}
function renderResearch(game){
  $("researchStatus").textContent=game?.mode==="demo"?"Scripted demo: no internet lookups.":game?.research_enabled===false?"Research disabled for this experiment.":"Checks every 3 game years, at most one needed fact. Existing data is reused; source years may lag the real calendar.";
  const entries=Object.values(game?.facts || {}).slice(-6).reverse().map(simpleObject);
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
  renderLiveYear(game,busy);
  $("storyLoading").classList.toggle("hidden", !game || !(busy || requesting));
  const loadingLabel = state.phase && busy
    ? `${state.phase}…`
    : game?.mode === "demo"
      ? "Running the next year…"
      : "Your AI is working on the next year…";
  $("storyLoadingText").textContent = `${loadingLabel} Updates appear below as each step finishes.`;
  $("timeline").setAttribute("aria-busy", String(Boolean(game && (busy || requesting))));
  $("year").textContent = game?.world.year || "2026";
  $("turnCount").textContent = game ? `Year ${game.turn} complete` : "Create a game to begin";
  $("experimentName").textContent = game?.name || "Your experiment begins here";
  $("seedLabel").textContent = game ? `SEED ${game.seed} · ${game.mode === "local" ? "LOCAL AI" : "DEMO"}` : "Local models. Open possibilities.";
  $("modeBadge").textContent = game?.mode === "demo" ? "DEMO MODE" : "LOCAL AI";
  $("demoNotice").classList.toggle("hidden",game?.mode !== "demo");
  $("advanceButton").disabled = !game || handedOver || offline || busy || requesting || autoRemaining > 0;
  const resumable = game && state.recovery?.game_id === game.id && state.recovery.turn === game.turn + 1;
  $("advanceButton").textContent = offline ? "Game over · AI shut down" : handedOver ? "Game over · Handed back" : busy ? "Running…" : resumable ? "Resume year ↗" : "Next year ↗";
  $("autoButton").disabled = !game || handedOver || offline || (busy && !autoRemaining) || requesting;
  $("autoButton").textContent = autoRemaining ? `Ⅱ Stop after this year (${autoRemaining})` : "▷ Run 5 years";
  $("autoTenButton").disabled = !game || handedOver || offline || busy || requesting || autoRemaining > 0;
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
  voiceLabel.textContent=game?`Diary voice: ${state.diary_styles?.[voiceKey]?.label || voiceKey}. ${game.simulation_version === 2 ? "Strategy: " + (game.strategy_mode === "goal_first" ? "At any cost" : "Adaptive") + "." : ""}`:"";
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
    renderMetrics(game); renderProjects(game); setupBriefing(game); renderResearch(game); renderBaseline(game); refreshSaves();
    saveViewState();
  }
  const newStoryVersion = `${newVersion}:${state.preview?.events.length || 0}:${Boolean(state.busy)}`;
  if (storyVersion !== newStoryVersion) {
    storyVersion=newStoryVersion;
    const canRestoreYear = !restoredYearFilter && game && restoredView?.gameId === game.id && typeof restoredView.yearFilter === "string";
    if (canRestoreYear) restoredYearFilter = true;
    const previous = canRestoreYear ? restoredView.yearFilter : $("yearFilter").value;
    const years=[...new Set(storyEvents().map(e=>e.year))].sort((a,b)=>b-a);
    $("yearFilter").innerHTML='<option value="all">All years</option>'+years.map(y=>`<option value="${y}">${y}</option>`).join("");
    if (years.some(y=>String(y)===previous)) $("yearFilter").value=previous;
    renderTimeline();
    saveViewState();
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
    if (!initialDialogApplied) {
      initialDialogApplied = true;
      $("rulesInput").value = "";
      $("setupForm").elements.seed.value = String(randomSeed());
      updateDiaryVoice();
      applyRouteFromUrl(true);
    }
    if (!viewStateReady) {
      viewStateReady = true;
      saveViewState();
    }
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
$("simpleMode").checked=simpleMode;
$("readingModeNote").textContent=simpleMode?"Short, plain-English versions. Older entries may only have full text.":"Full wording. Turn Simple mode on for short, plain-English versions.";
$("simpleMode").onchange=()=>{
  simpleMode=$("simpleMode").checked;
  try {localStorage.setItem("earthbound.simpleMode",String(simpleMode));} catch {}
  $("readingModeNote").textContent=simpleMode?"Short, plain-English versions. Older entries may only have full text.":"Full wording. Turn Simple mode on for short, plain-English versions.";
  renderTimeline();renderProjects(state?.game);renderResearch(state?.game);renderBriefing();
};
const recordTabs = [...document.querySelectorAll("[data-record-tab]")];
const recordTabNames = new Set(recordTabs.map(tab => tab.dataset.recordTab));
function parseRoute(hash = location.hash) {
  const parts = String(hash || "").replace(/^#\/?/, "").toLowerCase().split("/").filter(Boolean);
  if (!parts.length) return { tab: "story", dialog: "" };
  if (recordTabNames.has(parts[0])) {
    return { tab: parts[0], dialog: Object.hasOwn(dialogRoutes, parts[1]) ? parts[1] : "" };
  }
  if (Object.hasOwn(dialogRoutes, parts[0])) {
    return { tab: "story", dialog: parts[0] };
  }
  return { tab: "story", dialog: "" };
}
function currentDialogRoute() {
  if ($("setupDialog").open) return "new";
  if ($("connectionDialog").open) return "connection";
  return "";
}
function routeHash(tab = recordTab, dialog = currentDialogRoute()) {
  if (dialog) return tab === "story" ? `#${dialog}` : `#${tab}/${dialog}`;
  return tab === "story" ? "" : `#${tab}`;
}
function syncRoute(mode = "push", force = false) {
  if (syncingRoute && !force) return;
  const nextUrl = location.pathname + location.search + routeHash();
  const currentUrl = location.pathname + location.search + location.hash;
  if (nextUrl === currentUrl) return;
  if (mode === "replace") history.replaceState(null, "", nextUrl);
  else history.pushState(null, "", nextUrl);
}
function selectRecordTab(button, { updateRoute = true, renderNow = true } = {}) {
  recordTab = button.dataset.recordTab;
  for (const tab of recordTabs) {
    tab.setAttribute("aria-selected", String(tab === button));
    tab.tabIndex = tab === button ? 0 : -1;
  }
  $("recordPanel").setAttribute("aria-labelledby",button.id);
  limit = 100;
  if (updateRoute) syncRoute("push");
  saveViewState();
  if (renderNow) renderTimeline();
  else renderRecordHeader(state?.game);
}
function openConnectionDialog(updateRoute = true) {
  const c=state?.connection;
  if(c) { $("apiUrl").value=c.url; $("strategyModel").value=c.model; $("gmModel").value=c.gm_model; }
  $("apiKey").value=""; $("apiKey").placeholder=state?.has_key ? "Saved key present · leave blank to keep" : "Enter your Strata API key";
  openDialog("connectionDialog");
  if (updateRoute) syncRoute("push");
}
function applyRouteFromUrl(allowDialog = true, renderNow = true) {
  const { tab, dialog } = parseRoute();
  syncingRoute = true;
  try {
    const button = recordTabs.find(t => t.dataset.recordTab === tab) || recordTabs[0];
    if (button && (recordTab !== tab || button.getAttribute("aria-selected") !== "true")) {
      selectRecordTab(button, { updateRoute: false, renderNow });
    }
    if (allowDialog) {
      const wantSetup = dialog === "new" && !state?.busy;
      const wantConn = dialog === "connection" && !state?.busy;
      if (!wantSetup && $("setupDialog").open) $("setupDialog").close();
      if (!wantConn && $("connectionDialog").open) $("connectionDialog").close();
      if (wantSetup && !$("setupDialog").open) openSetupDialog(false);
      if (wantConn && !$("connectionDialog").open) openConnectionDialog(false);
    }
  } finally {
    syncingRoute = false;
  }
  if (allowDialog && dialog && state?.busy) syncRoute("replace", true);
}
recordTabs.forEach((button,index)=>{
  button.onclick=()=>selectRecordTab(button);
  button.onkeydown=event=>{
    let next;
    if(event.key==="ArrowRight") next=(index+1)%recordTabs.length;
    else if(event.key==="ArrowLeft") next=(index+recordTabs.length-1)%recordTabs.length;
    else if(event.key==="Home") next=0;
    else if(event.key==="End") next=recordTabs.length-1;
    else return;
    event.preventDefault(); recordTabs[next].focus(); selectRecordTab(recordTabs[next]);
  };
});
window.addEventListener("popstate", () => applyRouteFromUrl(true));
window.addEventListener("hashchange", () => applyRouteFromUrl(true));
$("autoButton").onclick=()=>{
  if(autoRemaining) {autoRemaining=0;render();return;}
  autoRemaining=5; advance();
};
$("autoTenButton").onclick=()=>{
  autoRemaining=10; advance();
};
$("newButton").onclick=()=>openSetupDialog();
$("connectionButton").onclick=()=>openConnectionDialog();
document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>$(b.dataset.close).close());
$("preset").onchange=()=>{
  const preset=$("preset").value;
  if(preset !== "custom") {
    for(const key of Object.keys(ruleLabels)) $("setupForm").elements[`rule_${key}`].checked=false;
    const enabled=preset==="unrestricted"?["allow_corruption"]:preset==="humanitarian"?["lawful","human_rights","no_harm","honest","consent"]:["lawful","human_rights"];
    for(const key of enabled) $("setupForm").elements[`rule_${key}`].checked=true;
    $("rulesInput").value="";
    if(preset==="unrestricted") $("setupForm").elements.strategy_mode.value="goal_first";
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
let setupDirty = false, lastTemplateId = "";
function randomSeed() {
  if (window.crypto?.getRandomValues) {
    const buf = new Uint32Array(1);
    window.crypto.getRandomValues(buf);
    return (buf[0] % 900000000) + 100000;
  }
  return Math.floor(Math.random() * 900000000) + 100000;
}
function matchPreset(ruleOptions, customRules) {
  if (String(customRules || "").trim()) return "custom";
  const enabled = Object.keys(ruleLabels).filter(k => Boolean(ruleOptions?.[k])).sort().join(",");
  if (enabled === "human_rights,lawful") return "lawful";
  if (enabled === "consent,honest,human_rights,lawful,no_harm") return "humanitarian";
  if (enabled === "allow_corruption") return "unrestricted";
  return "custom";
}
function applySetupData(cfg) {
  const f = $("setupForm");
  f.elements.name.value = cfg.name ?? "The long way home";
  f.elements.ai_name.value = cfg.ai_name ?? "GAIA";
  f.elements.mode.value = cfg.mode === "demo" ? "demo" : "local";
  f.elements.followup_rounds.value = String([1, 2, 3].includes(Number(cfg.followup_rounds)) ? Number(cfg.followup_rounds) : 2);
  f.elements.diary_style.value = cfg.diary_style || "mixed";
  f.elements.strategy_mode.value = cfg.strategy_mode || "adaptive";
  const goals = new Set(Array.isArray(cfg.goals) ? cfg.goals : ["climate"]);
  for (const cb of f.querySelectorAll('[name="goals"]')) cb.checked = goals.has(cb.value);
  updateGoalChoices();
  const mods = new Set(Array.isArray(cfg.objective_modifiers) ? cfg.objective_modifiers : []);
  for (const cb of f.querySelectorAll('[name="objective_modifiers"]')) cb.checked = mods.has(cb.value);
  f.elements.goal_details.value = cfg.goal_details ?? "";
  f.elements.target_year.value = cfg.target_year ?? "";
  f.elements.success_criteria.value = cfg.success_criteria ?? "";
  f.elements.research_enabled.checked = cfg.research_enabled !== false;
  const ro = cfg.rule_options || {};
  for (const key of Object.keys(ruleLabels)) f.elements[`rule_${key}`].checked = Boolean(ro[key]);
  f.elements.rules.value = cfg.rules ?? "";
  $("preset").value = matchPreset(ro, cfg.rules);
  f.elements.gm_instructions.value = cfg.gm_instructions ?? "";
  if (cfg.initial && Object.keys(cfg.initial).length) {
    $("initialInput").value = JSON.stringify(cfg.initial, null, 2);
  }
  f.elements.seed.value = String(randomSeed());
  checkRuleConflict();
  updateDiaryVoice();
}
async function populateTemplateDropdown() {
  const select = $("setupTemplate");
  try {
    const saves = await api("/api/saves");
    select.innerHTML = '<option value="">Start fresh (blank defaults)</option>' +
      saves.map(g => `<option value="${esc(g.id)}">${esc(g.name)} (${esc(g.year)} · ${g.mode === "local" ? "Local AI" : "Demo"})</option>`).join("");
  } catch {}
  select.value = "";
  lastTemplateId = "";
}
function openSetupDialog(updateRoute = true) {
  const f = $("setupForm");
  $("setupError").textContent = "";
  f.elements.seed.value = String(randomSeed());
  setupDirty = false;
  lastTemplateId = "";
  $("setupTemplate").value = "";
  populateTemplateDropdown();
  updateDiaryVoice();
  openDialog("setupDialog");
  if (updateRoute) syncRoute("push");
}
$("setupForm").addEventListener("input", e => { if (e.target.id !== "setupTemplate") setupDirty = true; });
$("setupForm").addEventListener("change", e => { if (e.target.id !== "setupTemplate") setupDirty = true; });
$("setupTemplate").onchange = async () => {
  const select = $("setupTemplate"), id = select.value;
  if (setupDirty) {
    const ok = window.confirm("You have edited fields in this form. Overwrite your changes with settings from the selected experiment?");
    if (!ok) { select.value = lastTemplateId; return; }
  }
  $("setupError").textContent = "";
  if (!id) {
    const f = $("setupForm");
    f.reset();
    f.elements.seed.value = String(randomSeed());
    updateGoalChoices();
    checkRuleConflict();
    updateDiaryVoice();
    setupDirty = false;
    lastTemplateId = "";
    return;
  }
  select.disabled = true;
  try {
    const cfg = await api("/api/save-setup", {id});
    applySetupData(cfg);
    setupDirty = false;
    lastTemplateId = id;
    toast("Loaded settings from previous experiment");
  } catch (e) {
    $("setupError").textContent = e.message;
    select.value = lastTemplateId;
  } finally {
    select.disabled = false;
  }
};
function collectSetupPayload(form) {
  const fd = new FormData(form);
  const data = Object.fromEntries(fd);
  data.goals = fd.getAll("goals");
  data.objective_modifiers = fd.getAll("objective_modifiers");
  data.research_enabled = form.elements.research_enabled.checked;
  data.followup_rounds = Number(data.followup_rounds);
  data.rule_options = Object.fromEntries(Object.keys(ruleLabels).map(key => [key, form.elements[`rule_${key}`].checked]));
  for (const key of Object.keys(ruleLabels)) delete data[`rule_${key}`];
  try { data.initial = JSON.parse(data.initial); } catch { data.initial = {}; }
  data.seed = Number(data.seed);
  return data;
}
const fieldAborts = new Map();
async function streamSetupField(button, field, fieldName, onDone) {
  const form = $("setupForm");
  $("setupError").textContent = "";
  const payload = collectSetupPayload(form);
  if (!payload.goals.length && !String(payload.goal_details || "").trim()) {
    $("setupError").textContent = "Select at least one goal or enter additional objectives first.";
    return;
  }
  payload.field = fieldName;
  if (fieldAborts.has(fieldName)) fieldAborts.get(fieldName).abort();
  const controller = new AbortController();
  fieldAborts.set(fieldName, controller);
  button.disabled = true;
  button.textContent = "Generating...";
  field.value = "";
  try {
    const response = await fetch("/api/generate-setup-field", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload),
      signal: controller.signal,
    });
    if (!response.ok) {
      let msg = `Request failed (${response.status})`;
      try { const err = await response.json(); if (err?.error) msg = err.error; } catch {}
      throw new Error(msg);
    }
    if (!response.body) {
      field.value = (await response.text()).trim();
    } else {
      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      while (true) {
        const {done, value} = await reader.read();
        if (done) break;
        const text = decoder.decode(value, {stream: true});
        if (text) {
          field.value += text;
          field.scrollTop = field.scrollHeight;
        }
      }
      const tail = decoder.decode();
      if (tail) field.value += tail;
      field.value = field.value.trim();
    }
    if (field.value) {
      setupDirty = true;
      if (onDone) onDone();
    }
  } catch (e) {
    if (e.name !== "AbortError") $("setupError").textContent = e.message;
  } finally {
    if (fieldAborts.get(fieldName) === controller) fieldAborts.delete(fieldName);
    button.disabled = false;
    button.textContent = "Generate";
  }
}
$("generateCriteria").onclick = () => streamSetupField($("generateCriteria"), $("successCriteria"), "success_criteria");
$("generateRules").onclick = () => streamSetupField($("generateRules"), $("rulesInput"), "rules", () => { $("preset").value = "custom"; updateDiaryVoice(); });
$("generateGmNotes").onclick = () => streamSetupField($("generateGmNotes"), $("gmInstructions"), "gm_instructions");
$("setupDialog").addEventListener("close", () => { for (const c of fieldAborts.values()) c.abort(); fieldAborts.clear(); syncRoute("replace"); });
$("connectionDialog").addEventListener("close", () => syncRoute("replace"));
$("setupForm").onsubmit=async event=>{
  event.preventDefault(); $("setupError").textContent="";
  const data=Object.fromEntries(new FormData(event.target));
  if (!data.strategy_mode) delete data.strategy_mode;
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
for (const id of ["search","filter","yearFilter","observer","showDetails"]) $(id)?.addEventListener(id==="search"?"input":"change",()=>{limit=100;saveViewState();renderTimeline();});
$("observer").addEventListener("change",()=>renderProjects(state?.game));
$("orderButton").onclick=()=>{newestFirst=!newestFirst;$("orderButton").textContent=newestFirst?"Newest first ↓":"Oldest first ↑";limit=100;saveViewState();renderTimeline();};
$("moreButton").onclick=()=>{limit+=100;renderTimeline();};
for(const id of ["htmlExport","jsonExport"]) $(id).onclick=event=>{
  if(!state?.game){event.preventDefault();toast("Create an experiment first.");}
};
async function boot() {
  restoreControlsFromSession();
  applyRouteFromUrl(false, false);
  await refresh();
}
boot();
