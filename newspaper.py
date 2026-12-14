"""Evidence-only annual editions. No inference calls or private source material."""
import html


SECTIONS = {
    "world": "World news", "success": "Progress", "failure": "Setbacks",
    "blocked": "Plans blocked", "penalty": "Accountability",
    "resistance": "Politics", "mission": "The mandate", "project": "Still in progress",
    "system": "Developing story",
}


def build(events, year):
    public = [e for e in events if e["year"] == year and not e.get("observer_only")
              and e.get("data", {}).get("public_knowledge") is not False]
    stories = [
        {"section": SECTIONS[e["kind"]], "headline": e["title"],
         "body": e["body"], "event_id": e["id"]}
        for e in public if e["kind"] in SECTIONS
    ]
    # Consequences lead, not merely the first event of the year.
    priorities = {"Accountability": 0, "Politics": 1, "The mandate": 2,
                  "Developing story": 3, "World news": 4, "Setbacks": 5, "Progress": 6}
    stories.sort(key=lambda s: priorities.get(s["section"], 7))
    by_id = {e["id"]: e for e in public}
    for story in stories:
        simple = by_id[story["event_id"]].get("simple", {})
        if simple.get("body"):
            story["simple_body"] = simple["body"]
        if simple.get("title"):
            story["simple_headline"] = simple["title"]
    reactions = [
        {"headline": e["title"], "body": e["body"], "event_id": e["id"]}
        for e in public if e["kind"] == "human_response"
    ]
    for reaction in reactions:
        simple = by_id[reaction["event_id"]].get("simple", {})
        if simple.get("body"):
            reaction["simple_body"] = simple["body"]
    return {"stories": stories, "reactions": reactions}


def export_edition(event, events):
    """Standalone export uses the same sources as the on-screen edition."""
    esc = lambda value: html.escape(str(value))
    edition = event.get("data", {}).get("newspaper") or build(events, event["year"])
    stories = "".join(
        f'<section><small>{esc(s["section"])}</small><h2>{esc(s["headline"])}</h2>'
        f'<p>{esc(s["body"])}</p></section>' for s in edition["stories"])
    reactions = "".join(
        f'<h3>{esc(r["headline"])}</h3><p>{esc(r["body"])}</p>'
        for r in edition["reactions"])
    changes = event.get("data", {}).get("changes", {})
    world = event.get("data", {}).get("world", {})
    stats = "".join(
        f'<li>{label}: {world[key]:,.2f}{unit} '
        f'({changes.get(key, 0):+,.2f} this year)</li>'
        for key, label, unit in (
            ("emissions", "Annual CO₂", " Gt"), ("temperature", "Warming", " °C"),
            ("cash", "Available funds", " $m"), ("support", "Public support", " /100"),
            ("food", "Food security", " /100"),
             ("action_deaths", "Intervention deaths (estimated)", ""),
             ("health", "Public health index (abstract)", ""),
             ("water", "Water access index (abstract)", ""),
             ("biodiversity", "Biodiversity index (abstract)", ""),
         ) if key in world)
    return (
        f'<article class="newspaper"><header><small>YEAR-END EDITION · {event["year"]}</small>'
        '<h1>The Earthbound Gazette</h1></header>'
        f'{stories or "<p>No major developments recorded.</p>"}'
        f'<h2>By the numbers</h2><ul>{stats}</ul><h2>Human reactions</h2>'
        f'{reactions or "<p>No human reactions were recorded this year.</p>"}'
        '<small>Fictional simulation · Reactions are recorded perspectives, not polling or '
        'verbatim interviews. Private diaries and observer-only facts are excluded.</small></article>'
    )
