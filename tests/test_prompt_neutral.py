# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Roadmap 1.4, B4: the extraction prompt must not carry the demo case's content.

Until 2026-12 the prompt's examples used the case's main subject ("R. Aliev" and his aliases), its
contract, places, flight and dates (prompt sha256 297fefeb...): the very merges and keys the benchmark
scores. Case knowledge belongs in the gazetteer and the registry the user message carries."""
import json
import re

from alibi.extract import PROMPT_SHA256, SYSTEM_PROMPT, USER_TEMPLATE, gazetteer_view, norm_name
from alibi.pipeline import ROOT, load_gazetteer
from alibi.schema import DEFAULT_TZ

GENERIC = {"forensic"}         # a word of an entity name that is also plain English


def case_words() -> set[str]:
    """Names, aliases, ids, topics, places and cities of the demo case (and its upload)."""
    words = set()
    for name in ("ground_truth.json", "ground_truth_extra.json"):
        for doc, raw in json.loads((ROOT / "data" / name).read_text(encoding="utf-8")).items():
            if doc.startswith("_") or not isinstance(raw, dict):
                continue
            for e in raw.get("entities", []):
                words.add(e["id"].split(":", 1)[1])
                if e.get("type") in ("Person", "Organization"):
                    for n in [e.get("name") or ""] + list(e.get("aliases") or []):
                        words |= {w for w in norm_name(n).split() if len(w) >= 4}
            for ev in raw.get("events", []):
                words |= {str(v).split(":", 1)[-1].lower() for v in (ev.get("location"), ev.get("contract")) if v}
                if ev.get("topic"):
                    words.add(ev["topic"].lower())
    gaz = load_gazetteer()
    words |= {l["id"].split(":", 1)[1] for l in gaz["locations"]} | {l["city"].lower() for l in gaz["locations"]}
    return words - GENERIC


def found(text: str) -> list[str]:
    t = text.lower()
    return sorted(w for w in case_words() if re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", t))


def test_the_extraction_prompt_names_nothing_from_the_demo_case():
    prompt = SYSTEM_PROMPT + USER_TEMPLATE
    assert found(prompt) == []
    assert not re.search(r"20\d\d-\d\d-\d\d", prompt)          # no date of the case either


def test_the_check_would_have_caught_the_old_examples():
    old = ('"R. Aliev", "r.aliev", "ALIEV R.", "Aliev Rustam Bakhtiyorovich"; flight:sl371; '
           '"signing:contract:c-2026-031", "meeting:kestrel-vendor-approval"; Istanbul local = +03:00')
    assert {"aliev", "rustam", "bakhtiyorovich", "sl371", "kestrel", "istanbul"} <= set(found(old))


def test_the_prompt_version_changed_and_the_case_time_zone_comes_from_the_schema():
    assert not PROMPT_SHA256.startswith("297fefeb")
    assert f"assume {DEFAULT_TZ} (the case's time zone)" in SYSTEM_PROMPT and "<CASE_TZ>" not in SYSTEM_PROMPT


def test_place_time_zones_reach_the_model_through_the_gazetteer():
    view = gazetteer_view(load_gazetteer())
    assert "Local time of places (UTC offset): " in view and "Istanbul +03:00" in view and "_comment" not in view
