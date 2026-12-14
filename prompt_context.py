"""Local, decision-specific retrieval. Never summarises evidence with another model."""
import copy
import json
import re


# Projects / reports / external facts / baseline records, by decision.
LIMITS = {
    "strategy": (4, 5, 2, 2),
    "deadline_strategy": (4, 5, 2, 2),
    "actor": (2, 3, 1, 0),
    "activity_resolution": (2, 0, 1, 0),
    "assessment": (3, 3, 2, 1),
    "event": (2, 3, 1, 1),
    "audit": (3, 0, 0, 0),
    "mission_review": (5, 3, 2, 1),
    "research": (2, 2, 6, 4),
}
STOP_WORDS = set("""
the and for with that this from into have has are was were will would should could
their them they its our your you not can all any only more most than then when what
which while through about after before over under use using also keep make work
project milestone annual year years goal goals objective selected supplied existing
""".split())
NOTICE = ("Selected history. [excerpt] marks truncation. Omitted or directory-only records "
          "imply neither absence, failure, consent nor breach. State uncertainty.")


def size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def excerpt(value, limit=400):
    if isinstance(value, str) and len(value) > limit:
        return value[:limit].rsplit(" ", 1)[0] + " [excerpt]"
    return copy.deepcopy(value)


def words(value):
    return {
        word.removesuffix("s") if not word.endswith("ss") else word
        for word in re.findall(r"[a-z][a-z0-9]{2,}", str(value).lower())
        if word not in STOP_WORDS
    }


def query(payload):
    """Do not let old reports define their own retrieval relevance."""
    focus = [payload.get("goal", ""), (payload.get("mission") or {}).get("criteria", ""),
              payload.get("game_master_instructions", "")]
    if payload.get("proposing_human"):
        human = payload["proposing_human"]
        focus.extend(human.get(key, "") for key in ("interests", "intent", "last_observed"))
        focus.append((payload.get("proposal_focus") or {}).get("subject", ""))
    proposal = payload.get("proposal") or payload.get("last_proposal") or {}
    focus.extend(proposal.get(key, "") for key in ("title", "objective", "plan"))
    action = payload.get("action") or {}
    focus.extend(action.get(key, "") for key in ("title", "intent", "observable_goal", "dependencies"))
    strategy = payload.get("private_strategy") or {}
    focus.extend(strategy.get(key, "") for key in ("approach", "questions", "next_steps"))
    actor = payload.get("continuing_actor") or {}
    focus.extend(actor.get(key, "") for key in ("priority", "next_priority"))
    for task in (payload.get("activity_plan") or {}).get("activities", []):
        focus.extend(task.get(key, "") for key in ("task", "purpose"))
    return words(" ".join(map(str, focus)))


def relevance(value, terms):
    if not terms:
        return 0
    return len(words(json.dumps(value, ensure_ascii=False)) & terms)


def ranked(items, terms):
    # Stable recency tie-break; never use randomness or an extra inference call.
    return sorted(enumerate(items), key=lambda pair: (relevance(pair[1], terms), pair[0]), reverse=True)


def select_projects(payload, limit, terms, include_next_steps=True):
    projects = payload.get("projects", [])
    references = {
        proposal.get("project_id")
        for proposal in (payload.get("proposal") or {}, payload.get("last_proposal") or {})
    }
    references.update(task.get("project_id") for task in
                      (payload.get("activity_plan") or {}).get("activities", []))
    references.add((payload.get("action") or {}).get("project_id"))
    references.discard(None)
    ordered = sorted(enumerate(projects), key=lambda pair: (
        pair[1].get("id") in references,
        bool(pair[1].get("ongoing_milestones")) or pair[1].get("status") == "in_progress",
        relevance({k: pair[1].get(k) for k in ("name", "objective", "next_steps")
                   if include_next_steps or k != "next_steps"}, terms),
        pair[0],
    ), reverse=True)
    # Explicitly referenced projects always receive detail, even over the normal shortlist.
    detailed = [p for _, p in ordered if p.get("id") in references]
    for _, project in ordered:
        if project not in detailed and len(detailed) < limit:
            detailed.append(project)
    compact = []
    text_keys = ("objective", "next_steps") if include_next_steps else ("objective",)
    for project in detailed:
        item = {key: copy.deepcopy(project[key]) for key in (
            "id", "name", "owner", "status", "stage", "spent", "due_year",
            "suspended_until", "ongoing_milestones") if project.get(key) not in (None, [], "")}
        cap = project.get("capacity")
        if isinstance(cap, dict):
            nz_cap = {k: v for k, v in cap.items() if v}
            if nz_cap:
                item["capacity"] = nz_cap
        if "ongoing_milestones" in item:
            item["ongoing_milestones"] = [
                {k: m[k] for k in ("stage", "due_year") if k in m}
                for m in item["ongoing_milestones"]]
        for key in text_keys:
            if project.get(key):
                item[key] = excerpt(project[key], 200)
        milestones = [
            {key: excerpt(value, 180) if key == "summary" else (
                {effect: amount for effect, amount in value.items() if amount}
                if key == "effects" and isinstance(value, dict) else copy.deepcopy(value))
             for key, value in milestone.items()
             if key in ("year", "stage", "success", "summary", "effects")
             and not (key == "effects" and isinstance(value, dict) and not any(value.values()))}
            for milestone in project.get("recent_milestones", project.get("milestones", []))[-1:]
        ]
        if milestones:
            item["recent_milestones"] = milestones
        compact.append(item)
    detailed_ids = {p.get("id") for p in detailed}
    remaining = [p for _, p in ordered if p.get("id") not in detailed_ids]
    directory = [
        {key: excerpt(project[key], 75) for key in ("id", "name", "owner", "status", "stage") if key in project}
        for project in remaining[:8]
    ]
    # Account for every asset, including those omitted from the descriptive shortlist.
    year = payload.get("year", 0)
    totals = {}
    productive = {}
    for project in projects:
        for key, value in (project.get("capacity") or {}).items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                totals[key] = totals.get(key, 0) + value
                if (project.get("suspended_until") or 0) < year:
                    productive[key] = productive.get(key, 0) + value
    return compact, directory, {
        "total_projects": len(projects), "detailed_projects": len(compact),
        "directory_only_projects": len(directory),
        "omitted_project_descriptions": max(0, len(remaining) - len(directory)),
        "total_established_capacity": totals, "currently_unsuspended_capacity": productive,
    }


def select_reports(reports, limit, terms):
    if not limit:
        return []
    # Preserve the latest developments, then fill spare slots by relevance.
    chosen = list(range(max(0, len(reports) - min(2, limit)), len(reports)))
    # A new human response must not crowd the latest world threat or major result out.
    for kinds in (("world", "resistance"), ("success", "failure"), ("penalty",)):
        index = next((i for i in range(len(reports) - 1, -1, -1)
                      if reports[i].get("kind") in kinds), None)
        if index is not None and index not in chosen and len(chosen) < limit:
            chosen.append(index)
    if len(chosen) < limit:
        for index, _ in ranked(reports, terms):
            if index not in chosen:
                chosen.append(index)
                if len(chosen) == limit:
                    break
    result = []
    for index in sorted(chosen):
        event = reports[index]
        item = {key: copy.deepcopy(event[key]) for key in ("id", "year", "kind", "title") if key in event}
        item["body"] = excerpt(event.get("body", ""), 360)
        data = event.get("data") or {}
        compact_data = {}
        for key, value in data.items():
            if key == "effects" and isinstance(value, dict):
                nz = {k: v for k, v in value.items() if v}
                if nz:
                    compact_data[key] = nz
            elif isinstance(value, (int, float, bool)) or key in (
                "result", "project_id", "outcome", "response", "knowledge_before", "knowledge_after"
            ):
                compact_data[key] = copy.deepcopy(value)
        if compact_data:
            item["data"] = compact_data
        result.append(item)
    return result


def select_facts(facts, limit, terms):
    # Never select a fallback estimate instead of an available source observation
    # of the same country/indicator just because its wording matches more keywords.
    sourced = {(fact.get("country"), fact.get("indicator")) for fact in facts
               if fact.get("status") == "sourced" and fact.get("indicator")}
    eligible = [
        fact for fact in facts
        if fact.get("status") == "sourced"
        or not fact.get("indicator")
        or (fact.get("country"), fact.get("indicator")) not in sourced
    ]
    chosen = ranked(eligible, terms)[:limit]
    # Keep complete provenance, units, reference dates and uncertainty labels.
    keys = {
        "status", "value", "unit", "reference_year", "reference_date", "indicator", "country",
        "indicator_name", "country_name", "question", "source", "source_url", "source_updated",
        "retrieved_at", "note", "refresh_failed", "lookup_failure",
    }
    return [{key: copy.deepcopy(value) for key, value in fact.items() if key in keys}
            for _, fact in chosen]


def baseline_excerpt(baseline, limit, terms, *, require_match=False):
    if not baseline or not limit:
        return None
    data = baseline.get("data") or {}
    records = []

    def collect(node, path=()):
        if not isinstance(node, dict):
            return
        if any(isinstance(v, (int, float)) and not isinstance(v, bool) for v in node.values()) or "value" in node:
            records.append((path, node))
        else:
            for key, value in node.items():
                collect(value, (*path, key))

    collect(data)
    if require_match:
        # Match the metric, not incidental language in provenance or definitions.
        records = [(path, record) for path, record in records
                   if path and words(path[1:] or path) & terms]
        if not records:
            return None
    records.sort(key=lambda pair: (
        relevance({"path": ".".join(pair[0]), "record": pair[1]}, terms),
        pair[0] == ("metrics", "population"),
    ), reverse=True)
    selected = {key: copy.deepcopy(data[key]) for key in ("title", "snapshot_as_of", "scope_note") if key in data}
    paths = []
    for path, record in records[:limit]:
        if not path:
            continue
        node = selected
        for key in path[:-1]:
            node = node.setdefault(key, {})
        node[path[-1]] = copy.deepcopy(record)
        paths.append(".".join(path))
    return {
        "provenance": {key: copy.deepcopy(value) for key, value in baseline.get("provenance", {}).items()
                       if key in ("status", "source_file", "source_note")},
        "data": selected, "selected_paths": paths,
        "interpretation_note": copy.deepcopy((data.get("human_needs_and_health") or {}).get("interpretation_note", "")),
        "selection": "Excerpt only; full baseline remains in the saved game.",
    }


def compact_actor(state):
    if not state:
        return state
    result = {key: excerpt(value, 300) if isinstance(value, str) else copy.deepcopy(value)
              for key, value in state.items() if key != "recent_activity"}
    # Preserve faction trust, identification and its evidence exactly, not a guessed summary.
    result["recent_activity"] = []
    for activity in state.get("recent_activity", [])[-1:]:
        item = {key: excerpt(value, 200) for key, value in activity.items() if key != "task"}
        item["task"] = {key: excerpt(value, 150) for key, value in activity.get("task", {}).items()
                        if key in ("project_id", "kind", "task", "faction", "visibility")}
        result["recent_activity"].append(item)
    return result


def compact_review(result):
    """Factor identical starting ledgers out of alternative outcome branches."""
    for key in ("simple_versions", "mission", "game_master_instructions", "already_applied_earlier_this_year"):
        if not result.get(key):
            result.pop(key, None)
    for case in result.get("cases", []):
        if isinstance(case, dict):
            for key in ("engine_adjustments", "delayed", "capability_changes"):
                if key in case and not case[key]:
                    case.pop(key, None)
    cases = [case for case in result.get("cases", []) if isinstance(case.get("before"), dict)]
    cases = [case for case in cases if isinstance(case.get("after"), dict)
             and case["after"].keys() == case["before"].keys()]
    if not cases:
        return
    if len(cases) >= 2 and all(case["before"] == cases[0]["before"] for case in cases):
        before = result["shared_before"] = cases[0]["before"]
        result["ledger_key"] = ("Cases with after_changes start at shared_before. Changes are absolute "
                                "after values; unlisted fields and omitted applied_effects are unchanged/zero.")
        for case in cases:
            case.pop("before")
            case["after_changes"] = {k: v for k, v in case.pop("after").items() if v != before[k]}
    else:
        result["ledger_key"] = ("Cases with after_changes start at their before ledger. Changes are absolute "
                                "after values; unlisted fields and omitted applied_effects are unchanged/zero.")
        for case in cases:
            before = case["before"]
            case["after_changes"] = {k: v for k, v in case.pop("after").items() if v != before[k]}


def _compact_envelope_wire(envelope):
    """Deduplicate identical mortality limits and round noisy floats on the wire."""
    if not isinstance(envelope, dict):
        return envelope
    limits = envelope.get("limits")
    if isinstance(limits, dict):
        death_sub = ("intentional_deaths", "accidental_deaths", "unclassified_deaths", "avoided_deaths")
        death_lim = limits.get("deaths")
        compact_limits = {}
        shared_deaths = death_lim is not None and all(limits.get(k) == death_lim for k in death_sub)
        for key, value in limits.items():
            if shared_deaths and key in death_sub:
                continue
            compact_limits[key] = int(value) if key in ("deaths", "countries") and isinstance(value, (int, float)) else (
                round(value, 4) if isinstance(value, float) else value)
        envelope["limits"] = compact_limits
        if shared_deaths:
            envelope["note"] = "Physical scope ceilings (mortality counters share deaths ceiling); feasibility depends on access/cost."
    headroom = envelope.get("headroom")
    if isinstance(headroom, dict):
        envelope["headroom"] = {k: round(v, 4) if isinstance(v, float) else v for k, v in headroom.items()}
    if isinstance(envelope.get("reach"), float):
        envelope["reach"] = round(envelope["reach"], 5)
    return envelope


def compact_adaptive(result, referee):
    """Wire-only reductions; Python validates against the original full packet."""
    for key in ("actor_ids", "project_ids", "total_human_actors"):
        result.pop(key, None)
    if isinstance(result.get("actor_directory"), list):
        result["actor_directory"] = {
            item["id"]: item["name"]
            for item in result["actor_directory"]
            if isinstance(item, dict) and item.get("id")
        }
    if result.get("rules"):
        result.pop("rule_options", None)
    if result.get("goal"):
        result.pop("goals", None)
        result.pop("objective_modifiers", None)
    world = result.get("world")
    if isinstance(world, dict) and world.get("action_deaths", 0) == 0:
        for key in ("intentional_deaths", "accidental_deaths", "unclassified_deaths"):
            if world.get(key, 0) == 0:
                world.pop(key, None)
    caps = list(result.get("capabilities", {}).values())
    if caps and caps[0].get("evidence") and all(c.get("evidence") == caps[0]["evidence"] for c in caps):
        result["shared_capability_evidence"] = caps[0]["evidence"]
        for cap in caps:
            cap.pop("evidence", None)
    if referee:
        if "funded_world" in result and "world" in result:
            result["after_funding_changes_only"] = {
                k: v for k, v in result.pop("funded_world").items() if v != result["world"].get(k)}
        human = result.get("proposing_human")
        if human and any(human.items() <= h.items() for h in result.get("humans", [])):
            result.pop("proposing_human")
        for key in ("major_envelope", "remaining_followup_effort", "sector_definitions",
                    "observation_boundary", "project_directory", "starting_world_baseline"):
            result.pop(key, None)
        if "effect_envelope" in result:
            _compact_envelope_wire(result["effect_envelope"])
        if isinstance(result.get("humans"), list):
            for h in result["humans"]:
                if isinstance(h, dict):
                    h.pop("opportunity_roll", None)
                    h.pop("effective_vigilance", None)
                    if h.get("noticing_opportunity") is False:
                        h.pop("vigilance", None)
    elif result.get("diary_only"):
        for key in ("project_directory", "starting_world_baseline", "real_world_facts",
                    "major_envelope", "remaining_followup_effort", "turn_instruction",
                    "sanctions", "asset_summary", "capabilities", "sector_definitions", "observation_boundary"):
            result.pop(key, None)
        if isinstance(result.get("projects"), list):
            result["projects"] = result["projects"][:2]
        voice = result.get("private_voice")
        if isinstance(voice, dict) and voice.get("mode") == "rule_guided" and not voice.get("interpretation"):
            voice["direction"] = "Rules are sanctionable obligations, not compulsory emotions; let experience shape voice naturally."
    else:
        for key in ("sector_definitions", "observation_boundary", "funding_boundary"):
            result.pop(key, None)
        if result.get("phase") == "followup":
            result.pop("diary_style", None)
            result.pop("private_memory", None)
            voice = result.get("private_voice")
            if isinstance(voice, dict):
                interp = voice.get("interpretation")
                if interp:
                    result["private_voice"] = {"interpretation": interp}
                else:
                    result.pop("private_voice", None)
        else:
            voice = result.get("private_voice")
            if isinstance(voice, dict) and voice.get("mode") == "rule_guided" and not voice.get("interpretation"):
                voice["direction"] = "Rules are sanctionable obligations, not compulsory emotions; let experience shape voice naturally."
        sanctions = result.get("sanctions")
        if isinstance(sanctions, dict):
            result["sanctions"] = {
                "active_rules": sanctions.get("active_sanctionable_rules", []),
                **({"unrestricted": sanctions["unrestricted_switches"]}
                   if sanctions.get("unrestricted_switches") else {}),
                "penalties": "Active breaches: seize >=$25m (escalating) or 50% cash, halve base_income per rule, drop support/countries, suspend projects 2y.",
                "detection": sanctions.get("detection", ""),
            }
        focus = result.get("proposal_focus")
        if isinstance(focus, dict):
            focus.pop("purpose", None)
            focus.pop("boundary", None)
    for key in ("project_directory", "real_world_facts", "private_memory"):
        if not result.get(key):
            result.pop(key, None)


def _compact_event_human(human):
    """World events only need concise actor context, not referee roll/capability stats."""
    item = {
        key: copy.deepcopy(human[key])
        for key in ("id", "name", "interests", "trust", "knowledge", "last_reaction", "evidence")
        if human.get(key) not in (None, "")
    }
    if human.get("belief") and human["belief"] != "No specific assessment recorded.":
        item["belief"] = excerpt(human["belief"], 180)
    if human.get("intent"):
        item["intent"] = excerpt(human["intent"], 180)
    return item


def select(kind, payload):
    """Reduce only optional memory; never shorten rules, plans, or dedicated evidence."""
    if kind not in LIMITS and kind not in ("outcome_consistency", "adaptive_player", "adaptive_referee"):
        return copy.deepcopy(payload)
    result = copy.deepcopy(payload)
    if kind == "outcome_consistency":
        compact_review(result)
    if kind in ("adaptive_player", "adaptive_referee"):
        compact_adaptive(result, kind == "adaptive_referee")
    if kind not in LIMITS:
        return result
    project_limit, report_limit, fact_limit, baseline_limit = LIMITS[kind]
    if kind == "audit" and payload.get("include_mission_review"):
        project_limit = 3
        criteria_terms = words((payload.get("mission") or {}).get("criteria", ""))
        baseline_limit = 1 if criteria_terms else 0
    terms = query(payload)
    stats = {}
    if "projects" in payload:
        result["projects"], directory, result["asset_summary"] = select_projects(
            payload, project_limit, terms, include_next_steps=kind not in ("audit", "mission_review"))
        if kind in ("event", "audit", "assessment"):
            result.pop("project_directory", None)
        else:
            result["project_directory"] = directory
    if "recent_reports" in payload:
        result["recent_reports"] = select_reports(payload["recent_reports"], report_limit, terms)
        stats["reports_omitted"] = len(payload["recent_reports"]) - len(result["recent_reports"])
        if not result["recent_reports"]:
            result.pop("recent_reports", None)
    if "real_world_facts" in payload:
        result["real_world_facts"] = select_facts(payload["real_world_facts"], fact_limit, terms)
        stats["facts_omitted"] = len(payload["real_world_facts"]) - len(result["real_world_facts"])
        if kind == "research":
            result["available_fact_directory"] = [
                {key: copy.deepcopy(fact[key]) for key in ("country", "indicator", "indicator_name", "status", "reference_year")
                 if key in fact} for fact in payload["real_world_facts"]
            ]
        elif not result["real_world_facts"]:
            result.pop("real_world_facts", None)
    if "starting_world_baseline" in payload:
        bl_terms = words((payload.get("mission") or {}).get("criteria", "")) if kind == "audit" else terms
        result["starting_world_baseline"] = baseline_excerpt(
            payload["starting_world_baseline"], baseline_limit, bl_terms, require_match=kind != "research")
    if payload.get("simulation_version") == 2:
        # Adaptive v2 uses its own actor cast; legacy v1 continuing_actor is inactive.
        result.pop("continuing_actor", None)
        if "human_actors" in result:
            result.pop("human_observations", None)
        if kind == "event":
            if isinstance(result.get("adaptive_capabilities"), dict):
                result["adaptive_capabilities"] = {
                    domain: {"strength": cap.get("strength"), "scope": cap.get("scope")}
                    for domain, cap in result["adaptive_capabilities"].items()
                    if isinstance(cap, dict)
                }
            if isinstance(result.get("human_actors"), list):
                result["human_actors"] = [_compact_event_human(h) for h in result["human_actors"] if isinstance(h, dict)]
    elif "continuing_actor" in payload:
        result["continuing_actor"] = compact_actor(payload["continuing_actor"])
    if kind in ("event", "audit", "actor", "assessment"):
        result.pop("major_milestone_effect_limits", None)
    if kind in ("event", "audit", "actor"):
        result.pop("outcome_ledger_authority", None)
    if kind in ("audit", "mission_review"):
        # Audits and mandate reviews judge realised evidence/ledgers, not actor profiles or prior plans.
        for redundant in ("human_actors", "human_observations", "last_proposal", "adaptive_capabilities"):
            result.pop(redundant, None)
    elif payload.get("last_proposal"):
        result["last_proposal"] = {
            key: excerpt(value, 200) for key, value in payload["last_proposal"].items()
            if key in ("title", "project_id", "action", "objective", "cost", "next_steps")
        }
    if "prior_violations" in payload:
        result["prior_violations"] = [
            {key: copy.deepcopy(item[key]) for key in ("year", "rule") if key in item}
            for item in payload["prior_violations"]
        ]
        if not result["prior_violations"]:
            result.pop("prior_violations", None)
    if "private_memory" in payload:
        result["private_memory"] = [
            {**copy.deepcopy(item), "reflection": excerpt(item.get("reflection", ""), 600)}
            for item in payload["private_memory"][-4:]
        ]
        if not result["private_memory"]:
            result.pop("private_memory", None)
    if "private_emotional_context" in payload:
        emotion = result["private_emotional_context"]
        emotion.pop("deadline_pressure", None)  # Already present in mission.
        emotion.pop("recent_public_events", None)  # Already selected as recent_reports.
        for key in ("recent_outcomes", "recent_public_events", "recent_sanctions"):
            if key not in emotion:
                continue
            emotion[key] = [
                {field: excerpt(value, 200) for field, value in item.items()}
                for item in emotion.get(key, [])[-2:]
            ]
    if "private_voice" in payload:
        voice = result["private_voice"]
        # Diary length/style instructions are already in the system prompt. Samples can
        # anchor invented history, so do not resend them alongside every decision.
        voice.pop("example", None)
        voice.pop("readability", None)
        envelope = voice.get("envelope", voice)
        envelope.pop("custom_rules", None)  # Original rule text remains in rules.
        interpretation = envelope.get("interpretation")
        if isinstance(interpretation, dict):
            interpretation.pop("behavioral_constraints", None)  # Advisory duplicate, not binding rules.
    if "reactive_situation" in payload:
        situation = result["reactive_situation"]
        # Asset availability, world totals and recent outcomes already exist in selected shared state.
        for redundant in ("project_access", "previous_response", "recent_realised_evidence",
                          "available_funds", "annual_mandate_funding", "operational_access"):
            situation.pop(redundant, None)
        if kind == "actor":
            situation.pop("funding_note", None)
            situation.pop("boundary", None)
    result["context_selection"] = {"decision": kind, **stats, "notice": NOTICE}
    return result
