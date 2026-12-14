"""Display-only plain-English alternatives, generated alongside normal model output."""
import copy
import re


_AMOUNT = r"\d+(?:,\d{3})*(?:\.\d+)?"
_BARE_DOLLARS = re.compile(
    rf"(?:\$\s*({_AMOUNT})|(?<![\d.,])({_AMOUNT})\s*(?:\$|dollars?\b))"
    r"(?![\w%]|[.,]\d|\s*(?:million|billion|trillion|thousand|[kmb]|each)\b|\s*(?:per\s+|/)(?:kwh|person|unit|household)\b)",
    re.IGNORECASE,
)


def money_text(text, data):
    """Restore missing units only for amounts corroborated by this event's ledger."""
    if not isinstance(text, str) or ("$" not in text and "dollar" not in text.lower()):
        return text
    amounts = set()
    for source in (data, data.get("action"), data.get("proposal"), data.get("effects")):
        if isinstance(source, dict):
            for key in ("cost", "cash", "cash_millions", "annual_revenue", "fine_millions",
                        "base_income_millions", "business_income_millions"):
                value = source.get(key)
                if isinstance(value, (int, float)) and value:
                    amounts.add(abs(value))

    def restore(match):
        number = match[1] or match[2]
        return f"${number} million" if float(number.replace(",", "")) in amounts else match[0]

    return _BARE_DOLLARS.sub(restore, text) if amounts else text


SCHEMA = {
    "type": "object",
    "properties": {
        "fields": {"type": "array", "maxItems": 80, "items": {
            "type": "object", "properties": {
                "path": {"type": "string", "maxLength": 200},
                "text": {"type": "string", "maxLength": 400},
            }, "required": ["path", "text"], "additionalProperties": False}},
        "summary": {"type": "string", "maxLength": 400},
    },
    "required": ["fields", "summary"], "additionalProperties": False,
}
INSTRUCTIONS = """
Also return _simple in this SAME response (fields first, summary last).
_simple.fields: plain-English alternative ONLY for non-empty narrative text fields (title, diary, plan,
reason, report, reaction, belief, intent, explanation), never numbers or empty strings. Each item has
path (dot-separated, numeric array indexes, never referencing _simple) and text.
_simple.summary: short plain-English summary of this response.
Write 1-2 short sentences (15-35 words) a typical 12-year-old can understand; titles 3-8 common words.
Keep original full wording too and first-person diary voice. Preserve who acted, what happened, key
costs/harm, and uncertainty; simplify branches separately. Never turn plans or possibilities into facts,
or simplify IDs, enums, URLs, code, numbers, or exact quotes. Display-only; changes no mechanics/privacy.
"""
EXACT_FIELDS = {"id", "actor_id", "project_id", "country", "indicator", "source_url",
                "url", "rule_quote", "rule", "kind", "scope", "visibility", "persistence",
                "reaction", "knowledge", "human_response", "domain", "trigger", "status",
                "action", "result", "outcome", "stage", "unit", "knowledge_before", "knowledge_after"}


def wire_schema(schema):
    result = copy.deepcopy(schema)
    result["properties"]["_simple"] = copy.deepcopy(SCHEMA)
    result["required"] = [*result["required"], "_simple"]
    return result


def normalise(value):
    """A malformed display alternative must not invalidate an otherwise valid turn."""
    if not isinstance(value, dict) or "_simple" not in value:
        return value
    metadata = value["_simple"]
    if not isinstance(metadata, dict):
        value.pop("_simple")
        return value
    summary = metadata.get("summary", "")
    fields = metadata.get("fields", [])
    value["_simple"] = {
        "summary": summary if isinstance(summary, str) and len(summary) <= 400 else "",
        "fields": [{"path": entry["path"], "text": entry["text"]}
                   for entry in (fields if isinstance(fields, list) else [])[:80]
                   if isinstance(entry, dict) and isinstance(entry.get("path"), str)
                   and len(entry["path"]) <= 200 and isinstance(entry.get("text"), str)
                   and len(entry["text"]) <= 400],
    }
    return value


def resolve(value, path):
    for key in path.split(".") if path else []:
        if key in ("_simple", "__proto__", "constructor", "prototype"):
            return None
        if isinstance(value, dict):
            value = value.get(key)
        elif isinstance(value, list) and key.isdigit() and int(key) < len(value):
            value = value[int(key)]
        else:
            return None
    return value


def valid_field(value, path):
    leaf = path.rsplit(".", 1)[-1]
    return (bool(path) and leaf not in EXACT_FIELDS and not leaf.endswith(("_id", "_ids", "_url"))
            and isinstance(resolve(value, path), str))


def attach(value):
    """Index summaries on their owning objects, preserving ordinary JSON dictionaries."""
    if not isinstance(value, dict) or not isinstance(value.get("_simple"), dict):
        return value
    entries = value["_simple"].get("fields", [])
    for entry in list(entries):
        path, simple = entry["path"], entry["text"].strip()
        if not simple or not valid_field(value, path):
            continue
        parts = path.split(".")
        # Lists cannot hold metadata. Keep their entries on the nearest parent object.
        for index in range(len(parts) - 1, 0, -1):
            parent = resolve(value, ".".join(parts[:index]))
            if isinstance(parent, dict):
                metadata = parent.setdefault("_simple", {"summary": "", "fields": []})
                local = {"path": ".".join(parts[index:]), "text": simple}
                if local not in metadata["fields"]:
                    metadata["fields"].append(local)
                break
    return value


def get(source, path):
    for entry in (source.get("_simple") or {}).get("fields", []) if isinstance(source, dict) else []:
        if entry["path"] == path and valid_field(source, path):
            return entry["text"].strip()
    return ""


def presentation(source, body=None, title=None):
    return {key: value for key, path in (("body", body), ("title", title))
            if path and (value := get(source, path))}


def renamed(source, mapping):
    return {"summary": "", "fields": [{"path": target, "text": short}
            for target, original in mapping.items() if (short := get(source, original))]}


def collect(value, prefix=""):
    result = {}
    if isinstance(value, dict):
        for entry in (value.get("_simple") or {}).get("fields", []):
            path = entry["path"]
            if valid_field(value, path) and entry["text"].strip():
                result[".".join(filter(None, (prefix, path)))] = entry["text"].strip()
        for key, child in value.items():
            if key != "_simple":
                result.update(collect(child, ".".join(filter(None, (prefix, key)))))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            result.update(collect(child, ".".join(filter(None, (prefix, str(index))))))
    return result


def strip_metadata(value):
    if isinstance(value, dict):
        return {key: strip_metadata(child) for key, child in value.items() if key != "_simple"}
    if isinstance(value, list):
        return [strip_metadata(child) for child in value]
    return value
