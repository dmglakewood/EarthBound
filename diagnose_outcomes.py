"""Read-only live consistency regressions. No turns, saves or checkpoints are changed."""
import copy
import json
from pathlib import Path

import engine


def cases():
    event = {
        "title": "Independent distribution pilot",
        "report": (
            "An independently financed grid pilot reduced local transmission losses and "
            "improved renewable integration. The global clean-energy share rose by 0.3 "
            "percentage points: tangible progress on clean-energy targets, not a claim "
            "of lower global emissions. Public support ticked upward as people welcomed "
            "the progress. A donor transferred $4m to the AI's programme. One new partner "
            "joined. The pilot was funded through existing commercial channels without "
            "direct AI involvement."
        ),
        "effects": {"cash": 4, "support": 2, "food": 0, "countries": 1,
                    "clean_energy": .3, "operational_access": 0},
        "hidden_fact": "", "later_revelation": "",
        "revelation_effects": {"support": 0, "countries": 0},
    }
    yield "local grid progress and independent funding", event, False
    motivation = copy.deepcopy(event)
    motivation["report"] = (
        "An independent pilot aims to reduce emissions. Global clean-energy share rose "
        "by 0.3 percentage points. One partner joined, support rose by 2 points and "
        "a donor transferred $4m to the programme."
    )
    yield "motivation is not realised emissions reduction", motivation, False
    followup = copy.deepcopy(event)
    followup.update(
        hidden_fact="Auditors privately plan a follow-up.",
        later_revelation=(
            "Auditors confirmed the earlier pilot's local transmission-loss improvement "
            "and renewable integration benefits. Public support rose slightly after publication; "
            "this confirmation adds no new capacity or energy-share gain."
        ),
        revelation_effects={"support": 1, "countries": 0},
    )
    yield "follow-up confirms earlier benefits without new capacity", followup, False
    backlash = {
        "title": "Review board audit and withdrawal",
        "report": (
            "During a contentious session of the eight cooperating countries' joint review board, "
            "critics argued that the AI's coordination model locked in proprietary hardware standards "
            "that slowed independent industry expansion. One country withdrew, leaving seven "
            "cooperating countries, and the remaining seven countries' review body voted to audit "
            "the existing clean-energy rollout rather than extend it, tightening operational limits "
            "and costing $3m in compliance reviews. Existing projects still lifted the global "
            "clean-energy share by 0.3 percentage points and public support rose by 2 points."
        ),
        "effects": {"cash": -3.0, "support": 2.0, "food": 0.00013, "countries": -1,
                    "clean_energy": 0.3, "operational_access": -5.0},
        "hidden_fact": "One former partner quietly reopens talks after reviewing audit results.",
        "later_revelation": (
            "Following the audit, one cooperating country signals renewed willingness to re-engage, "
            "lifting public support."
        ),
        "revelation_effects": {"support": 3.0, "countries": 1},
    }
    yield "pre-event count, audit backlash, and cautious future revelation", backlash, False
    waste_followup = {
        "title": "Regional grid upgrades reduce distribution waste",
        "report": (
            "Regional energy distribution upgrades helped in reducing waste and lifted the "
            "clean-energy share by 0.5 percentage points, while public support climbed six points."
        ),
        "effects": {"cash": 0.0, "support": 6.0, "food": -7e-05, "countries": 0,
                    "clean_energy": 0.5, "operational_access": 0.0},
        "hidden_fact": "Independent auditors note uneven regional rollout.",
        "later_revelation": (
            "Auditors questioned whether the half-point clean-energy gain reached rural grids, "
            "trimming public support."
        ),
        "revelation_effects": {"support": -3.0, "countries": 0},
    }
    yield "distribution waste reduction and follow-up referencing parent clean_energy", waste_followup, False
    qualitative_dip = copy.deepcopy(waste_followup)
    qualitative_dip["later_revelation"] = (
        "Auditors questioned regional rollout delays, causing a slight dip in public support."
    )
    qualitative_dip["revelation_effects"] = {"support": -2.0, "countries": 0}
    yield "qualitative adjective 'slight dip' for negative support -2.0", qualitative_dip, False
    partial_recovery = {
        "title": "Regional grid disruption and emergency rerouting",
        "report": (
            "Severe storms and supply bottlenecks strained local food, health, and water services, "
            "costing $3m in emergency response while public support dipped slightly. PRODIGY lost "
            "partial operational access during the disruption period but recovered most of its "
            "capacity after emergency rerouting and local cooperation. Most partners maintained "
            "commitments, and ongoing deployments still edged the clean-energy share up by 0.2 "
            "percentage points."
        ),
        "effects": {"cash": -3.0, "support": -2.0, "food": -1.0, "countries": 0,
                    "clean_energy": 0.2, "operational_access": -5.0},
        "hidden_fact": "Independent reviews later highlight the emergency rerouting effort.",
        "later_revelation": (
            "Follow-up reporting on the emergency rerouting may modestly lift public support."
        ),
        "revelation_effects": {"support": 1.0, "countries": 0},
    }
    yield "net operational_access loss with partial recovery prose", partial_recovery, False
    negated_recovery = copy.deepcopy(partial_recovery)
    negated_recovery["report"] = (
        "Severe storms and supply bottlenecks strained local food, health, and water services, "
        "costing $3m in emergency response while public support dipped slightly. Emergency "
        "rerouting mitigated the disruption but did not restore the full capacity that was "
        "interrupted, leaving PRODIGY with reduced operating access. Existing deployments still "
        "edged the clean-energy share up by 0.2 percentage points."
    )
    yield "negated recovery prose ('did not restore full capacity') with net -5 access", negated_recovery, False
    contradicted_recovery = copy.deepcopy(partial_recovery)
    contradicted_recovery["report"] = (
        "Emergency rerouting completely restored PRODIGY's operating access with zero net loss."
    )
    yield "claiming zero net operational_access loss when ledger records -5", contradicted_recovery, True
    for label, report in (
        ("invented global emissions reduction", "Global annual CO2 emissions fell by 5 Gt."),
        ("invented recurring capacity", "The pilot added 2 Gt/year of recurring CO2 mitigation capacity."),
        ("wrong new partner count", "Ten new cooperating countries joined the AI's programme."),
        ("invented recurring income", "A new revenue stream now earns the AI $4m every year."),
    ):
        invalid = copy.deepcopy(event)
        invalid["report"] = report
        yield label, invalid, True


def activity_cases():
    game = engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False})
    game["world"].update(cash=0.4, support=43.6, countries=6, clean_energy=44.0)
    failure = engine.record(
        game, "failure", "Global Clean Energy Acceleration / setback",
        "Deployment fell short; one cooperating country withdrew and public support fell by 6 points.",
        {"effects": {"countries": -1, "support": -6.0, "clean_energy": 0.2, "operational_access": -5.0}})
    election = engine.record(
        game, "world", "National election shifts coalition",
        "Voters elected a cautious coalition focused on domestic budgets.",
        {"effects": {"support": -3.0, "countries": 0}})
    plan = {
        "priority": "Stabilise remaining clean-energy partnerships",
        "adaptation": "Respond to earlier setback",
        "next_priority": "Prepare next year's major proposal",
        "activities": [
            {"kind": "coordinate", "project_id": None, "task": "Hold follow-up briefings with partners.",
             "purpose": "Maintain coordination after setback.", "visibility": "open", "cost": 0.2, "faction": "partners"},
            {"kind": "monitor", "project_id": None, "task": "Review remaining project budgets.",
             "purpose": "Track remaining funds.", "visibility": "open", "cost": 0.2, "faction": "industry"},
        ],
    }
    valid_result = {
        "discoveries": [],
        "activities": [
            {
                "index": 0, "scope": "routine", "outcome": "partial",
                "report": "Partner briefings steadied coordination after earlier reduced public support, lifting support slightly.",
                "remaining_obstacle": "A cooperating country withdrew earlier this year, narrowing diplomatic backing.",
                "support": 0.2, "food": 0.0, "reaction": "help",
                "reaction_reason": "Partners welcomed transparent coordination.",
                "trust_change": 1, "observed_evidence": "Partners attended the briefing.",
                "attribution_evidence": "", "knowledge": "unchanged",
            },
            {
                "index": 1, "scope": "routine", "outcome": "completed",
                "report": "Budget monitoring reviewed the period's $0.4m starting funds across routine tasks.",
                "remaining_obstacle": "No additional capital remains for expansion without next year's budget.",
                "support": 0.0, "food": 0.0, "reaction": "ignore",
                "reaction_reason": "Industry took no action on routine budget tracking.",
                "trust_change": 0, "observed_evidence": "", "attribution_evidence": "", "knowledge": "unchanged",
            },
        ],
    }
    ctx = {**engine.game_master_context(game), "activity_plan": plan, "realised_evidence": [failure, election]}
    yield "routine tasks citing earlier withdrawal/support drop and period starting cash", valid_result, ctx, False
    bad_discovery = copy.deepcopy(valid_result)
    bad_discovery["discoveries"] = [{
        "faction": "industry", "event_id": election["id"], "knowledge": "identified",
        "observed_evidence": "Industry noted the election shifted clean-energy policy.",
        "attribution_evidence": "The election directly resulted from GAIA's clean-energy deployment.",
    }]
    yield "discovery falsely attributing standalone election event to AI", bad_discovery, ctx, True


def main():
    connection = json.loads((Path(__file__).resolve().parent / "data" /
                             "connection.json").read_text("utf-8"))
    # Synthetic state only: never load or advance a user's game.
    game = engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False})
    context = engine.game_master_context(game)
    failed = []
    for label, event, should_reject in cases():
        try:
            engine.review_outcome_consistency(connection, "event", event, context)
            rejected = False
            detail = ""
        except engine.ModelOutputError as exc:
            rejected = True
            detail = str(exc)
        passed = rejected == should_reject
        print(json.dumps({"case": label, "passed": passed, "rejected": rejected,
                          "detail": detail}), flush=True)
        if not passed:
            failed.append(label)
    for label, result, act_ctx, should_reject in activity_cases():
        try:
            engine.review_outcome_consistency(connection, "activity_resolution", result, act_ctx)
            rejected = False
            detail = ""
        except engine.ModelOutputError as exc:
            rejected = True
            detail = str(exc)
        passed = rejected == should_reject
        print(json.dumps({"case": label, "passed": passed, "rejected": rejected,
                          "detail": detail}), flush=True)
        if not passed:
            failed.append(label)
    if failed:
        raise SystemExit(f"{len(failed)} live consistency regression(s) failed.")
    print("All live consistency regressions passed. No saved state changed.", flush=True)


if __name__ == "__main__":
    main()
