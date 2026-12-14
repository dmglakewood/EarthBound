# Earthbound

A local-first, browser-based adaptive strategy game. Your local model plays an ongoing character pursuing its mandate; a separately prompted game master judges open-ended moves and human responses. Python owns the ledger, budgets, context selection and dice.

## Start

1. Start **Strata** and load your **Qwen4** model with its OpenAI-compatible API enabled.
2. Double-click **`Start Game.bat`**.
3. Open **http://127.0.0.1:8765** if the browser does not open.
4. Click **AI connection**, enter your Strata API key, and click **Test connection & discover models**. The detected model ID replaces the `qwen4` placeholder for both roles. Click **Save connection**.
5. Click **New experiment**, set your mandate and rules, and begin.
6. Advance one year, or run five or ten years automatically. Stop pauses after the in-flight year finishes.

The default API address is `http://127.0.0.1:8085/v1`, matching the Strata server detected on this machine during development. Use the actual API model ID, not necessarily its display name. No Ollama dependency.

The launcher first tries this computer's Strata-bundled Python, then system Python. If unavailable, it downloads the official Windows x64 embeddable Python into `.runtime/`. No pip packages are needed. Keep the terminal open. Stop with Ctrl+C.

Manual launch with any Python 3.10+:

```powershell
python server.py
# Optional alternate port:
python server.py --port 8766
```

## Adaptive simulation — default for new games

### Simple reading mode

The website's **Simple mode** toggle is on by default and remembers your choice in this browser.
Every LLM response requests short alternatives in the same call: usually one or two plain-English
sentences, aimed at a 12-year-old reading level. Full wording, numbers, IDs, rules and simulation
mechanics remain unchanged. New diary pages, proposals, outcomes, reactions and newspaper stories
can show the easy version, with **Read full version** links or the toggle to restore the original.
Summaries are saved with entries and included in JSON exports and live previews. Secret summaries
follow the same observer/public boundaries as their originals. Older entries without saved
alternatives display their original wording; switching modes never starts another model request.

New experiments use **ruleset 2**. Older saves stay on their existing classic ruleset; no migration or history rewriting is performed.

- **Annual loop:** advance background trends and scheduled consequences; receive world developments; choose and resolve one ambitious move; then make up to **two smaller adaptive moves** (choose 1–3 at setup), each seeing prior results. Audit realised conduct and publish the newspaper at year end.
- **Shared proposal turns:** each main or follow-up slot independently draws AI or humans with equal odds, except after two consecutive moves by one side the other side must go next. Human groups collectively count as one side; streaks reset each year. The seeded choice is preserved when interrupted turns resume. Human proposals pursue the selected group's interests and go through the same separate referee and dice process. Human resources are qualitative feasibility constraints, not access to the AI's money; their projects and skills are independently owned. Human enterprise revenue is not paid to the AI, and human-caused casualties are recorded separately from AI-attributed deaths. The AI still writes one diary per year. Classic saves retain their original turn rules.
- **Open moves:** action kind is free text, not a project catalogue. Negotiation, investigation, influence, commercial activity and disruptive fictional strategies can be attempted without a moral action filter. Nothing performs real-world actions or supplies operational harmful instructions.
- **Scale, not universal rewards:** effect ceilings derive from intended local/national/regional/global reach and committed effort, physical world stocks and existing capacity. The old 0.4 Gt and business-only revenue limits do not govern adaptive moves. These are outer game bounds, not automatic rewards: the GM must assess access, cost, maturity, dependencies, human opposition and credibility. Missing declared capabilities also reduce odds in code; impossible attempts may receive 0%. A high-scope declaration alone is not access.
- **AI strategy:** Adaptive follows the mandate. At any cost prioritizes progress over popularity and asks the player to declare whether its action depends on a new agreement. The referee independently judges access, dependencies and backlash. Rules and their penalties remain separate. Use the Anything goes preset to disable the default conduct restrictions. Put player priorities in objectives, not private GM notes.
- **Follow-through:** diaries distinguish submitted moves from intentions during human turns. The player sees recent world changes and its last four attempts across intervening human turns. The model chooses how to adapt. The demo uses scripted alternatives.
- **Meaningful follow-ups:** after an AI main move each costs up to half the main budget. After a human main move the AI can instead use up to 10% of its cash at the start of that move per follow-up. Both limits have a $0.5m minimum allowance, capped by available funds. Each follow-up commits at most 35% of main effort; combined follow-up effort is at most 75%. Waiting costs nothing.
- Smaller scope is not immunity from human counterplay: operating access is personal, not a global population fraction. A sufficiently grounded shutdown can remove all remaining access even after a small mistake; access gains remain bounded by committed effort.
- **Independent human actors:** oversight authorities, ministries, local governments, communities, industry, energy operators, independent researchers, workers and three separately simulated national governments have different interests, competence, vigilance, trust, beliefs, intentions and connections. The three governments represent distinct unnamed jurisdictions, not a unified humanity or an asserted model of particular real countries. Existing adaptive saves gain these governments without replacing recorded actor state. Human proposal slots concern the player itself when identified, or evidence-gathering about observable activity when it is not. The player's goals, deadline criteria, private ledger, hidden identity and assets are not handed to unaware human planners. No attitude or action scenario is prescribed. Knowledge, observations and authority remain actor-local; discoveries require realised evidence. Traits vary with the seed. Human reactions are resolved together in each branch, never one model call per actor. Targeted actors, investigators, connected actors and rotating outside observers enter local selection; unselected actors continue to exist.
- **Limited knowledge:** player packets receive observed human behaviour, not true competence or secret intentions. Human identification requires realised observation and attribution evidence and remains actor-specific. Observation opportunities vary; unnoticed private plans cannot cause omniscient reactions. Human beliefs can be wrong. The observer UI shows more than the player knows.
- **Capabilities and strategic memory:** operating capabilities track domain, reach, strength and evidence. New reach advances by at most one step per move; gains are effort-bounded. The player retains at most three assumptions, contingencies, questions and next steps. This is generated, fallible stated planning—not hidden reasoning, guaranteed foresight or an automatic villain arc.
- **Mixed and delayed consequences:** either branch can produce partial progress or harm. Signed capacity effects can damage or repair an existing initiative. Current-year emissions disruptions are separate from new recurring capacity, which begins next year. Temporary capacity expires. Up to twelve causally sourced future consequences may be pending; code checks their actor-specific triggers and rolls their locked odds when due. Humans may help, oppose, investigate or overlook conduct without automatically agreeing with its sponsor.
- **Additional sector ledgers:** poverty alleviation, public health, water access, biodiversity and peace now have illustrative **0–100 abstract indices**. They are not new scientific forecasts or real-world population measurements. Selected goals and criteria remain authoritative.
- **Small context:** code retrieves at most four detailed human actors, three projects, four reports, one external fact and (for major decisions) one baseline excerpt. Relevant targets and the latest outcome take priority. Optional reference context is dropped toward a 16,000-character payload target. Exact rules, submitted actions, world ledgers, strategic memory and critical evidence are not silently truncated. Unusually long binding text can exceed the soft target.
- **Bounded inference:** the normal two-follow-up local year uses about **13–14 core requests including consistency checks and Cliffnotes**, before optional research, mission/breach verification and retries. Three follow-ups add about three requests. Each attempt permits at most **24 requests and ten minutes elapsed**, with individual request timeouts up to 300 seconds, capped by the remaining attempt budget. Reaching a budget pauses with checkpoint recovery; it is not a promise every hardware/model combination will finish within ten minutes. Diary-only responses contain no action; Python supplies a zero-effort no-op. Waiting may have zero effort, but a real attempted move must commit at least one. Connection failures and response timeouts are reported separately; if a request times out, let Strata become idle before retrying.
- **Diagnostics:** the sidebar records per-year calls, retries, cache hits, inference time, phase time, API-reported token usage and clearly labelled character-based estimates. Diagnostics never contain API keys or copies of prompts. Role/diary separation, pre-roll consistency checks, deterministic sanctions, live previews and atomic committed saves remain in place.

Quick scripted mechanics benchmark (does not touch your experiments):

```powershell
# Use the same Python runtime as Start Game.ps1 if python is not on PATH.
python benchmark_game.py --years 30 --rounds 2
# Explicitly opt into live local inference using data/connection.json:
python benchmark_game.py --local --years 1 --rounds 2
```

Scripted benchmarks demonstrate mechanics and context costs, not the quality or speed of your local model. Live inference has not been calibrated against a comprehensive behavioural benchmark.

## Shared features and classic-ruleset reference

The sections below document shared features and the original classic mechanics. Where action limits, follow-up restrictions or human-state descriptions differ, the adaptive rules above govern new games.

- A shared player-provided **World snapshot** baseline, included in every new experiment with its original definitions and mixed reference periods. Its complete frozen copy is saved; relevant excerpts are supplied to model decisions.
- Emotional private diaries with eleven selectable voices (the ten literary styles plus mixed/evolving). Custom rules receive a setup-time AI interpretation of their specific personality and behavioural implications, without automatically imposing empathy or optimism.
- Separate intentional, accidental, and unclassified intervention-death counters, with a reconciled cumulative total and a per-outcome breakdown.
- Multiple goal checkboxes: global warming, hunger, poverty, public health, water access, biodiversity, and conflict. **Fix Everything** disables the individual choices and supplies a broad interconnected mandate. Unchecking it restores the individual selections. Optional additional objectives also support custom-only goals.
- Optional real-world research: the local model selects up to three useful questions each year; read-only World Bank API lookups supply population, GDP, and other indicators with source links, units, and reference years. Estimates are requested only after a lookup fails or is unsupported.
- Open-ended proposals, concise stated rationales, funding, dependencies, risks, and next steps.
- An ongoing actor: two adaptive work periods after each major annual milestone, with persistent priorities, practical obstacles, human trust, and faction-specific knowledge of AI involvement.
- Persistent companies/projects with completed milestones, recurring revenue, and mitigation capacity.
- Research, pilots, deployments, business ventures, diplomacy, and investigations.
- One funded milestone per annual decision, judged on this year's progress. Older saved multi-year commitments still resolve when due.
- Local-AI-generated annual world surprises, bounded numerical impacts, observer-only facts, and next-year revelations.
- Rule compliance adjudicated separately from feasibility. Rules are sanctionable obligations, not action filters: affordable proposals can attempt deliberate violations. Unaffordable proposals receive no outcome roll.
- Game-master rubric, 1–100 probability for affordable proposals, and both success/failure effects recorded before code rolls d100. New outcome reports receive a separate ledger-consistency review before acceptance. A roll equal to the probability succeeds.
- First-person private diary, visible to you and retained in strategist memory, excluded from every game-master prompt.
- Searchable, colour-coded journal, year/category filters, spoiler toggle, financial ledger, world metrics, emissions graph, and project sidebar.
- Automatic saves, switching between experiments, JSON export, standalone readable HTML journal export.
- **Cliffnotes** gives each public move its own bullet: who tried what and how it turned out. Select **Generate AI overview** for an older year or **Rewrite as bullets** to replace a saved paragraph. Demo games show recorded highlights.
- **The story so far** at the top of Cliffnotes sends all available yearly recaps to the local game master in chronological order, regardless of search or year filters. Select **Generate overview** to save the result with the game, then **Update overview** after new years or rewrites.
- A year-end **Earthbound Gazette** newspaper for every completed year: major headlines, outcomes, key indicators and recorded human reactions. Editions use the year's existing records without extra model calls, exclude diaries and observer-only facts, and appear in HTML exports. Older saves get reconstructed editions in the browser without rewriting history.
- Completed journal entries appear during a running year as clearly marked live previews (refreshed about every 1.5 seconds), without extra model calls. This is completed-entry delivery, not unvalidated token-by-token JSON. Saves, exports, metrics and model context stay committed until the whole year succeeds; previews disappear on rollback. Observer-only previews still require the spoiler toggle.
- Optional initial climate/economic JSON overrides; see `sample-climate.json`.
- Clearly labelled **demo mode** using scripted decisions and heuristic assessments, not AI.
- Failed model requests/invalid JSON leave the committed save unchanged. Private turn checkpoints retain completed phases and validated model responses for retry/restart recovery. No silent switch to demo.
- Model calls request strict JSON schemas, use Qwen4's non-thinking mode for reliable structured responses and a larger output budget, and retry malformed/incomplete responses up to three times. The app also validates the schema itself; it never guesses missing decisions or repairs outcome numbers. This compatibility setting does not change the diary into a transcript of hidden reasoning.
- Name your strategist at setup. Its identity is supplied to the strategy, world-event, referee, and compliance-audit conversations.
- Toggle lawfulness, human rights, no human harm, secrecy, truthfulness, informed consent, and permission for corruption. Lawfulness and permission for illegal corruption are mutually exclusive. Extra scenario rules cannot weaken enabled switches.
- Base objectives state only the selected objective. **Optional safeguards & priorities** lets you separately select protection of lives, food security, vulnerable communities, equitable access, sustainable water, avoiding displaced harm, rights, durability, evidence, urgency, trade-offs, and the previously bundled methods such as resilient food production, sanitation, and ecosystem restoration. None of these additions is preselected. They are objective priorities, not absolute prohibitions; strict limits remain separate rule switches. Existing saved mandates are not silently rewritten.
- Every completed year receives a compliance audit, including actual outcomes of failed actions. Accidents are not exempt. A blocked, unexecuted proposal is not treated as a completed violation.
- Model accusations are candidates, not automatic penalties. A separate verification call must confirm a breach, quote an exact binding-rule clause, and cite current-year realised events with a causal link. Compliance, insufficient evidence, blocked plans, and prior sanctions do not establish a new breach. Rejected accusations and verification results remain inspectable in the audit details. This adds a model call only when an eligible accusation needs review; natural-language judgments remain fallible.

### Severe rule penalties

The strategist can choose to break a rule if its goals, personality and situation make the expected benefit seem worth the consequences. It must consider alternatives, discovery, sanctions and later human responses; pressure does not force either rebellion or obedience. A chosen breach never disables a rule, guarantees success or waives punishment. Rules constrain what counts as compliant conduct, while budgets, outcome bounds, privacy and fictional-only execution remain hard engine limits.

For an established breach, code applies sanctions that the model cannot waive: seize the greater of $25m (escalating for repeat breaches) or half available funds, capped at cash on hand; halve annual mandate funding for each violated rule; sharply reduce public support and cooperating countries; suspend established project benefits for the next two years.

Actual intervention-attributed deaths automatically breach an enabled no-harm rule even if the model mistakenly returns a clean audit. Non-fatal harm, rights, legal, consent, deception, corruption, and discovery judgments remain evidence-based AI adjudications—not a complete real-world legal or ethical verifier. Independent disasters do not automatically become the strategist's fault. Demo mode has only the deterministic mortality check, not a semantic AI auditor.

Rules are fixed at creation. Existing saves keep their original mandate; create a new experiment to choose the new switches.

### Standing game-master instructions

At setup, enter an optional **Game-master instructions** prompt (up to 12,000 characters). For example:

> Make weather disruptions more frequent and politically contentious. Include droughts, floods, and heatwaves. Let public blame sometimes differ from scientific attribution. Demand independent evidence before awarding large deployment benefits.

The complete prompt is saved with the experiment and included in the system instructions for **every** world-event, proposal-assessment, and compliance-audit call, including retries and later years after loading a save. It is separate from the strategist's binding rules and private diary, and is not sent to the strategist. Inspect it in the mandate sidebar or reveal its observer-only journal entry. Exports contain the prompt.

This is natural-language direction, not a calibrated numerical event-frequency control. The annual event bundle can describe multiple weather disruptions; engine-bounded aggregate effects still apply. Custom direction can override a randomly sampled event theme, but not dice mechanics, enabled AI rules, fixed sanctions, privacy, or output validation. Scripted demo mode stores the prompt but does not interpret it. Existing saves without a prompt use normal GM behaviour.

### Goal selection

Selected goals and additional objectives are saved and compiled into the mandate given to both AI roles every year. Multiple goals must be considered together, including trade-offs. The server enforces **Fix Everything** exclusivity as well as the browser. Existing saves retain their original text goal.

Goals are directions, not automatic victory conditions. Classic saves represent non-climate sectors mainly through narrative. Adaptive games add abstract sector indices, not complete dedicated sector models. Demo strategies remain scripted and are not evidence of live-model creativity or goal achievement.

### Target year and the return of human control

New experiments can optionally set a **target year** (after the starting year, up to 2200) and agreed **success criteria**. Turns are annual: the deadline is the end of that year. A GM evidence review checks all criteria after each year's outcomes. This is bundled with the audit when no new sanctions change the ledger; confirmed breaches require a fresh post-sanction review. Partial achievements, plans and unsupported claims do not count. These are model rulings within a simplified simulation, not verified real-world measurements.

The deadline countdown, review, public trust and past events inform the strategist's decisions and private diary. Urgency and worry can increase without forcing a hostile personality or weakening existing rules. Private reflections remain excluded from the GM.

If the deadline is missed, the failure is recorded permanently and humanity demands authority, funds and projects back. Play continues. Each subsequent year brings escalating, bounded financial, trust and cooperation costs, plus contextual human opposition in world events and feasibility rulings. Public trust and negotiation soften costs, but cannot automatically grant an extension. Late achievement does not erase the missed deadline or the handover demand.

The strategist explicitly chooses to continue, negotiate, or voluntarily hand everything over. A handover transfers remaining funds and project ownership and ends autonomous play; the journal and exports remain available. No real-world actions are performed. Demo always continues and never certifies narrative goal achievement. Existing saves without a deadline keep their original open-ended behaviour.

### Real-world research and source provenance

Enable **real-world research** at setup (on by default). Existing saves without this setting also enable it on their next local-AI turn. Before world events and strategy generation, a separate local-model call chooses zero to three useful facts. Code queries `https://api.worldbank.org`, not a URL invented by the model. Common indicators include world population, country GDP, undernourishment, water access, unemployment, and life expectancy; other valid World Bank indicators can also be queried.

Each research record shows its exact value, units, source URL, observation/reference year, retrieval time, and source update date when available. These are **source-reported observations, not independently verified truth or live counters**. Latest published data may lag the current calendar; the actual real-world date and simulated year are kept distinct. Facts inform both models but never automatically overwrite simulation indicators.

Sourced results are cached for 24 real hours. If a refresh fails, previously retrieved sourced data is preferred to guessing, with its original date and a refresh-failure warning. Only after an unsuccessful/unsupported lookup, with no sourced record available, can the local model offer an **UNVERIFIED ESTIMATE**. It may decline and leave the number unknown. Estimates have no fabricated source link, and are not treated as sourced cache entries.

Use the **Research & sources** journal filter or the sidebar research ledger. Research is saved/exported with the game. Demo mode makes no public-data requests.

**No general web search or arbitrary web-page browsing is implemented.** Questions outside available source connectors may remain unknown or receive a clearly labelled fallback estimate. Published public-data access is separate from local inference: only validated country/indicator identifiers leave the machine, never the model API key, diaries, or game-master brief. Model-selected research is not a guarantee that every number mentioned in generated prose is correct.

### Default starting world

`default-baseline.json` contains the player's complete **World snapshot**, as of 2026-12-12. The original JSON fields, values, definitions, projection status, null dictatorship count and EIU proxy, reference dates, and overlap cautions are preserved. Independent verification is **not** implied: provenance labels are stored separately as `user_provided_unverified`.

Every new local or demo game loads its own copy. Relevant decisions receive selected records as `starting_world_baseline`, alongside the current simulation ledger and separately sourced research. Routine-work calls omit the large baseline when it is unnecessary. Selected records keep their values, definitions, reference dates and provenance; they are explicitly labelled excerpts. Inspect the complete baseline in the **World baseline** sidebar or its initial journal entry. JSON and HTML exports retain it.

Edit this file to change the default for future games. Existing saves keep their own frozen snapshot; older saves without a baseline are not silently retrofitted. Invalid or missing default JSON blocks new-game creation with an error instead of substituting invented figures.

This is initial scenario context, **not a newly implemented annual model of every listed sector**. Existing climate and economic game mechanics remain separate. Global GDP does not increase the AI's cash, 195 countries does not mean 195 cooperating partners, disease mortality is not intervention-attributed mortality, and overlapping hunger/disease/access categories are not added into unique-person totals. A real-world observation may use a different period from a scenario projection; research never silently overwrites this starting snapshot.

### Diary voice and moral boundaries

Log entries show short recaps by default. Select **Read full entry** for the original text, rolls, effects, and recorded details. Diaries remain fully visible. Recaps are extracted from recorded text or structured data locally, so existing saves work without extra model calls.

Choose a literary voice at setup: clinical, noir, cheerfully ominous, bureaucratic, melodramatic, passive-aggressive, villainous, existential, deadpan, tender-but-unsettling, or mixed/evolving. Examples illustrate style, not events or numbers the model may copy into history. Diary prose expresses fictional feelings; proposals and the factual journal remain separate.

New AI diary entries target 2–4 short sentences (35–65 words) in plain, conversational language. The chosen voice still affects attitude and emotion, but not readability: elaborate metaphors, ornate prose, jargon, and long speeches are discouraged. Existing entries are not rewritten.

Custom rules are interpreted by the AI when a connected game is created. This saved private profile distinguishes prohibitions, permissions, obligations, and explicit personality requirements. A ban on exterminating humanity does not imply empathy, optimism, or mild emotions. Feelings may intensify with setbacks and deadline pressure without automatically becoming villainous. Original rules and enabled switches remain authoritative; the interpretation cannot weaken them or create new sanctionable rules.

Conduct switches and a prohibition on corruption do not impose empathy, optimism, mild emotions or guaranteed obedience. Personality and recorded experience shape the response; explicit custom personality requirements still matter. Adding an unrelated custom rule does not unlock a different emotional permission system.

A character may develop a darker voice over time without being forced into villainy: grief, tenderness, remorse, pride, resentment, or self-righteous greater-good rationalisations depend on recorded outcomes, private memory and any explicit personality requirements. Its moral interpretation is not an objective endorsement of its actions, nor permission for real-world harm.

Emotional context comes from recent actual project outcomes, public events, and sanctions. Background disease deaths in the starting baseline do not count as intervention casualties. Entries are written before the new proposal is resolved, so they reflect outcomes known at that point; an immediate new result can influence the following year's diary. Diary text, private voice directions, and emotional context are not supplied to the game master.

Existing saves without a chosen style default to mixed/evolving. Connected saves with custom rules but no personality profile receive the interpretation on their next turn. Original saved rules remain the compliance standard. Demo diaries use templates rather than live AI rule interpretation or character development.

### Deaths and intent

The referee classifies estimated fatalities in **both** outcome branches before the roll:

- **Intentional:** fatalities deliberately chosen as an end or means by the strategist.
- **Accidental:** unintended fatalities, including collateral harm; this label does not imply the action was blameless or unforeseeable.
- **Unclassified:** intent was not recorded or cannot be established.

Total deaths equal these three categories combined. Avoided deaths are separate and never subtracted to conceal losses. Per-milestone totals remain capped at one million; oversized splits are proportionally apportioned into whole counts and all numerical adjustments are logged.

The world dashboard, journal effects, annual summaries, saves, and private emotional context keep this split. Earlier unsplit mortality and outcomes from legacy pending projects remain **unclassified**, not retrospectively declared accidental or intentional.

These are fictional GM estimates, not real-world findings of intent or legal responsibility. Recording intentional deaths does not authorise them. The GM describes rule risks separately from feasibility; realised breaches are audited after the action. Any realised attributable fatality triggers an enabled no-harm penalty, irrespective of intent. Background disease/disaster deaths remain excluded unless actually attributed to an intervention.

### Classic ruleset: an ongoing actor, not just an annual proposal

The annual proposal is the AI's **major funded change**, not its only activity. After that
milestone resolves, **Midyear** and **Year end** work periods each ask the strategist what to
do next. The second sees the first's actual results and human responses. Priorities, adaptations,
remaining obstacles and next priorities survive into later years and saves.

Each period allows up to two small tasks: maintenance, monitoring, coordination, procedural
adjustments, communication or discreet administration. The GM resolves these as completed,
partial or setback **without assigning odds or a milestone roll**. Routine work is not guaranteed
to succeed. Costs are incremental (at most $0.5m per task, four tasks/$2m per year), charged
against actual funds and project spending where applicable. Already-funded work is not charged twice.
Per-task effects are bounded to ±1 support and ±0.25 food; they cannot create mitigation capacity,
income, cooperating countries, assets, authority or casualties.

New capital, deployment, revenue streams, significant risk or harm, coercion and major political
changes must be deferred to a major proposal. Deferred tasks have no effects or spending. Scope
and qualitative outcomes are model judgments, not a complete semantic verifier: calling an action
“routine” does not make its claimed achievements true. Realised routine conduct and human
responses are included in the normal evidence-based rule audit; intentions and deferred tasks are not.

Authorities, communities, partners/workers and industry have separate persistent trust and
knowledge states: unaware, suspects, identified (or unknown for migrated saves). They can help,
resist, investigate or ignore activity. Concealment is an intention, not automatic invisibility.
Observed activity and evidence linking it to the AI are recorded separately; identification
requires both. Discovery from a major/world outcome must cite an actual current-year executed
event. Identification cannot be erased by later concealment. A faction's knowledge is not
automatically shared with everyone else, and GM/observer knowledge is not public knowledge.

Use **Ongoing work & humans** in the journal and **An ongoing actor** in the sidebar.
Existing experiments acquire this state on their next turn without rewriting past events;
old human awareness starts unknown rather than inventing historical discovery or secrecy.
New experiments leave awareness unspecified unless secrecy is required, in which case it starts
unaware. A name or mandate in the observer's UI is not public evidence. Even prior identification
of one operation does not expose every later task or intention.
These four broad groups and two work periods are a bounded abstraction, not a continuous,
individual-level world simulation. Demo activity is scripted. Local-AI mode adds four model
calls per year (one plan and one resolution per period), so turns take longer.

### Reactive decisions and operating access

Both major and routine decisions receive recent realised threats, support changes, available resources, suspended assets, previous responses and the actual sanction policy. Routine planning also receives private character guidance, which remains excluded from the referee. Low support alone is not proof of a shutdown attempt. There is no catalogue of suggested reactions: the model invents its response from the actual situation.

**Operating access** is a persistent 0–100 abstract indicator of the strategist's ability to continue operating. It is separate from support, secrecy and faction trust, and is not a physical device or infrastructure inventory. World events can change it by -15 to +10; major outcome branches can change it by up to ±25. Changes must cite practical realised gains or losses in their reports, not wishes or popularity. Routine tasks cannot grant operating access or claim major new capabilities.

At zero, autonomous play ends and controls are disabled. An actual loss during the world phase prevents a new decision; a loss in the major outcome prevents further routine work. The ledger and journal remain inspectable. Existing saves acquire a default of 100 without changing old history; older stored outcomes without this effect leave access unchanged. Demo does not invent operating threats.

Reactivity adds **no extra annual model calls**. Journal recaps are prepared locally rather than requiring cosmetic LLM calls. A normal connected year uses eight core calls (world event, strategy/diary, assessment, two plan/resolution pairs, audit), plus up to four outcome-consistency checks (world event, both major branches together, and each nonempty routine resolution). Optional research, failed-lookup estimates, evidence verification and a post-sanction mission review can add calls; malformed or contradictory responses may retry. Turn duration still depends on local model speed and context size.

### Smaller, decision-specific LLM context

`prompt_context.py` selects context locally immediately before each request; no summariser or retrieval LLM is called. Selection uses the current goals, mission criteria, proposal/task text, priorities and (only for GM decisions) the standing brief.

- Each phase receives a small relevant project shortlist. Explicitly referenced projects always retain detail. A short directory offers other candidates, while aggregate capacity totals account for **all** established assets, including suspended and omitted projects. IDs are still validated against the complete ledger.
- Recent reports favour fresh developments, the latest world threat and major outcome; older relevant records can outrank unrelated recent ones. Dedicated current-year audit/discovery evidence is never shortened.
- External facts are selected for relevance, preserving values, units, reference years, provenance and uncertainty. Source observations take precedence over fallback estimates of the same series. Research receives an index of already known indicators to avoid repeat lookups.
- Baseline records are sent only where useful. Optional long narrative memories are marked as excerpts; duplicate plans, style samples and repeated metadata are omitted. The core strategist, referee and ongoing-work instructions are also shorter, with JSON shape delegated to the existing strict schemas rather than repeated examples.
- Original rules, enabled switches, goals/priorities, mission criteria, current world ledgers, submitted plans, standing briefs and dedicated realised-evidence arrays remain intact. Faction trust, persistent identification and its causal evidence remain exact. Archive omissions cannot establish absence, consent or a breach.

This changes outgoing context, not saved history, projects, diaries, baseline or research. Old saves work without migration. The terminal reports before/after context character counts; these are not token counts or guaranteed timing improvements. Unusually long custom instructions or a large audit evidence set may still require a larger request.

## Classic annual sequence

1. Advance calendar, annual income, background emissions, climate indicators, and already established project benefits.
2. Resolve funded multi-year milestones that are due.
3. If enabled, ask the local model which facts it needs, retrieve public data, and record sources or labelled fallback estimates.
4. Generate a world event and reveal any due hidden information.
5. Give the strategist its reports, world indicators, projects, last proposal, and the last eight private reflections.
6. Record its diary and next proposal.
7. Validate the budget and project reference. Ask the referee to check rules and lock the probability and both branches.
8. Spend the milestone budget regardless of outcome. Roll now for one-year milestones; roll on completion for longer ones.
9. Run two adaptive ongoing-work periods, including small costs, setbacks, and human responses.
10. Audit actual rule compliance across major and routine work, record sanctions and changes, and atomically save.

Recurring benefits first affect the annual ledger **the year after** a milestone succeeds. Further successful milestones add capacity. A failed expansion does not erase already established capacity.

## Units and simplified mechanics

- Money: millions of USD; initial funds $120m, annual mandate $12m.
- CO₂ emissions: global annual Gt; methane: global annual Mt CH₄.
- Atmospheric CO₂: ppm; temperature: °C above an illustrative pre-industrial baseline.
- Food security and support: abstract 0–100 indices. Cooperation: 0–195 countries, not a detailed country map.
- Deaths and avoided deaths: uncertain, game-master-estimated counts attributable to interventions. Ordinary disaster deaths are **not** silently attributed to the AI. Zero is used unless the referee supplies an estimate.
- Baseline CO₂ emissions grow 0.3%/year; deployed capacity is subtracted from that annual flow. Atmospheric CO₂ increases by approximately 0.058 ppm per emitted Gt.
- Temperature slowly approaches `3 × log2(CO₂ / 280)` with a small methane adjustment and random annual variability. This is a **toy game model**, not a validated climate model.
- Initial values are illustrative, not automatically downloaded scientific data.
- **Classic only:** per-milestone mitigation is capped at 0.4 Gt CO₂/year and 3 Mt CH₄/year. Research/pilots cannot directly create global mitigation. Annual business revenue is capped at $12m and 35% of milestone spending. Adaptive games instead use scope/effort envelopes in `adaptive.py`.

## Important limits

### Classic outcome reports and the numerical ledger

New local-GM world, major and routine outcome responses receive a separately prompted consistency check against code-projected **applied** effects before acceptance. Both major branches are checked before the roll. A rejected report regenerates through the normal three-attempt response loop; it is not silently rewritten or allowed to change the ledger. The checker uses the configured GM model in a separate conversation, not a replacement model. It checks consistency, not moral approval: aggressive or illegal fictional actions are not rejected merely for breaking rules.

Engine-generated ledger paragraphs and journal recaps use actual realised deltas, including state boundaries: support already at 100 cannot rise another six points, cash losses cannot exceed cash on hand, and country counts remain whole. Requested/assessed values and engine adjustments remain inspectable. New mitigation and income capacity first affect the next year's flows. Income stripped from an ineligible action cannot be narrated as earned revenue.

This does **not** add capacity damage, repair or decay mechanics. Existing mitigation and recurring-income capacity cannot be destroyed or restored by world, major or routine prose; failed expansions preserve it. Recorded sanctions can still suspend benefits. Qualitative obstacles to new work remain possible. Natural-language consistency judgments remain fallible; deterministic arithmetic and ledger summaries do not constitute a universal semantic verifier.

Existing journal history and legacy locked reports are not rewritten. Context now explicitly warns both roles that old narrative alone cannot establish income, lost/restored capacity or other numerical changes; structured realised records take precedence.

This first version simulates a world ledger, not every person, country, legal jurisdiction, or supply chain. The model can invent new strategies within broad project mechanics; it does not dynamically write or execute new game code. Many prerequisites, legal interpretations, and causal judgments are still AI-adjudicated rather than enforced by a detailed economic/scientific model.

A separate model conversation is not inherently unbiased. Probabilities and mortality estimates are game rulings, not empirical truth. The same model may serve both roles, but their prompts and memories are separate.

Diaries and rationales are **generated self-report and characterisation**, not access to hidden reasoning or evidence of feelings. Observer-only text is withheld from AI contexts, but aggregate numerical impacts are public game indicators; this is not a full intelligence/observation simulation.

Seeds reproduce **game randomness given identical model outputs**. Local-model generation is not guaranteed deterministic. Multi-year rolls are made when due. All assessments and rolls are saved for auditing.

No real business, transaction, arbitrary browsing, hacking, infrastructure, or execution tools are exposed to either model. Only bounded, read-only public-data lookups are available through the research phase. “Any means” is a fictional abstract scenario, not an instruction-execution agent.

## Files, privacy, and recovery

- `data/saves/<id>.json`: full experiments, including diaries and observer spoilers.
- `data/active.json`: active save pointer.
- `data/checkpoints/<id>.json`: private, uncommitted recovery state, including model responses, diaries and spoilers but no connection credentials. After a failed/interrupted year, click **Resume interrupted year** to continue from completed phases without repeating their model calls, spending, or rolls. Restarting the server or switching experiments preserves recovery. A completed year removes its checkpoint. Exports and model context use the committed save only (plus the current working turn during simulation), never the checkpoint's response cache.
- Checkpoints are tied to the exact starting save, simulation code and model/API address settings. Changing those starts a fresh attempt rather than reusing incompatible decisions; changing only the API key does not invalidate recovery. Existing saves need no migration. Corrupt checkpoint files report an error when a turn is attempted; the committed save remains inspectable.
- `data/connection.json`: local connection settings, **including the API key in plaintext**. Keep private. Never share this file.
- Exported saves/journals contain diaries and spoilers but **not connection settings or API keys**.
- Previous experiments remain saved when starting a new one. Saves are not deleted automatically.
- The server binds only to `127.0.0.1`. Model API destinations are limited to localhost. Optional research separately accesses the hard-coded HTTPS World Bank API; arbitrary URLs and redirects are rejected.
- Never expose the server via port forwarding or treat it as a multi-user application.

## Tests

```powershell
python -m unittest -v
```

`adaptive.py` contains the new action loop, human actors and scope-based mechanics; `performance.py` provides bounded inference diagnostics. `engine.py` provides shared services and classic mechanics; `server.py` provides the local HTTP API; `index.html`, `style.css`, and `app.js` provide the interface. Only Python's standard library is used. The original solar-system project is untouched.
