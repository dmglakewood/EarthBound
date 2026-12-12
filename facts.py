"""Small read-only public-data connector. Models never choose arbitrary URLs."""
from __future__ import annotations

import json
import math
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone

INDICATORS = {
    "SP.POP.TOTL": {"name": "Population", "unit": "people"},
    "NY.GDP.MKTP.CD": {"name": "GDP (current US$)", "unit": "current US$"},
    "NY.GDP.PCAP.CD": {"name": "GDP per capita", "unit": "current US$ per person"},
    "NY.GDP.MKTP.KD.ZG": {"name": "Annual GDP growth", "unit": "% per year"},
    "SP.DYN.LE00.IN": {"name": "Life expectancy at birth", "unit": "years"},
    "SL.UEM.TOTL.ZS": {"name": "Unemployment", "unit": "% of labour force"},
    "EG.ELC.ACCS.ZS": {"name": "Access to electricity", "unit": "% of population"},
    "EG.FEC.RNEW.ZS": {"name": "Renewable energy consumption", "unit": "% of final energy consumption"},
    "SH.H2O.BASW.ZS": {"name": "Basic drinking water access", "unit": "% of population"},
    "SH.STA.BASS.ZS": {"name": "Basic sanitation access", "unit": "% of population"},
    "SN.ITK.DEFC.ZS": {"name": "Prevalence of undernourishment", "unit": "% of population"},
    "AG.LND.FRST.ZS": {"name": "Forest area", "unit": "% of land area"},
}


class FactLookupError(ValueError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise FactLookupError("The data provider redirected the request; no redirected content was trusted.")


def source_url(country, indicator):
    if not isinstance(country, str) or not re.fullmatch(r"[A-Z]{3}", country):
        raise FactLookupError("A supported three-letter World Bank country/region code is required (e.g. WLD, CHN, USA).")
    if not isinstance(indicator, str) or not re.fullmatch(r"[A-Z][A-Z0-9_.]{1,79}", indicator):
        raise FactLookupError("No supported World Bank indicator was identified for this question.")
    return f"https://api.worldbank.org/v2/country/{country}/indicator/{indicator}?format=json&mrnev=10&per_page=100"


def download_json(url):
    # URL is always constructed from validated identifiers, never supplied by a model.
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Earthbound/1.0 public-data-research"})
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
        with opener.open(request, timeout=12) as response:
            body = response.read(2_000_001)
        if len(body) > 2_000_000:
            raise FactLookupError("The source response exceeded the research size limit.")
        return json.loads(body.decode("utf-8-sig"))
    except (urllib.error.URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError):
        raise FactLookupError("The public data API could not be reached or returned unreadable data.") from None


def lookup(country, indicator):
    url = source_url(country, indicator)
    result = download_json(url)
    if not isinstance(result, list) or len(result) != 2 or not isinstance(result[1], list):
        raise FactLookupError("The data provider returned no usable series for these identifiers.")
    now = datetime.now(timezone.utc)
    candidates = []
    for row in result[1]:
        if not isinstance(row, dict):
            continue
        if not isinstance(row.get("indicator"), dict) or not isinstance(row.get("country"), dict):
            continue
        value, year = row.get("value"), str(row.get("date", ""))
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            continue
        if not year.isdigit() or not 1900 <= int(year) <= now.year:
            continue  # Never present a future projection as a current observation.
        if row.get("indicator", {}).get("id") != indicator or row.get("countryiso3code") != country:
            continue
        candidates.append(row)
    if not candidates:
        raise FactLookupError("No finite, dated observation was available for this country and indicator.")
    row = max(candidates, key=lambda item: int(item["date"]))
    known = INDICATORS.get(indicator, {})
    metadata = result[0] if isinstance(result[0], dict) else {}
    return {
        "status": "sourced", "value": row["value"],
        "unit": row.get("unit") or known.get("unit", "not specified by source"),
        "reference_year": int(row["date"]),
        "indicator": indicator, "country": country,
        "indicator_name": row.get("indicator", {}).get("value") or known.get("name", indicator),
        "country_name": row.get("country", {}).get("value") or country,
        "source": "World Bank public API", "source_url": url,
        "source_updated": metadata.get("lastupdated"),
        "retrieved_at": now.isoformat(),
        "note": "Latest available source-reported observation, not a live counter or a value for the simulated future year.",
    }


def cache_is_fresh(fact):
    if not isinstance(fact, dict) or fact.get("status") != "sourced":
        return False
    try:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(fact["retrieved_at"])).total_seconds()
        return 0 <= age < 86400
    except (KeyError, ValueError, TypeError):
        return False
