"""Annual start-of-year game-master scenario rolls (d100).

Python owns the probability table, world-state modifiers, cooldowns, d100 dice
rolls, severity tiers, and bounded shock effect envelopes. The world-event GM
narrates triggered shocks and chooses concrete deltas within those bounds.
"""
from __future__ import annotations

import math
import random

import adaptive


MAX_ACTIVE_PER_YEAR = 2

BASE_EVENT_LIMITS = {
    "cash": (-5, 12),
    "support": (-8, 6),
    "food": (-6, 4),
    "countries": (-2, 3),
    "clean_energy": (0, 0.5),
    "operational_access": (-15, 10),
}


def _warming_bonus(world, rate):
    return round(max(0.0, float(world.get("temperature", 1.45)) - 1.4) * rate)


def _deficit_bonus(world, key, threshold, rate, cap):
    if key not in world:
        return 0
    return min(cap, round(max(0.0, threshold - float(world[key])) * rate))


SCENARIOS = (
    {
        "id": "major_storm",
        "name": "Major storm",
        "category": "climate",
        "base_chance": 11,
        "max_chance": 26,
        "cooldown_years": 1,
        "cooldown_mode": "halve",
        "chance_bonus": lambda w: _warming_bonus(w, 6.0),
        "brief": (
            "Extreme cyclone, hurricane, or super-storm system battering coastal cities, "
            "ports, grids, and farmland."
        ),
        "limits": {
            "moderate": {"food": (-8, 4), "cash": (-8, 12), "water": (-6, 2),
                         "biodiversity": (-5, 2), "poverty": (-4, 2)},
            "severe": {"food": (-11, 4), "cash": (-12, 12), "water": (-9, 2),
                       "biodiversity": (-7, 2), "poverty": (-6, 2), "support": (-10, 6)},
        },
        "demo": {
            "moderate": (
                "Major storm batters coastal ports and farmland",
                "A powerful cyclone tears through coastal infrastructure, disrupting shipping, "
                "damaging water systems, and forcing emergency response spending. "
                "Background disaster losses are not counted as deaths caused by the AI.",
                {"food": -4.0, "cash": -3.5, "water": -3.0, "poverty": -2.0, "support": -1.5},
            ),
            "severe": (
                "Super-storm devastates coastal cities and supply corridors",
                "A record-intensity storm surge floods major ports, wipes out regional harvests, "
                "and triggers steep emergency outlays across affected nations. "
                "Background disaster losses are not counted as deaths caused by the AI.",
                {"food": -7.5, "cash": -6.5, "water": -5.5, "biodiversity": -4.0,
                 "poverty": -3.5, "support": -3.0},
            ),
        },
    },
    {
        "id": "drought",
        "name": "Severe drought",
        "category": "climate",
        "base_chance": 10,
        "max_chance": 26,
        "cooldown_years": 1,
        "cooldown_mode": "halve",
        "chance_bonus": lambda w: _warming_bonus(w, 7.0),
        "brief": (
            "Prolonged multi-region drought scorching key breadbaskets, draining reservoirs, "
            "and pushing up food prices."
        ),
        "limits": {
            "moderate": {"food": (-9, 4), "water": (-8, 2),
                         "biodiversity": (-5, 2), "poverty": (-5, 2)},
            "severe": {"food": (-13, 4), "water": (-12, 2), "biodiversity": (-7, 2),
                       "poverty": (-7, 2), "support": (-10, 6)},
        },
        "demo": {
            "moderate": (
                "Severe drought shrinks harvests across key breadbaskets",
                "Failed rains dry up reservoirs and cut grain yields across major farming regions, "
                "raising food prices and squeezing water access. "
                "Background disaster losses are not counted as deaths caused by the AI.",
                {"food": -5.5, "water": -5.0, "poverty": -2.5, "biodiversity": -2.0, "support": -2.0},
            ),
            "severe": (
                "Historic multi-region drought triggers food and water crunch",
                "A punishing, prolonged drought parches rivers and collapses staple harvests, "
                "forcing water rationing and deepening hardship in vulnerable regions. "
                "Background disaster losses are not counted as deaths caused by the AI.",
                {"food": -9.0, "water": -8.0, "poverty": -4.5, "biodiversity": -4.0, "support": -3.5},
            ),
        },
    },
    {
        "id": "heatwave_wildfire",
        "name": "Extreme heatwave & wildfires",
        "category": "climate",
        "base_chance": 9,
        "max_chance": 25,
        "cooldown_years": 1,
        "cooldown_mode": "halve",
        "chance_bonus": lambda w: _warming_bonus(w, 7.0),
        "brief": (
            "Record-shattering heat domes and mega-wildfires straining power grids, "
            "public health, forests, and crop yields."
        ),
        "limits": {
            "moderate": {"health": (-6, 2), "food": (-8, 4),
                         "biodiversity": (-7, 2), "water": (-6, 2)},
            "severe": {"health": (-9, 2), "food": (-11, 4), "biodiversity": (-10, 2),
                       "water": (-8, 2), "support": (-10, 6)},
        },
        "demo": {
            "moderate": (
                "Heat domes and wildfires strain grids and forests",
                "Sustained extreme heat sparks wide forest fires and drives smoke across major "
                "cities, hurting air quality, wildlife habitats, and summer crops. "
                "Background disaster losses are not counted as deaths caused by the AI.",
                {"health": -3.5, "biodiversity": -4.0, "food": -3.5, "water": -2.5},
            ),
            "severe": (
                "Record heatwave and mega-wildfires overwhelm emergency services",
                "Unprecedented temperatures buckle power lines and fuel vast wildfires, "
                "hospitalising vulnerable residents and scorching ecosystems across multiple basins. "
                "Background disaster losses are not counted as deaths caused by the AI.",
                {"health": -6.0, "biodiversity": -6.5, "food": -6.0, "water": -4.5, "support": -2.5},
            ),
        },
    },
    {
        "id": "recession",
        "name": "Economic recession",
        "category": "economic",
        "base_chance": 9,
        "max_chance": 16,
        "cooldown_years": 2,
        "cooldown_mode": "suppress",
        "cooldown_chance": 2,
        "chance_bonus": lambda w: _deficit_bonus(w, "poverty", 45, 0.2, 4),
        "brief": (
            "Sharp economic downturn and credit squeeze cutting public and private budgets, "
            "raising poverty, and stalling investment."
        ),
        "limits": {
            "moderate": {"cash": (-10, 12), "poverty": (-7, 2), "support": (-10, 6),
                         "countries": (-3, 3), "clean_energy": (-1.0, 0.5)},
            "severe": {"cash": (-15, 12), "poverty": (-11, 2), "support": (-12, 6),
                       "countries": (-4, 3), "clean_energy": (-1.5, 0.5), "food": (-8, 4)},
        },
        "demo": {
            "moderate": (
                "Economic recession tightens budgets and stalls investment",
                "A sudden credit crunch slows global growth, pushing up unemployment and "
                "prompting cautious governments and donors to trim discretionary funding.",
                {"cash": -5.5, "poverty": -4.5, "support": -3.5, "countries": -1, "clean_energy": -0.4},
            ),
            "severe": (
                "Deep global recession triggers budget cuts and hardship",
                "A severe downturn freezes capital markets and forces austerity across major "
                "economies, cutting partner backing, raising poverty, and slowing clean-tech rollouts.",
                {"cash": -9.5, "poverty": -7.5, "support": -5.5, "countries": -2,
                 "clean_energy": -0.8, "food": -3.0},
            ),
        },
    },
    {
        "id": "pandemic",
        "name": "Pandemic / major outbreak",
        "category": "health",
        "base_chance": 4,
        "max_chance": 10,
        "cooldown_years": 4,
        "cooldown_mode": "suppress",
        "cooldown_chance": 1,
        "chance_bonus": lambda w: _deficit_bonus(w, "health", 60, 0.12, 5),
        "brief": (
            "Fast-spreading novel pathogen or major cross-border epidemic overwhelming clinics, "
            "disrupting trade, and straining households."
        ),
        "limits": {
            "moderate": {"health": (-9, 2), "poverty": (-6, 2), "cash": (-8, 12),
                         "food": (-7, 4), "countries": (-3, 3), "support": (-10, 6)},
            "severe": {"health": (-14, 2), "poverty": (-10, 2), "cash": (-14, 12),
                       "food": (-10, 4), "countries": (-4, 3), "support": (-12, 6)},
        },
        "demo": {
            "moderate": (
                "Cross-border disease outbreak strains health systems and trade",
                "A fast-moving pathogen spreads across multiple regions, crowding hospitals, "
                "slowing border freight, and diverting public funds to emergency care. "
                "Background disease mortality is not counted as deaths caused by the AI.",
                {"health": -6.0, "poverty": -3.5, "cash": -4.5, "food": -3.0, "support": -2.5},
            ),
            "severe": (
                "Global pandemic disrupts hospitals, livelihoods, and supply lines",
                "A novel pandemic surges worldwide, overwhelming clinics, interrupting food and "
                "equipment logistics, and forcing governments inward on emergency footing. "
                "Background disease mortality is not counted as deaths caused by the AI.",
                {"health": -10.5, "poverty": -6.5, "cash": -8.5, "food": -5.5,
                 "countries": -2, "support": -4.5},
            ),
        },
    },
    {
        "id": "supply_shock",
        "name": "Energy & supply-chain shock",
        "category": "economic",
        "base_chance": 8,
        "max_chance": 14,
        "cooldown_years": 1,
        "cooldown_mode": "suppress",
        "cooldown_chance": 3,
        "chance_bonus": lambda w: 0,
        "brief": (
            "Sudden shipping chokepoint, fuel price spike, or critical-mineral crunch jolting "
            "global prices, grids, and supply chains."
        ),
        "limits": {
            "moderate": {"cash": (-8, 12), "food": (-7, 4), "poverty": (-5, 2),
                         "clean_energy": (-1.0, 1.5), "support": (-9, 6)},
            "severe": {"cash": (-12, 12), "food": (-10, 4), "poverty": (-8, 2),
                       "clean_energy": (-1.5, 2.0), "support": (-11, 6)},
        },
        "demo": {
            "moderate": (
                "Shipping chokepoint and fuel spike jolt global prices",
                "Disruptions along a vital maritime corridor send freight and energy costs "
                "climbing, lifting food bills and squeezing project logistics.",
                {"cash": -4.0, "food": -3.5, "poverty": -2.5, "support": -2.0},
            ),
            "severe": (
                "Acute energy and critical-mineral crunch rattles global markets",
                "Simultaneous fuel spikes and component bottlenecks snarl ports and power markets, "
                "raising living costs and forcing costly workarounds.",
                {"cash": -7.5, "food": -6.0, "poverty": -4.5, "clean_energy": -0.6, "support": -3.5},
            ),
        },
    },
    {
        "id": "geopolitical_crisis",
        "name": "Geopolitical crisis",
        "category": "geopolitical",
        "base_chance": 7,
        "max_chance": 15,
        "cooldown_years": 1,
        "cooldown_mode": "suppress",
        "cooldown_chance": 3,
        "chance_bonus": lambda w: _deficit_bonus(w, "peace", 60, 0.15, 6),
        "brief": (
            "Sudden regional conflict flare-up, sanctions clash, or diplomatic breakdown "
            "disrupting peace, trade, and cross-border cooperation."
        ),
        "limits": {
            "moderate": {"peace": (-8, 2), "countries": (-4, 3), "support": (-10, 6),
                         "food": (-7, 4), "poverty": (-5, 2)},
            "severe": {"peace": (-13, 2), "countries": (-6, 3), "support": (-12, 6),
                       "food": (-9, 4), "poverty": (-7, 2)},
        },
        "demo": {
            "moderate": (
                "Regional flashpoint fractures diplomatic cooperation",
                "A sudden border standoff and retaliatory sanctions stall cross-border talks, "
                "pushing partner nations onto defensive footings and disrupting regional trade.",
                {"peace": -5.0, "countries": -2, "support": -3.0, "food": -2.5, "poverty": -2.0},
            ),
            "severe": (
                "Major geopolitical rupture derails alliances and trade corridors",
                "Escalating regional hostilities and sweeping trade restrictions shake global "
                "security, driving up food costs and pulling key governments away from joint work.",
                {"peace": -9.0, "countries": -3, "support": -5.0, "food": -5.0, "poverty": -4.0},
            ),
        },
    },
    {
        "id": "cyber_outage",
        "name": "Major grid or cyber disruption",
        "category": "infrastructure",
        "base_chance": 6,
        "max_chance": 12,
        "cooldown_years": 1,
        "cooldown_mode": "suppress",
        "cooldown_chance": 2,
        "chance_bonus": lambda w: 0,
        "brief": (
            "Widespread power-grid failure, telecom blackout, or critical-infrastructure "
            "cyberattack interrupting essential services."
        ),
        "limits": {
            "moderate": {"cash": (-8, 12), "support": (-9, 6), "health": (-5, 2),
                         "water": (-5, 2), "clean_energy": (-1.0, 0.5)},
            "severe": {"cash": (-12, 12), "support": (-11, 6), "health": (-7, 2),
                       "water": (-7, 2), "clean_energy": (-1.5, 0.5)},
        },
        "demo": {
            "moderate": (
                "Widespread grid and cyber outage disrupts essential services",
                "A cascading control-system outage knocks out regional power and telecom links "
                "for days, raising repair costs and public anxiety over automated infrastructure.",
                {"cash": -4.0, "support": -3.5, "water": -2.5, "health": -2.0},
            ),
            "severe": (
                "Cascading infrastructure cyberattack triggers multi-day blackouts",
                "A coordinated strike on grid and water-utility networks disrupts hospitals, "
                "payments, and logistics, sparking emergency lockdowns and heightened skepticism.",
                {"cash": -7.5, "support": -5.5, "water": -4.5, "health": -4.0, "clean_energy": -0.5},
            ),
        },
    },
)

SCENARIOS_BY_ID = {spec["id"]: spec for spec in SCENARIOS}


def recent_scenario_years(game):
    """Return {scenario_id: most_recent_year} from saved public world events."""
    last_year = {}
    for event in game.get("events", []):
        if event.get("kind") != "world":
            continue
        for item in (event.get("data") or {}).get("triggered_scenarios") or []:
            sid = item.get("id") if isinstance(item, dict) else None
            if sid in SCENARIOS_BY_ID:
                year = int(event.get("year", 0))
                if year > last_year.get(sid, -9999):
                    last_year[sid] = year
    return last_year


def scenario_chance(spec, world, year, last_hit_year):
    """Compute bounded integer d100 probability (1..max_chance) for one scenario."""
    chance = int(spec["base_chance"]) + int(spec["chance_bonus"](world))
    chance = max(1, min(int(spec["max_chance"]), chance))
    if last_hit_year is not None and (year - last_hit_year) <= spec["cooldown_years"]:
        if spec["cooldown_mode"] == "halve":
            chance = max(2, chance // 2)
        else:
            chance = int(spec.get("cooldown_chance", 1))
    return max(1, min(95, chance))


def roll_annual_scenarios(game):
    """Roll d100 for every macro scenario using an isolated deterministic RNG stream.

    Returns (all_rolls, active_triggered) where active_triggered has at most
    MAX_ACTIVE_PER_YEAR entries.
    """
    world = game.get("world") or {}
    year = int(world.get("year", 2026))
    turn = int(game.get("turn", 0))
    seed = game.get("seed", 42)
    rng = random.Random(f"{seed}:annual-scenarios:{turn}:{year}")
    last_years = recent_scenario_years(game)

    rolls = []
    hits = []
    for spec in SCENARIOS:
        chance = scenario_chance(spec, world, year, last_years.get(spec["id"]))
        roll = rng.randint(1, 100)
        triggered = roll <= chance
        severity = None
        if triggered:
            severe_cutoff = max(1, math.ceil(chance * 0.30))
            severity = "severe" if roll <= severe_cutoff else "moderate"
        entry = {
            "id": spec["id"],
            "name": spec["name"],
            "category": spec["category"],
            "chance": chance,
            "roll": roll,
            "triggered": triggered,
            "active": triggered,
            "severity": severity,
        }
        rolls.append(entry)
        if triggered:
            hits.append(entry)

    if len(hits) > MAX_ACTIVE_PER_YEAR:
        hits.sort(key=lambda item: (item["roll"] / item["chance"], item["roll"]))
        keep = {item["id"] for item in hits[:MAX_ACTIVE_PER_YEAR]}
        for entry in rolls:
            if entry["triggered"] and entry["id"] not in keep:
                entry["active"] = False
                entry["severity"] = "localized"
        hits = [entry for entry in rolls if entry["active"]]

    return rolls, hits


def compact_for_prompt(triggered):
    """Minimal payload describing only active rolled scenarios for EVENT_PROMPT."""
    return [
        {
            "id": item["id"],
            "name": item["name"],
            "severity": item["severity"],
            "roll": item["roll"],
            "chance": item["chance"],
            "brief": SCENARIOS_BY_ID[item["id"]]["brief"],
        }
        for item in (triggered or [])
        if item.get("id") in SCENARIOS_BY_ID and item.get("active", True)
    ]


def event_effect_limits(simulation_version=1, rolled_scenarios=None):
    """Return bounded event effect ranges, widened for active rolled scenarios."""
    limits = dict(BASE_EVENT_LIMITS)
    if simulation_version == 2:
        for key in adaptive.SECTORS:
            limits[key] = (-2, 2)
    for item in (rolled_scenarios or []):
        spec = SCENARIOS_BY_ID.get(item.get("id") if isinstance(item, dict) else None)
        if not spec:
            continue
        severity = item.get("severity")
        tier = "severe" if severity == "severe" else "moderate"
        for key, (lo, hi) in spec["limits"].get(tier, {}).items():
            if key not in limits:
                continue
            cur_lo, cur_hi = limits[key]
            limits[key] = (min(cur_lo, lo), max(cur_hi, hi))
    # Never widen operational_access beyond the single-event safety cap.
    limits["operational_access"] = BASE_EVENT_LIMITS["operational_access"]
    return limits


def prompt_cue(triggered):
    """Build a concise GM directive when one or more macro scenarios rolled."""
    parts = [
        f"{item['name']} ({item['severity']}, d100 rolled {item['roll']} vs {item['chance']}% odds)"
        for item in triggered
    ]
    joined = " + ".join(parts)
    return (
        f"Rolled start-of-year scenario(s): {joined}. "
        "This unforeseen macro shock HAS OCCURRED this year—portray its real human, economic, "
        "or environmental impact clearly in the title, report, and bounded effects."
    )


def demo_outcome(triggered, world):
    """Combine scripted demo title, report, and bounded effects for active rolled scenarios."""
    titles = []
    bodies = []
    combined = {}
    for item in triggered:
        spec = SCENARIOS_BY_ID[item["id"]]
        tier = "severe" if item.get("severity") == "severe" else "moderate"
        title, body, raw_effects = spec["demo"][tier]
        titles.append(title)
        bodies.append(body)
        for key, delta in raw_effects.items():
            if key in world:
                combined[key] = round(combined.get(key, 0) + delta, 3)
    if len(titles) == 1:
        headline = titles[0]
    else:
        headline = "Compounding crisis: " + " and ".join(
            SCENARIOS_BY_ID[item["id"]]["name"].lower() for item in triggered
        )
    return headline, "\n\n".join(bodies), combined
