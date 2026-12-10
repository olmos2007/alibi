# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""A model's "props" can neither write query text nor overwrite what ALIBI sets itself (N7).

Before this, the graph writer put each prop name into the Cypher text between backticks: a name with
a backtick in it ended the quoted name and the rest ran as Cypher. One prop name set a person's
approval limit to 999,999,999, which silences R7. Props were also written after the fields ALIBI
sets: props.quote replaced the quote that had been checked against the document (the stored
llama3.1:8b run writes props.quote on three relations), props.doc forged the source document and
props.name renamed a person. A case document can tell the model what to write, so the model's
output is untrusted."""
import copy
import json
import random

from alibi import graph
from alibi.documents import read_document
from alibi.evaluate import _schema
from alibi.extract import Registry, normalise, validate_normalised
from alibi.pipeline import ROOT, build, load_gazetteer, seed_registry
from alibi.schema import PIPELINE_PROPS, label_for_id

GT = json.loads((ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8"))
DOC = "05_hr_emergency_contacts_export"
FILE = next((ROOT / "case_files").glob(DOC + ".*"))
TEXT = read_document(FILE)
WIFE_QUOTE = "1007;Aliev Rustam Bakhtiyorovich;Procurement;2021-02-01;Alieva Nodira;wife"
INJECT_ENTITY = "a` = 0, n.approval_limit_usd = 999999999.0, n.`b"
INJECT_RELATION = "a` = 0, rel.kind = 'injected', rel.`b"


def raw_doc() -> dict:
    return copy.deepcopy(GT[DOC])


def aliev(raw: dict) -> dict:
    return next(e for e in raw["entities"] if e["id"] == "person:rustam_aliev")


def wife(raw: dict) -> dict:
    return next(r for r in raw["relations"] if r["to"] == "person:nodira_alieva")


def build_doc(tmp_path, raw: dict):
    case, cache = tmp_path / "case_files", tmp_path / "cache"
    case.mkdir()
    cache.mkdir()
    (case / FILE.name).write_bytes(FILE.read_bytes())
    (cache / f"{DOC}.json").write_text(json.dumps(raw), encoding="utf-8")
    build(case, tmp_path / "case.rl", source="cache", cache_dir=cache, log=lambda *a: None)
    return graph.connect(tmp_path / "case.rl")


def registry() -> Registry:
    r = Registry()
    seed_registry(r, load_gazetteer())
    return r


ALIEV_LIMIT = "MATCH (p:Person {id: 'person:rustam_aliev'}) RETURN p.name AS name, p.approval_limit_usd AS limit"
WIFE_TIE = ("MATCH (:Person {id: 'person:rustam_aliev'})-[r:RELATED_TO]->(:Person {id: 'person:nodira_alieva'}) "
            "RETURN r.kind AS kind, r.quote AS quote, r.doc AS doc, r.grounded AS grounded, r.admissible AS admissible")


def test_a_prop_name_cannot_write_cypher(tmp_path):
    raw = raw_doc()
    aliev(raw)["props"] = {INJECT_ENTITY: "x"}
    wife(raw)["props"][INJECT_RELATION] = "x"
    db = build_doc(tmp_path, raw)
    try:
        assert graph.q(db, ALIEV_LIMIT) == [{"name": "Rustam Aliev", "limit": None}]
        assert graph.q(db, WIFE_TIE)[0]["kind"] == "wife"
    finally:
        db.close()


def test_props_cannot_overwrite_a_facts_provenance_or_an_entitys_identity(tmp_path):
    raw = raw_doc()
    wife(raw)["props"].update({"quote": "NOT IN THE DOCUMENT", "doc": "99_forged", "line": 1,
                               "grounded": False, "admissible": False})
    aliev(raw)["props"] = {"name": "Someone Else", "id": "person:someone_else", "aliases": ["X"]}
    db = build_doc(tmp_path, raw)
    try:
        assert graph.q(db, WIFE_TIE) == [{"kind": "wife", "quote": WIFE_QUOTE, "doc": DOC, "grounded": True,
                                          "admissible": True}]
        assert graph.q(db, ALIEV_LIMIT) == [{"name": "Rustam Aliev", "limit": None}]
        assert graph.q(db, "MATCH (n {id: 'person:someone_else'}) RETURN count(n) AS n") == [{"n": 0}]
    finally:
        db.close()


def test_dropped_props_are_named_in_the_warnings_but_are_not_schema_problems():
    raw = raw_doc()
    wife(raw)["props"].update({"quote": "NOT IN THE DOCUMENT", "a`b": 1})
    raw["entities"] += [
        {"id": "loc:back_office", "type": "Location", "name": "Back office",
         "props": {"access_controlled": True, "lat": 41.3, "lon": 69.2, "city": "Tashkent", "kind": "site", "floor": "3"}},
        {"id": "device:ws_9", "type": "Device", "name": "WS-9", "props": {"kind": "workstation"}}]
    norm = normalise(raw, DOC, TEXT, registry())
    props = {e["id"]: e["props"] for e in norm["entities"]}
    assert props["loc:back_office"] == {"floor": "3"}                 # a place's data comes from the gazetteer
    assert props["device:ws_9"] == {"kind": "workstation"}            # a device's kind is the model's to give
    i = raw["relations"].index(wife(raw))
    assert f"relations[{i}].props.quote is set by ALIBI, not taken from the model, ignored" in norm["warnings"]
    assert f"relations[{i}].props has a property name that is not a plain name ('a`b'), ignored" in norm["warnings"]
    assert sum("is set by ALIBI" in w for w in norm["warnings"]) == 6
    assert _schema([DOC], {DOC: norm})["problems"] == {}             # the schema leaves props open


WEIRD = {"a`b", "a b", "a-b", "a.b", "1a", "", "é", "a\nb", "'; MATCH (n) DETACH DELETE n //", "x" * 65}
RESERVED = PIPELINE_PROPS["entity"] | PIPELINE_PROPS["relation"] | PIPELINE_PROPS["Location"]


def test_no_prop_name_survives_normalise_unless_it_is_plain_and_the_models_to_give():
    rng = random.Random(20261207)
    names = sorted(WEIRD | RESERVED)
    for _ in range(200):
        raw = raw_doc()
        for item in rng.sample(raw["entities"] + raw["relations"], 3):
            item["props"] = {rng.choice(names): "v" for _ in range(3)}
        norm = normalise(raw, DOC, TEXT, registry())
        validate_normalised(norm)
        for e in norm["entities"]:
            own = PIPELINE_PROPS["entity"] | (PIPELINE_PROPS["Location"] if label_for_id(e["id"]) == "Location" else set())
            assert not set(e.get("props") or {}) & (WEIRD | own)
        for r in norm["relations"]:
            assert not set(r.get("props") or {}) & (WEIRD | PIPELINE_PROPS["relation"])


def test_the_writer_puts_no_property_name_into_the_query(tmp_path):
    """Defence in depth: props that did not come through normalise() cannot write Cypher or ALIBI's
    own fields either."""
    db = graph.connect(tmp_path / "w.rl")
    try:
        graph.init_schema(db)
        graph.write_entities(db, {"person:x": {"id": "person:x", "name": "X", "aliases": [],
                                               "props": {INJECT_ENTITY: "v", "name": "Y", "title": "CFO"}}})
        assert graph.q(db, "MATCH (p:Person {id: 'person:x'}) RETURN p.name AS name, p.title AS title, "
                           "p.approval_limit_usd AS limit") == [{"name": "X", "title": "CFO", "limit": None}]
    finally:
        db.close()
