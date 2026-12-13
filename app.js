"use strict";
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let state = null, newestFirst = true, limit = 100, autoRemaining = 0, requesting = false, version = "", storyVersion = "", pollTimer, pendingTurn = null;
let recordTab = "story";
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
  "world","diary","success","failure","blocked","delayed_attempt","penalty","resistance","mission","summary","hidden"
]);
const openStoryKinds = new Set([
  "world","diary","success","failure","blocked","delayed_attempt","penalty","resistance","mission","hidden"
]);
const icons = {world:"◈",diary:"✎",proposal:"↗",assessment:"⚖",success:"✓",failure:"×",blocked:"⊘",finance:"$",summary:"◷",system:"◉",hidden:"◇",project:"⋯",audit:"⚖",penalty:"!"};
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
    return `<div class="metric" title="${esc(tip)}"><span class="metric-label">${title}</span><div class="metric-value">${value}<span class="metric-unit">${unit}</span></div><span class="metric-change ${color}">${prev ? `${delta > 0 ? "↑" : delta < 0 ? "↓" : "—"} ${fmt(Math.abs(delta),key === "temperature" || key === "emissions" ? 2 : 1)} vs. last year` : "Starting point"}</span></div>`;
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
function cleanMoveTitle(title) {
  return String(title || "").replace(/^(?:Major move|Follow-up)\s*\/\s*/i, "");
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
function reactionsBlockHtml(reactions) {
  if (!reactions || !reactions.length) return "";
  const items = reactions.map(r => {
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
function eventHtml(event, reactionsByMove) {
  if (event.kind === "summary") return newspaperHtml(event);
  const d = event.data || {};
  const aiName = state?.game?.ai_name || "GAIA";
  const cardClass = event.kind === "hidden" ? "observer-fact" : event.kind+(event.kind==="research" && d.status==="estimate"?" estimate":"");
  const effectEntries = d.effects ? Object.entries(d.effects).filter(([,v])=>typeof v === "number" && v !== 0) : [];
  const effects = effectEntries.length ? `<div class="effects">${effectEntries.map(([k,v])=>{
    const good = negativeIsGood.has(k) ? v < 0 : v > 0;
    return `<span class="effect-chip ${good?"good":"bad"}">${esc(human(k))}: ${esc(fmtEffect(k,v))}</span>`;
  }).join("")}</div>` : "";
  const recordedDetails=Object.keys(d).length?`<details class="raw-data"><summary>Technical details &amp; raw numbers</summary><div class="data-block">${dataHtml(d)}</div></details>`:"";
  const cleanBody = String(event.body || "").replace(/\n\nRecorded ledger:.*$/s, "");
  const liveBanner = event.live_preview ? '<div class="preview-label">LIVE UPDATE · saving when this year finishes</div>' : "";

  if (event.kind === "diary") {
    const diaryDate = `<div class="diary-dateline">LOG ENTRY · ${esc(event.year)} · ${esc(aiName)}</div>`;
    return `<article class="event diary${event.live_preview ? " live-preview" : ""}">${liveBanner}${diaryDate}<p>${esc(cleanBody || event.body)}</p>${recordedDetails}</article>`;
  }

  if (openStoryKinds.has(event.kind)) {
    const isMove = event.kind === "success" || event.kind === "failure";
    const proposer = d.proposer || d.action?.proposer;
    const moveName = proposer?.name || aiName;
    const phaseLabel = d.phase === "Major move" ? `${moveName}’s big move` : d.phase === "Follow-up" ? `${moveName}’s follow-up` : (labels[event.kind] || event.kind);
    const outcomeTag = event.kind === "success" ? " · Succeeded" : event.kind === "failure" ? " · Fell short" : event.observer_only ? " · Secret" : "";
    const tag = `<span class="event-tag"><span>${icons[event.kind] || "·"}</span>${esc(phaseLabel)}${esc(outcomeTag)}</span>`;
    const title = isMove ? cleanMoveTitle(event.title) : event.title;
    const action = d.action;
    const triedBlock = isMove && action?.intent
      ? `<div class="story-block"><span class="story-kicker">WHAT ${esc(moveName.toUpperCase())} TRIED${action.cost > 0 ? ` · $${fmt(action.cost,1)}m` : ""}</span><p>${esc(action.intent)}</p></div>`
      : "";
    const rollStrip = rollStripHtml(d);
    const conclusionHeading = isMove || d.roll !== undefined
      ? `<span class="story-kicker">${event.kind === "delayed_attempt" ? "WHAT WAS ATTEMPTED" : "CONCLUSION"}</span>`
      : "";
    const failedFollowonNote = event.kind === "delayed_attempt" && d.conclusion
      ? `<div class="story-block"><span class="story-kicker">CONCLUSION</span><p>${esc(d.conclusion)}</p></div>`
      : "";
    const linked = isMove && reactionsByMove ? (reactionsByMove.get(event.id) || []) : [];
    const reactionsHtml = reactionsBlockHtml(linked);
    const bodyBlock = `<div class="story-block">${conclusionHeading}<p>${esc(cleanBody || event.body)}</p></div>`;
    const bodyOrder = event.kind === "delayed_attempt"
      ? `${bodyBlock}${rollStrip}${failedFollowonNote}`
      : `${triedBlock}${rollStrip}${bodyBlock}`;
    return `<article class="event story-open ${esc(cardClass)}${event.live_preview ? " live-preview" : ""}">${liveBanner}${tag}<h3>${esc(title)}</h3>${bodyOrder}${effects}${reactionsHtml}${recordedDetails}</article>`;
  }

  const rollStrip = rollStripHtml(d);
  const rationale = event.kind === "proposal" ? `<div class="rationale"><b>WHY THIS MOVE</b>${esc(d.rationale || d.observable_goal || "")}</div>` : "";
  const full=`<p>${esc(cleanBody || event.body)}</p>${d.status==="sourced"?sourceLink(d.source_url):""}${rationale}${rollStrip}${effects}${recordedDetails}`;
  const proposing = d.proposer ? ` · ${d.proposer.name}` : "";
  const heading=`<span class="event-tag"><span>${icons[event.kind] || "·"}</span>${esc(labels[event.kind] || event.kind)}${esc(proposing)}${event.observer_only ? " · SECRET" : ""}</span><span class="event-title">${esc(event.title)}</span>`;
  const summaryRecap = event.overview && !event.overview.startsWith("Recorded ledger:") ? `<span class="event-recap">${esc(eventRecap(event))}</span>` : "";
  const content=event.kind==="research"?`<details class="event-expansion" data-event-id="${esc(event.id || "")}"><summary><span class="event-tag">${esc(labels.research)}</span><span class="event-title">${esc(event.title)}</span></summary><div class="event-full">${full}</div></details>`:`<details class="event-expansion" data-event-id="${esc(event.id || "")}"><summary>${heading}${summaryRecap}${effects}<span class="entry-show">Read more</span><span class="entry-hide">Show less</span></summary><div class="event-full">${full}</div></details>`;
  return `<article class="event ${esc(cardClass)}${event.live_preview ? " live-preview" : ""}">${liveBanner}${content}</article>`;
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
  const stories = edition.stories.map((s,i)=>{
    const clean = String(s.body || "").replace(/\n\nRecorded ledger:.*$/s, "");
    return `<section class="paper-story${i===0?" paper-lead":""}"><div class="paper-kicker">${esc(s.section)}</div><h3>${esc(s.headline)}</h3><p>${esc(clean || s.body)}</p></section>`;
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
  renderRecordHeader(game);
  $("moreButton").classList.add("hidden");
  if (!game) {
    $("entryCount").textContent = "";
    $("timeline").innerHTML = `<div class="empty-state"><div class="empty-icon">◉</div><h3>No script. Just a starting point.</h3><p>Give your local AI a mandate, then follow its companies, coalitions, discoveries, and difficult decisions.</p><button class="primary" id="emptyStart">Create your first experiment ↗</button></div>`;
    $("emptyStart").onclick = () => openDialog("setupDialog"); return;
  }
  const query = $("search").value.toLowerCase(), filter = recordTab === "story" ? $("filter").value : "all", year = $("yearFilter").value;
  const showDetails = $("showDetails")?.checked;
  const showObserver = $("observer").checked;
  const allEvents = storyEvents();
  const reactionsByMove = new Map();
  for (const ev of allEvents) {
    if (ev.kind !== "human_response") continue;
    if (ev.observer_only && !showObserver) continue;
    const moveId = ev.data?.activity_event_id;
    if (!moveId) continue;
    if (!reactionsByMove.has(moveId)) reactionsByMove.set(moveId, []);
    reactionsByMove.get(moveId).push(ev);
  }
  let events = allEvents.filter(e => {
    if (e.observer_only && !showObserver) return false;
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
    return !query || `${e.title} ${e.overview || ""} ${e.body} ${JSON.stringify(e.data)}`.toLowerCase().includes(query);
  });
  $("entryCount").textContent = `${events.length} entries`;
  const years = [...new Set(events.map(e=>e.year))].sort((a,b)=>newestFirst ? b-a : a-b);
  events = years.flatMap(y => {
    const yearEvents = events.filter(e=>e.year===y);
    return newestFirst ? yearEvents.reverse() : yearEvents;
  });
  const visible = events.slice(0,limit);
  const groups = [...new Set(visible.map(e=>e.year))];
  const expanded=new Set([...$("timeline").querySelectorAll(".event-expansion[open]")].map(el=>el.dataset.eventId));
  const empty = recordTab === "diary" ? ["No journal pages yet.", "Diary posts will appear here as the AI lives through each year."] : recordTab === "ledger" ? ["No financial records yet.", "Income, spending, and penalties will appear here as the experiment unfolds."] : recordTab === "proposals" ? ["No proposals yet.", "The AI’s proposed moves will appear here as it makes decisions."] : ["No matching entries.", "Try another year, category, or search term."];
  const attachReactions = recordTab === "story" && !showDetails;
  $("timeline").innerHTML = groups.length ? groups.map(y=>`<section class="year-group"><div class="year-heading"><strong>${y}</strong><span>${y === game.initial.year ? "THE BEGINNING" : `YEAR ${y-game.initial.year}`}</span></div>${visible.filter(e=>e.year===y).map(e=>eventHtml(e, attachReactions ? reactionsByMove : null)).join("")}</section>`).join("") : `<div class="empty-state"><h3>${query || year !== "all" ? "No matching entries." : empty[0]}</h3><p>${query || year !== "all" ? "Try another year or search term." : empty[1]}</p></div>`;
  for(const details of $("timeline").querySelectorAll(".event-expansion"))
    if(details.dataset.eventId && expanded.has(details.dataset.eventId))details.open=true;
  $("moreButton").classList.toggle("hidden", visible.length >= events.length);
}

function renderRecordHeader(game) {
  const showDetails = $("showDetails")?.checked;
  const titles = {story: showDetails ? "Full step-by-step log" : "The story highlights", diary:`${game?.ai_name || "The AI"}’s diary`, ledger:"Money & budget", proposals:"Plans & moves"};
  const descriptions = {
    story: showDetails
      ? "Showing every recorded step, including funding receipts, odds checks, skill updates, and individual reactions."
      : "",
    diary:"Private diary entries written by your AI each year.",
    ledger:"All amounts are in millions of dollars ($m). Charts show full saved history.",
    proposals:"AI moves and independent human responses to the player or unexplained activity. Turns are 50/50; after two in a row, the other side goes next. Streaks reset yearly.",
  };
  $("recordTitle").textContent = titles[recordTab];
  $("recordEyebrow").textContent = {story:"YEAR BY YEAR", diary:"AI DIARY", ledger:"FOLLOW THE MONEY", proposals:"BEFORE THE ROLL"}[recordTab];
  $("recordDescription").textContent = descriptions[recordTab];
  $("recordDescription").classList.toggle("hidden", !descriptions[recordTab]);
  $("filter").classList.toggle("hidden", recordTab !== "story");
  if ($("showDetails")) $("showDetails").closest("label").classList.toggle("hidden", recordTab !== "story");
  $("search").placeholder = {story:"Search the story…",diary:"Search AI diary…",ledger:"Search money records…",proposals:"Search plans…"}[recordTab];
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
  const projects = game?.projects || [];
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
    const sim=game.simulation, strategy=sim.strategy, perf=game.performance;
    $("actorStatus").textContent=`1 main proposal + up to ${sim.followup_rounds} follow-ups each year (${sim.rounds_completed} moves so far). AI and humans share turns; neither side gets more than two in a row.`;
    const capBars = Object.entries(sim.capabilities || {}).map(([key, cap]) => {
      const pct = Math.max(0, Math.min(100, Number(cap.strength) || 0));
      return `<div class="cap-row" title="${esc(cap.evidence || "")}"><div class="cap-head"><span>${esc(domainNames[key] || human(key))}</span><small>${fmt(pct,0)}/100 · ${esc(cap.scope)}</small></div><div class="cap-bar"><div style="width:${pct}%"></div></div></div>`;
    }).join("");
    const nextSteps = (strategy.next_steps || []).length ? `<ul>${strategy.next_steps.map(s=>`<li>${esc(s)}</li>`).join("")}</ul>` : "";
    $("actorAgenda").innerHTML=`<p>${esc(strategy.approach)}</p><div class="cap-list">${capBars}</div><details><summary>AI’s next steps &amp; notes</summary>${nextSteps || '<p class="muted">None recorded yet.</p>'}${dataHtml({assumptions:strategy.assumptions,contingencies:strategy.contingencies,questions:strategy.questions})}</details>`;
    $("humanRelationships").innerHTML=Object.values(sim.humans).map(h=>
      `<div class="faction-item"><h4>${esc(h.name)}</h4><p class="muted">${esc(h.interests)}</p><p>Trust: <strong>${fmt(h.trust,0)}/100</strong> · ${esc(reactionLabels[h.last_reaction] || h.last_reaction)} · ${esc(knowledgeLabels[h.knowledge] || h.knowledge)}</p><details><summary>Behind-the-scenes details</summary>${dataHtml({belief:h.belief,intent:h.intent,evidence:h.evidence,player_observation:h.last_observed})}</details></div>`).join("");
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
  const resumable = state.recovery?.game_id === game?.id && state.recovery.turn === game?.turn + 1;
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
const recordTabs = [...document.querySelectorAll("[data-record-tab]")];
function selectRecordTab(button) {
  recordTab = button.dataset.recordTab;
  for (const tab of recordTabs) {
    tab.setAttribute("aria-selected", String(tab === button));
    tab.tabIndex = tab === button ? 0 : -1;
  }
  $("recordPanel").setAttribute("aria-labelledby",button.id);
  limit = 100;
  renderTimeline();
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
$("autoButton").onclick=()=>{
  if(autoRemaining) {autoRemaining=0;render();return;}
  autoRemaining=5; advance();
};
$("autoTenButton").onclick=()=>{
  autoRemaining=10; advance();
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
for (const id of ["search","filter","yearFilter","observer","showDetails"]) $(id)?.addEventListener(id==="search"?"input":"change",()=>{limit=100;renderTimeline();});
$("orderButton").onclick=()=>{newestFirst=!newestFirst;$("orderButton").textContent=newestFirst?"Newest first ↓":"Oldest first ↑";limit=100;renderTimeline();};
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
