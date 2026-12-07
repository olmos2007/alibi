"""End-to-end tests: the engine must find every planted paradox and none of the decoys."""
import json
from pathlib import Path

import pytest

from alibi import graph
from alibi.agent import ask, case_brief, connect_dots, explain_all
from alibi.extract import ground_quote
from alibi.llm import LLM, LLMConfig
from alibi.pipeline import ROOT, build
from alibi.rules import load_findings, run_rules, write_findings

CASES = ROOT / "case_files"
GT = ROOT / "data" / "ground_truth.json"

from alibi.expected import EXPECTED_AFTER_UPLOAD, EXPECTED_BASE, score
from alibi.pipeline import ingest_new

UPLOAD = ROOT / "demo_upload" / "31_bank_statement_rustam_aliev_personal_2026-04.txt"


@pytest.fixture(scope="module")
def case(tmp_path_factory):
    out = tmp_path_factory.mktemp("case") / "case.rl"
    build(CASES, out, source="ground_truth", log=lambda *a: None)
    db = graph.connect(out)
    findings = run_rules(db)
    write_findings(db, findings)
    db.close()
    return out, findings


def test_ground_truth_quotes_are_verbatim():
    gt = json.loads(GT.read_text(encoding="utf-8"))
    for doc_id, raw in gt.items():
        if doc_id.startswith("_"):
            continue
        lines = (CASES / f"{doc_id}.txt").read_text(encoding="utf-8").splitlines()
        for item in raw["events"] + raw["relations"]:
            line, ok = ground_quote(item["quote"], lines)
            assert ok, f"{doc_id}: quote not found: {item['quote']!r}"


def test_all_planted_paradoxes_found_and_nothing_else(case):
    _, findings = case
    s = score(findings)
    assert s["recall"] == 1.0, s["missed"]
    assert s["precision"] == 1.0, s["unexpected"]


def test_decoys_not_flagged(case):
    _, findings = case
    titles = " || ".join(f["title"] for f in findings)
    # CFO's own Almaty meeting during her Almaty hotel stay (city-level scope)
    assert "Almaty Branch" not in titles
    # Tashkent Pallet Works: one payment under the limit is not splitting
    assert "Tashkent Pallet Works" not in titles
    # Saidov 'left at about 16:00' vs badge 16:20, Usmonov 'came in around nine' vs 09:01 - within tolerance
    assert "Timur Saidov: departure" not in titles and "Javlon Usmonov: arrival" not in titles
    # Saidov's VPN session is logged in UTC; it starts after landing and must not conflict with the flight
    r5 = [f for f in findings if f["rule"] == "R2" and f["facts"].get("check") == "alibi interval" and "Timur" in f["title"]]
    assert r5 and r5[0]["facts"]["hits"] == 4  # login, file access, copy, logoff - but not the VPN


def test_utc_trap_would_fool_a_naive_engine(tmp_path, monkeypatch):
    """If the UTC VPN timestamp were read as local Tashkent time, it would fall inside the flight window.

    The validator refuses that reading (the log header declares UTC), so the naive extraction is held
    back and creates no conflict. With the offset check switched off the trap is real."""
    gt = json.loads(GT.read_text(encoding="utf-8"))
    for ev in gt["28_vpn_gateway_session_log"]["events"]:
        ev["at"] = ev["at"].replace("+00:00", "+05:00")
    naive = tmp_path / "naive_gt.json"
    naive.write_text(json.dumps(gt), encoding="utf-8")

    def run(name):
        out = tmp_path / name
        build(CASES, out, source="ground_truth", ground_truth=naive, log=lambda *a: None)
        db = graph.connect(out)
        try:
            findings = run_rules(db)
            held = graph.q(db, "MATCH (x:Quarantine {doc: '28_vpn_gateway_session_log'}) RETURN x.reasons AS r")
        finally:
            db.close()
        r5 = [f for f in findings if f["rule"] == "R2" and f["facts"].get("check") == "alibi interval"
              and "Timur" in f["title"]]
        return r5[0]["facts"]["hits"], held

    hits, held = run("checked.rl")
    assert hits == 4, "the naive reading must not reach the rules"
    assert len(held) == 4 and all("UTC offset +05:00" in " ".join(h["r"]) for h in held)

    monkeypatch.setattr("alibi.source_values.line_zones", lambda *a, **k: {"+00:00", "+03:00", "+04:00", "+05:00"})
    hits, _ = run("naive.rl")
    assert hits > 4, "naive time handling should create a spurious VPN conflict"


def test_findings_persist_in_case_file(case):
    out, findings = case
    db = graph.connect(out, read_only=True)
    stored = load_findings(db)
    db.close()
    assert {f["id"] for f in stored} == {f["id"] for f in findings}
    assert all(f["evidence"] for f in stored)


def test_connect_the_dots(case):
    out, _ = case
    db = graph.connect(out, read_only=True)
    steps = connect_dots(db, "org:caspian_route_logistics", "person:rustam_aliev")
    db.close()
    names = [s["from"] for s in steps] + [steps[-1]["to"]]
    assert "Ostrava Trading FZE" in names and "Malika Yusupova" in names


def test_llm_pipeline_with_mock_server(tmp_path, monkeypatch):
    from tests.mock_llm import start
    srv, url = start()
    try:
        llm = LLM(LLMConfig(base_url=url, model="mock-model"))
        out = tmp_path / "llm.rl"
        res = build(CASES, out, source="llm", cache_dir=tmp_path / "cache", llm=llm, log=lambda *a: None)
        assert res["ungrounded"] == 1                      # the hallucinated chat quote is caught
        db = graph.connect(out)
        assert graph.q(db, "MATCH (p:Person {id: 'person:r_aliev'}) RETURN count(p) AS n")[0]["n"] == 0  # alias resolved
        findings = run_rules(db)
        write_findings(db, findings)
        assert score(findings)["recall"] == 1.0
        assert explain_all(db, llm, log=lambda *a: None) == len(findings)
        assert graph.q(db, "MATCH (f:Finding) WHERE f.explanation_source STARTS WITH 'llm:' RETURN count(f) AS n")[0]["n"] == len(findings)
        from alibi import audit
        from alibi.integrity import check
        trail = audit.trail(db)            # what was done, in order, with the model that did it
        assert [e["action"] for e in trail] == ["build", "rules", "explain"]
        assert {d["extraction"] for d in trail[0]["details"]["documents"]} == {"llm:mock-model"}
        assert trail[2]["details"]["model"] == "mock-model" and len(trail[2]["details"]["explained"]) == len(findings)
        assert check(db)["ok"], [c for c in check(db)["checks"] if not c["ok"]]
        text, src = case_brief(db, llm)
        assert src == "llm:mock-model"
        db.close()
        cypher, rows = ask(llm, out, "who is in the case?")
        assert rows and "name" in rows[0]
        # second build must come entirely from cache
        srv.shutdown()
        res2 = build(CASES, tmp_path / "llm2.rl", source="cache", cache_dir=tmp_path / "cache", log=lambda *a: None)
        assert res2["documents"] == 30
    finally:
        srv.server_close()


def test_ollama_native_api_with_mock(tmp_path):
    from alibi.llm import LLMConfig
    from tests.mock_llm import start
    srv, url = start()
    try:
        llm = LLM(LLMConfig(base_url=url, model="mock-model", api="ollama"))
        assert llm.available()
        res = build(CASES, tmp_path / "o.rl", source="llm", cache_dir=tmp_path / "c", llm=llm, log=lambda *a: None)
        assert res["documents"] == 30
    finally:
        srv.shutdown(); srv.server_close()


def test_corroboration_graph(case):
    out, _ = case
    db = graph.connect(out, read_only=True)
    pairs = {tuple(sorted((r["a"], r["b"]))) for r in graph.q(db, "MATCH (a:Finding)-[:CORROBORATES]->(b:Finding) "
                                                                   "RETURN a.rule AS a, b.rule AS b")}
    strong = graph.q(db, "MATCH (a:Finding)-[c:CORROBORATES]->(b:Finding) WHERE c.shared_events > 0 "
                         "RETURN count(c) AS n")[0]["n"]
    lonely = graph.q(db, "MATCH (f:Finding {rule: 'R1'}) RETURN f.corroborations AS n")[0]["n"]
    independent = {}
    for r in graph.q(db, "MATCH (a:Finding)-[c:CORROBORATES]->(b:Finding) RETURN a.rule AS a, b.rule AS b, "
                         "c.independent AS ind"):
        independent.setdefault(tuple(sorted((r["a"], r["b"]))), set()).add(r["ind"])
    db.close()
    assert ("R6", "R7") in pairs and ("R2", "R8") in pairs and ("R3", "R4") in pairs
    assert strong >= 5
    # a shared suspect alone is not corroboration: R1 (Malika in two places) must not link to everything
    assert lonely <= 2
    # B13: R6 and R7 read the same ERP approvals (doc 14): related, not independent; R1 (docs 08, 09) and
    # R6 (doc 14) rest on different documents
    assert independent[("R6", "R7")] == {False} and independent[("R1", "R6")] == {True}


def test_documents_use_relative_paths(case):
    out, _ = case
    db = graph.connect(out, read_only=True)
    paths = [r["p"] for r in graph.q(db, "MATCH (d:Document) RETURN d.path AS p")]
    db.close()
    assert all(p.startswith("case_files/") for p in paths), paths[:3]


def test_incremental_upload_finds_kickback(tmp_path):
    out = tmp_path / "inc.rl"
    build(CASES, out, source="ground_truth", log=lambda *a: None)
    db = graph.connect(out)
    write_findings(db, run_rules(db))
    db.execute("MATCH (f:Finding {rule: 'R6'}) SET f.explanation = 'kept', f.explanation_source = 'llm:test'")
    db.close()
    rep = ingest_new(out, [UPLOAD], llm=None, cache_dir=tmp_path / "cache", log=lambda *a: None)
    assert [(f["rule"], f["facts"]["check"]) for f in rep["new_findings"]] == [("R4", "kickback")]
    db = graph.connect(out, read_only=True)
    findings = load_findings(db)
    db.close()
    s = score(findings, EXPECTED_AFTER_UPLOAD)
    assert s["recall"] == 1.0 and s["precision"] == 1.0, s
    r6 = next(f for f in findings if f["rule"] == "R6")
    assert r6["explanation"] == "kept"                       # LLM explanation survives a re-run
    kickback = next(f for f in findings if f["rule"] == "R4" and f["facts"].get("check") == "kickback")
    assert {c["rule"] for c in kickback["corroborated_by"]} >= {"R4", "R6", "R7"}
    # adding the same file twice changes nothing
    rep2 = ingest_new(out, [UPLOAD], llm=None, cache_dir=tmp_path / "cache", log=lambda *a: None)
    assert rep2["skipped"] and not rep2["new_findings"]
    db = graph.connect(out, read_only=True)
    meta = graph.q(db, "MATCH (m:CaseMeta) RETURN m.last_new_findings AS ids")[0]["ids"]
    db.close()
    assert meta == [kickback["id"]]                                # NEW markers persist in the case file


def test_incremental_upload_with_mock_llm(tmp_path):
    from alibi.llm import LLMConfig
    from tests.mock_llm import start
    out = tmp_path / "inc2.rl"
    build(CASES, out, source="ground_truth", log=lambda *a: None)
    db = graph.connect(out); write_findings(db, run_rules(db)); db.close()
    srv, url = start()
    try:
        rep = ingest_new(out, [UPLOAD], llm=LLM(LLMConfig(base_url=url, model="mock-model")), allow_reference=False,
                         cache_dir=tmp_path / "cache", log=lambda *a: None)
    finally:
        srv.shutdown(); srv.server_close()
    assert rep["documents"][0]["source"] == "llm:mock-model"
    assert [(f["rule"], f["facts"]["check"]) for f in rep["new_findings"]] == [("R4", "kickback")]


def test_eval_scores_reference_perfectly(tmp_path):
    from alibi.evaluate import evaluate, write_readme
    gt = json.loads(GT.read_text(encoding="utf-8"))
    cache = tmp_path / "cache"; cache.mkdir()
    for k, v in gt.items():
        if not k.startswith("_"):
            (cache / f"{k}.json").write_text(json.dumps(v), encoding="utf-8")
    res = evaluate(cache)
    assert res["events"]["precision"] == 1.0 and res["events"]["recall"] == 1.0
    assert res["findings"]["recall"] == 1.0 and res["findings"]["precision"] == 1.0
    readme = tmp_path / "R.md"
    readme.write_text("x\n<!-- EVAL:START -->\n<!-- EVAL:END -->\ny", encoding="utf-8")
    write_readme(res, "ref", readme); write_readme(res, "ref", readme)
    assert readme.read_text(encoding="utf-8").count("| ref |") == 1


def test_case_brief_tells_the_model_which_findings_are_independent(case):
    """The brief asks the model which findings confirm each other: it is given R10's answer (and the
    documents behind each finding) instead of guessing from the titles."""
    out, _ = case
    seen = {}

    class Recorder(LLM):
        def available(self):
            return True

        def chat(self, system, user, **k):
            seen["system"], seen["user"] = system, user
            return "brief"
    db = graph.connect(out, read_only=True)
    try:
        assert case_brief(db, Recorder())[0] == "brief"
    finally:
        db.close()
    r6 = next(b for b in seen["user"].split("\n[") if b.startswith("R6]"))
    lines = {ln.strip().split(":")[0]: ln for ln in r6.splitlines()[1:]}
    assert lines["documents"].strip() == "documents: 14_erp_payment_run_approvals"
    assert "[R1]" in lines["independent support (other documents)"]
    assert "[R7]" in lines["related, same documents or facts (not independent)"]
    assert "independent documents" in seen["system"]


def test_ask_refuses_writes(case, monkeypatch):
    out, _ = case

    class Evil(LLM):
        def chat(self, *a, **k):
            return "MATCH (n) DETACH DELETE n"
    with pytest.raises(ValueError):
        ask(Evil(), out, "delete everything")


# --- audit A8: an extraction is used only for the text it was made from ---
def test_a_cached_extraction_of_another_version_is_not_used(tmp_path):
    from alibi.extract import save_raw_cache
    out = tmp_path / "a8.rl"
    build(CASES, out, source="ground_truth", log=lambda *a: None)
    doc = tmp_path / "96_memo.txt"
    doc.write_text("12.03.2026 09:00 Malika Yusupova signed the memo.\n", encoding="utf-8")
    save_raw_cache(tmp_path / "cache", doc.stem, {"events": []}, text="an older version of the memo\n")
    with pytest.raises(RuntimeError, match="another version of this file"):
        ingest_new(out, [doc], llm=None, allow_reference=False, cache_dir=tmp_path / "cache", log=lambda *a: None)


def test_the_reference_extraction_is_only_for_the_file_it_was_made_for(tmp_path):
    out = tmp_path / "a8b.rl"
    build(CASES, out, source="ground_truth", log=lambda *a: None)
    edited = tmp_path / UPLOAD.name
    edited.write_text(UPLOAD.read_text(encoding="utf-8").replace("12,000.00", "21,000.00"), encoding="utf-8")
    with pytest.raises(RuntimeError, match="content differs"):
        ingest_new(out, [edited], llm=None, cache_dir=tmp_path / "cache", log=lambda *a: None)


def test_with_the_model_running_an_unrecorded_cache_entry_is_not_used(tmp_path):
    """An older cache entry that does not say which text it came from loses to a live run."""
    from alibi.extract import load_raw_cache, save_raw_cache, PROMPT_SHA256
    from alibi.llm import LLMConfig
    from tests.mock_llm import start
    out = tmp_path / "a8c.rl"
    build(CASES, out, source="ground_truth", log=lambda *a: None)
    save_raw_cache(tmp_path / "cache", UPLOAD.stem, {"events": []})
    srv, url = start()
    try:
        rep = ingest_new(out, [UPLOAD], llm=LLM(LLMConfig(base_url=url, model="mock-model")), allow_reference=False,
                         cache_dir=tmp_path / "cache", log=lambda *a: None)
    finally:
        srv.shutdown(); srv.server_close()
    assert rep["documents"][0]["source"] == "llm:mock-model"
    meta = load_raw_cache(tmp_path / "cache", UPLOAD.stem)["_alibi"]
    assert meta["model"] == "mock-model" and meta["prompt_sha256"] == PROMPT_SHA256 and meta["temperature"] == 0.0


def test_incremental_import_reextracts_a_verified_cache_from_another_model(tmp_path):
    from alibi.documents import read_document
    from alibi.extract import save_raw_cache, load_raw_cache, PROMPT_SHA256
    from alibi.llm import LLMConfig
    from tests.mock_llm import start
    out = tmp_path / "old-model.rl"
    build(CASES, out, source="ground_truth", log=lambda *a: None)
    cache = tmp_path / "cache"
    save_raw_cache(cache, UPLOAD.stem, {"events": []}, text=read_document(UPLOAD),
                   meta={"model": "old-model", "prompt_sha256": PROMPT_SHA256})
    srv, url = start()
    try:
        rep = ingest_new(out, [UPLOAD], llm=LLM(LLMConfig(base_url=url, model="mock-model")),
                         allow_reference=False, cache_dir=cache, log=lambda *a: None)
    finally:
        srv.shutdown(); srv.server_close()
    assert rep["documents"][0]["source"] == "llm:mock-model"
    assert load_raw_cache(cache, UPLOAD.stem)["_alibi"]["model"] == "mock-model"


def test_documents_record_their_provenance(tmp_path):
    """Plan 1.2, section 10: file bytes and text hashed separately, the reader named, and for a model
    run the model and prompt version stored on the document."""
    import hashlib
    from alibi.extract import PROMPT_SHA256
    from tests.mock_llm import start
    out = tmp_path / "prov.rl"
    build(CASES, out, source="ground_truth", log=lambda *a: None)
    srv, url = start()
    try:
        ingest_new(out, [UPLOAD], llm=LLM(LLMConfig(base_url=url, model="mock-model")), allow_reference=False,
                   cache_dir=tmp_path / "cache", log=lambda *a: None)
    finally:
        srv.shutdown(); srv.server_close()
    db = graph.connect(out, read_only=True)
    rows = {r["id"]: r for r in graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.file_sha256 AS f, d.sha256 AS t, "
                                            "d.parser AS p, d.model AS m, d.prompt_sha256 AS ps, d.extraction AS x")}
    db.close()
    ref = rows["11_bank_statement_AFG_operating_2026-03"]
    src = next(CASES.glob("11_bank_statement_AFG_operating_2026-03.*"))
    assert ref["f"] == hashlib.sha256(src.read_bytes()).hexdigest() and ref["t"] and ref["p"] == "plain text (UTF-8)"
    assert ref["m"] is None and ref["x"] == "reference"
    live = rows[UPLOAD.stem]
    assert live["m"] == "mock-model" and live["ps"] == PROMPT_SHA256 and live["x"] == "llm:mock-model"
