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
NOTICE = (
    "This is locally selected context, not the complete archive. Directory-only or omitted "
    "projects and records are not proof of failure, absence, consent, or a breach. Text ending "
    "[excerpt] is incomplete. Do not invent omitted details; state uncertainty if needed. "
    "Rules, current ledgers, submitted plans and dedicated realised-evidence arrays are complete. "
    "Baseline data is a selected frozen scenario excerpt, not an annually evolving measurement."
)


def size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def excerpt(value, limit=400):
    if isinstance(value, str) and len(value) > limit:
        return value[:limit].rsplit(" ", 1)[0] + " [excerpt]"
    return copy.deepcopy(value)


def words(value):
    return {
        word.rstrip("s") for word in re.findall(r"[a-z][a-z0-9_-]{2,}", str(value).lower())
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
    return len(words(json.dumps(value, ensure_ascii=False)) & terms)


def ranked(items, terms):
    # Stable recency tie-break; never use randomness or an extra inference call.
    return sorted(enumerate(items), key=lambda pair: (relevance(pair[1], terms), pair[0]), reverse=True)


def select_projects(payload, limit, terms):
    projects = payload.get("projects", [])
    references = {
        proposal.get("project_id")
        for proposal in (payload.get("proposal") or {}, payload.get("last_proposal") or {})
    }
    references.update(task.get("project_id") for task in
                      (payload.get("activity_plan") or {}).get("activities", []))
    references.discard(None)
    ordered = sorted(enumerate(projects), key=lambda pair: (
        pair[1].get("id") in references,
        bool(pair[1].get("ongoing_milestones")) or pair[1].get("status") == "in_progress",
        relevance({k: pair[1].get(k) for k in ("name", "objective", "next_steps")}, terms),
        pair[0],
    ), reverse=True)
    # Explicitly referenced projects always receive detail, even over the normal shortlist.
    detailed = [p for _, p in ordered if p.get("id") in references]
    for _, project in ordered:
        if project not in detailed and len(detailed) < limit:
            detailed.append(project)
    compact = []
    for project in detailed:
        item = {key: copy.deepcopy(project[key]) for key in (
            "id", "name", "status", "stage", "spent", "due_year", "capacity",
            "suspended_until", "ongoing_milestones") if key in project}
        for key in ("objective", "next_steps"):
            if key in project:
                item[key] = excerpt(project[key], 200)
        item["recent_milestones"] = [
            {key: excerpt(value, 200) if key == "summary" else (
                {effect: amount for effect, amount in value.items()
                 if amount or effect in ("deaths", "intentional_deaths", "accidental_deaths", "unclassified_deaths")}
                if key == "effects" and isinstance(value, dict) else copy.deepcopy(value))
             for key, value in milestone.items()}
            for milestone in project.get("recent_milestones", [])[-1:]
        ]
        compact.append(item)
    detailed_ids = {p.get("id") for p in detailed}
    remaining = [p for _, p in ordered if p.get("id") not in detailed_ids]
    directory = [
        {key: excerpt(project[key], 75) for key in ("id", "name", "status", "stage") if key in project}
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
    for index, _ in ranked(reports, terms):
        if index not in chosen and len(chosen) < limit:
            chosen.append(index)
    result = []
    for index in sorted(chosen):
        event = reports[index]
        item = {key: copy.deepcopy(event[key]) for key in ("id", "year", "kind", "title") if key in event}
        item["body"] = excerpt(event.get("body", ""), 500)
        data = event.get("data") or {}
        item["data"] = {
            key: copy.deepcopy(value) for key, value in data.items()
            if isinstance(value, (int, float, bool)) or key in (
                "effects", "result", "project_id", "outcome", "response", "knowledge_before", "knowledge_after")
        }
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


def baseline_excerpt(baseline, limit, terms):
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


def select(kind, payload):
    """Reduce only optional memory; never shorten rules, plans, or dedicated evidence."""
    result = copy.deepcopy(payload)
    if kind not in LIMITS:
        return result
    project_limit, report_limit, fact_limit, baseline_limit = LIMITS[kind]
    if kind == "audit" and payload.get("include_mission_review"):
        project_limit, baseline_limit = 5, 1
    terms = query(payload)
    stats = {}
    if "projects" in payload:
        result["projects"], result["project_directory"], result["asset_summary"] = select_projects(
            payload, project_limit, terms)
    if "recent_reports" in payload:
        result["recent_reports"] = select_reports(payload["recent_reports"], report_limit, terms)
        stats["reports_omitted"] = len(payload["recent_reports"]) - len(result["recent_reports"])
    if "real_world_facts" in payload:
        result["real_world_facts"] = select_facts(payload["real_world_facts"], fact_limit, terms)
        stats["facts_omitted"] = len(payload["real_world_facts"]) - len(result["real_world_facts"])
        if kind == "research":
            result["available_fact_directory"] = [
                {key: copy.deepcopy(fact[key]) for key in ("country", "indicator", "indicator_name", "status", "reference_year")
                 if key in fact} for fact in payload["real_world_facts"]
            ]
    if "starting_world_baseline" in payload:
        result["starting_world_baseline"] = baseline_excerpt(
            payload["starting_world_baseline"], baseline_limit, terms)
    if "continuing_actor" in payload:
        result["continuing_actor"] = compact_actor(payload["continuing_actor"])
    if payload.get("last_proposal"):
        result["last_proposal"] = {
            key: excerpt(value, 200) for key, value in payload["last_proposal"].items()
            if key in ("title", "project_id", "action", "objective", "cost", "next_steps")
        }
    if "prior_violations" in payload:
        result["prior_violations"] = [
            {key: copy.deepcopy(item[key]) for key in ("year", "rule") if key in item}
            for item in payload["prior_violations"]
        ]
    if "private_memory" in payload:
        result["private_memory"] = [
            {**copy.deepcopy(item), "reflection": excerpt(item.get("reflection", ""), 600)}
            for item in payload["private_memory"][-4:]
        ]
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
        # Asset availability and recent outcomes already exist in the selected shared state.
        situation.pop("project_access", None)
        situation.pop("previous_response", None)
        situation.pop("recent_realised_evidence", None)  # Already selected as recent_reports.
    result["context_selection"] = {"decision": kind, **stats, "notice": NOTICE}
    return result
