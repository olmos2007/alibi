# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Roadmap 1.4, section 15-16 (audit B8, B9): every finding records the rule run that produced it, the
case keeps an audit trail of what was done to it, and `alibi check` reports a case that no longer
holds what ALIBI guarantees. Each tampering test changes one thing in a copy of a good case."""
import hashlib
import json
import shutil

import pytest

from alibi import audit, graph
from alibi.cli import main
from alibi.integrity import check
from alibi.extract import save_raw_cache
from alibi.pipeline import ROOT, build, ingest_new
from alibi.rules import RULES, rule_sha256, rules_sha256, run_rules, write_findings

UPLOAD = ROOT / "demo_upload" / "31_bank_statement_rustam_aliev_personal_2026-04.txt"


@pytest.fixture(scope="module")
def good(tmp_path_factory):
    out = tmp_path_factory.mktemp("good") / "case.rl"
    build(ROOT / "case_files", out, source="ground_truth", log=lambda *a: None)
    db = graph.connect(out)
    try:
        write_findings(db, run_rules(db))
    finally:
        db.close()
    return out


@pytest.fixture
def case(good, tmp_path):
    """A copy of the good case, open for writing."""
    path = tmp_path / "case.rl"
    shutil.copy2(good, path)
    db = graph.connect(path)
    yield db
    db.close()


def failed(db) -> dict:
    return {c["check"]: c["examples"] for c in check(db)["checks"] if not c["ok"]}


def test_a_freshly_built_case_passes_every_check(case):
    res = check(case)
    assert res["ok"], failed(case)
    assert res["counts"] == {"documents": 30, "events": 104, "findings": 16, "held_back": 0,
                             "audit_entries": 2, "rule_runs": 1}
    assert not res["warnings"]


def test_the_audit_trail_records_the_build_and_the_rule_run(case):
    build_entry, rules_entry = audit.trail(case)
    assert (build_entry["seq"], build_entry["action"], rules_entry["seq"], rules_entry["action"]) == \
        (1, "build", 2, "rules")
    docs = build_entry["details"]["documents"]
    assert len(docs) == 30 and all(len(d["sha256"]) == 64 and d["extraction"] == "reference" for d in docs)
    assert rules_entry["details"]["findings"] == 16 and rules_entry["details"]["rules_sha256"] == rules_sha256()
    assert rules_entry["prev"] == build_entry["sha"]


def test_every_finding_links_to_the_rule_run_that_produced_it(case):
    run = graph.q(case, "MATCH (r:RuleRun) RETURN r {.*} AS r")[0]["r"]
    assert run["findings"] == 16 and run["audit_seq"] == 2 and run["rules_sha256"] == rules_sha256()
    assert run["rule_sha256"] == [rule_sha256(r) for r in RULES]
    assert json.loads(run["params_json"])["R1"] == next(r.params for r in RULES if r.id == "R1")
    rows = graph.q(case, "MATCH (f:Finding)-[:FROM_RUN]->(r:RuleRun) RETURN f.rule AS rule, f.rule_sha256 AS sha")
    shas = {r.id: rule_sha256(r) for r in RULES if not r.check}
    assert len(rows) == 16 and all(r["sha"] in {rule_sha256(x) for x in RULES} for r in rows)
    assert all(r["sha"] == shas[r["rule"]] for r in rows if r["rule"] in shas)


def test_a_second_rule_run_is_appended_and_the_findings_move_to_it(case):
    write_findings(case, run_rules(case))
    assert [e["action"] for e in audit.trail(case)] == ["build", "rules", "rules"]
    runs = graph.q(case, "MATCH (r:RuleRun) RETURN r.id AS id, r.new_findings AS new ORDER BY r.audit_seq")
    assert [r["new"] for r in runs] == [16, 0]
    assert graph.q(case, "MATCH (:Finding)-[:FROM_RUN]->(r:RuleRun) RETURN collect(DISTINCT r.id) AS ids")[0]["ids"] \
        == [runs[-1]["id"]]
    assert check(case)["ok"], failed(case)


def test_an_import_is_recorded_with_the_document_and_its_source(case, tmp_path):
    case.close()
    path = tmp_path / "case.rl"
    rep = ingest_new(path, [UPLOAD], source="llm", log=lambda *a: None)
    db = graph.connect(path)
    try:
        trail = audit.trail(db)
        assert [e["action"] for e in trail] == ["build", "rules", "import", "rules"]
        doc = trail[2]["details"]["documents"][0]
        assert doc["id"] == UPLOAD.stem and doc["extraction"] == "reference" and doc["admitted"] > 0
        assert trail[3]["details"]["findings"] == rep["total_findings"]
        assert check(db)["ok"], failed(db)
    finally:
        db.close()


def test_a_changed_audit_entry_is_detected(case):
    case.execute("MATCH (a:AuditEntry {seq: 1}) SET a.details_json = '{\"documents\": []}'")
    assert any("entry 1 (build) was changed after it was written" in x for x in failed(case)["audit_trail"])


def test_a_removed_audit_entry_is_detected(case):
    case.execute("MATCH (a:AuditEntry {seq: 1}) DELETE a")
    why = failed(case)["audit_trail"]
    assert "entry 1 missing" in why and any("does not follow" in x for x in why)


def test_a_removed_rule_run_entry_is_detected_through_its_rule_run(case):
    """Removing the last entry leaves no gap in the numbering; the rule run still points to it."""
    case.execute("MATCH (a:AuditEntry {seq: 2}) DELETE a")
    assert any("refers to audit entry 2, which is missing" in x for x in failed(case)["audit_trail"])


def test_a_case_without_audit_trail_fails(case):
    case.execute("MATCH (a:AuditEntry) DELETE a")
    assert "no audit trail" in failed(case)["audit_trail"][0]


def test_changed_document_text_is_detected(case):
    case.execute("MATCH (d:Document {id: '11_bank_statement_AFG_operating_2026-03'}) "
                 "SET d.text = replace(d.text, '49,800.00', '49,000.00')")
    assert failed(case)["document_hashes"] == ["11_bank_statement_AFG_operating_2026-03"]


STATEMENT = "11_bank_statement_AFG_operating_2026-03"


def test_a_document_changed_with_its_hash_is_detected_through_the_audit_trail(case):
    """G1-4: text and d.sha256 changed together pass document_hashes; the build entry still records the
    SHA-256 the document had when it was added."""
    case.execute("MATCH (d:Document {id: $id}) SET d.text = replace(d.text, '49,800.00', '49,000.00')",
                 {"id": STATEMENT})
    text = graph.q(case, "MATCH (d:Document {id: $id}) RETURN d.text AS t", {"id": STATEMENT})[0]["t"]
    case.execute("MATCH (d:Document {id: $id}) SET d.sha256 = $sha",
                 {"id": STATEMENT, "sha": hashlib.sha256(text.encode()).hexdigest()})
    f = failed(case)
    assert "document_hashes" not in f
    [why] = f["documents_in_audit_trail"]
    assert why.startswith(STATEMENT + ": its text has SHA-256 ") and "audit entry 1 recorded" in why


def test_a_document_added_or_removed_by_another_tool_is_detected(case):
    case.execute("CREATE (:Document {id: 'planted', text: 'x', sha256: $sha})",
                 {"sha": hashlib.sha256(b"x").hexdigest()})
    case.execute("MATCH (d:Document {id: $id}) DETACH DELETE d", {"id": STATEMENT})
    assert set(failed(case)["documents_in_audit_trail"]) == {
        "planted: no build or import entry records it", STATEMENT + ": recorded by audit entry 1, not in the case"}


def test_a_replaced_document_passes_and_its_earlier_versions_are_checked(case, tmp_path):
    """An import that replaces a document records the new SHA-256; the old one stays in
    d.previous_sha256 and must be one the trail recorded."""
    case.close()
    path, doc = tmp_path / "case.rl", tmp_path / "97_note.txt"
    for text in ("20.04.2026 09:00 Malika Yusupova was seen in a hurry.\n", "Correction: nobody was seen.\n"):
        doc.write_text(text, encoding="utf-8")
        save_raw_cache(tmp_path / "cache", "97_note", {"events": []})
        ingest_new(path, [doc], source="llm", allow_reference=False, cache_dir=tmp_path / "cache", log=lambda *a: None)
    db = graph.connect(path)
    try:
        assert [e["action"] for e in audit.trail(db)] == ["build", "rules", "import", "rules", "import", "rules"]
        assert check(db)["ok"], failed(db)
        db.execute("MATCH (d:Document {id: '97_note'}) SET d.previous_sha256 = [$sha]", {"sha": "0" * 64})
        assert failed(db) == {"documents_in_audit_trail": ["97_note: earlier version 000000000000 is not in the "
                                                           "audit trail"]}
    finally:
        db.close()


def test_a_quote_that_is_not_in_its_document_is_detected(case):
    case.execute("MATCH (:Event)-[s:SOURCED_FROM]->(:Document {id: '11_bank_statement_AFG_operating_2026-03'}) "
                 "WHERE s.quote STARTS WITH '12.03.2026' SET s.quote = '12.03.2026  16:22  49,000.00'")
    assert any("[11_bank_statement_AFG_operating_2026-03:" in x for x in failed(case)["quotes_in_documents"])


def test_a_quote_on_another_line_than_recorded_is_detected(case):
    case.execute("MATCH (:Event)-[s:SOURCED_FROM]->(:Document {id: '11_bank_statement_AFG_operating_2026-03'}) "
                 "WHERE s.quote STARTS WITH '12.03.2026' SET s.line = s.line + 1")
    assert "quotes_in_documents" in failed(case)


def test_an_event_without_source_or_admissibility_is_detected(case):
    case.execute("CREATE (:Event {id: 'ev:planted', kind: 'PAYMENT', at: datetime('2026-03-12T10:00:00+05:00'), "
                 "derived: false, admissible: true, grounded: true})")
    case.execute("MATCH (e:Event) WHERE e.kind = 'BADGE_IN' WITH e LIMIT 1 SET e.unverified = ['date']")
    f = failed(case)
    assert f["events_have_sources"] == ["ev:planted"]
    assert len(f["events_admissible"]) == 1 and f["events_admissible"][0].endswith("[16_access_control_log_HQ_2026-03-12]")


def test_a_held_back_item_linked_into_the_graph_is_detected(case):
    case.execute("CREATE (:Quarantine {id: 'q:planted', item: 'event', kind: 'PAYMENT', reasons: ['x'], doc: 'd'})")
    case.execute("MATCH (x:Quarantine {id: 'q:planted'}), (p:Person {id: 'person:rustam_aliev'}) "
                 "CREATE (x)-[:INVOLVES {role: 'payer'}]->(p)")
    assert failed(case)["quarantine_isolated"] == ["q:planted"]


def test_a_finding_on_held_back_evidence_or_without_rule_run_is_detected(case):
    case.execute("CREATE (:Quarantine {id: 'q:x', item: 'event', kind: 'PAYMENT', reasons: ['x'], doc: 'd'})")
    case.execute("CREATE (:Finding {id: 'finding:planted', rule: 'R1', title: 'planted'})")
    case.execute("MATCH (f:Finding {id: 'finding:planted'}), (x:Quarantine {id: 'q:x'}) CREATE (f)-[:EVIDENCE]->(x)")
    f = failed(case)
    assert "finding:planted -> Quarantine" in f["findings_have_evidence"]
    assert "finding:planted" in f["findings_have_rule_run"]
    assert any("produced 16 findings, the case has 17" in x for x in f["findings_have_rule_run"])


def test_a_paid_edge_without_its_payment_is_detected(case):
    case.execute("MATCH (a:Account)-[p:PAID]->(:Account) WITH p LIMIT 1 SET p.event_id = 'ev:gone'")
    assert failed(case)["paid_edges_have_payments"] == ["ev:gone"]


def test_changed_rules_are_a_warning_not_a_failure(case, monkeypatch):
    monkeypatch.setattr("alibi.integrity.rules_sha256", lambda rules: "0" * 64)
    res = check(case)
    assert res["ok"] and any("the rules changed since the last run" in w for w in res["warnings"])


def test_the_guard_says_which_field_failed(case):
    """A fact with an unverified date reached the graph (another tool wrote it): the guard moves it and
    the reason names the date, not the time (the old text said 'time not stated' for every case)."""
    case.execute("MATCH (e:Event {kind: 'BADGE_IN'})-[:SOURCED_FROM]->(:Document) WITH e LIMIT 1 "
                 "SET e.unverified = ['date']")
    run_rules(case)
    held = graph.q(case, "MATCH (x:Quarantine) RETURN x.reasons AS reasons")
    assert held and held[0]["reasons"] == ["date is not the one the document gives (found in the graph before the "
                                           "rules ran)"]
    assert audit.trail(case)[-1]["action"] == "quarantine"


def test_cli_check_exit_codes(good, tmp_path):
    path = tmp_path / "case.rl"
    shutil.copy2(good, path)
    assert main(["check", "--case", str(path)]) == 0
    db = graph.connect(path)
    try:
        db.execute("MATCH (a:AuditEntry {seq: 1}) SET a.action = 'import'")
    finally:
        db.close()
    assert main(["check", "--case", str(path), "--json"]) == 1


@pytest.mark.skipif(not shutil.which("git"), reason="git is not installed")
def test_a_rebuilt_case_file_does_not_mark_the_code_dirty(tmp_path):
    """Found when the shipped case.rl was rebuilt: case.rl is tracked, so writing it made every audit
    entry of its own build say '<commit>-dirty'. Case files are output; a code change still counts."""
    import subprocess

    def git(*args):
        return subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                               "-c", "commit.gpgsign=false", *args], cwd=tmp_path, check=True,
                              capture_output=True, text=True).stdout.strip()

    git("init", "-q")
    (tmp_path / "rules.py").write_text("LIMIT = 1\n")
    (tmp_path / "case.rl").write_bytes(b"case as committed")
    git("add", ".")
    git("commit", "-q", "-m", "fixture")
    sha = git("rev-parse", "HEAD")
    commit = audit.code_commit.__wrapped__          # the cached one describes this checkout
    assert commit(tmp_path) == sha
    (tmp_path / "case.rl").write_bytes(b"case rebuilt")
    assert commit(tmp_path) == sha
    (tmp_path / "rules.py").write_text("LIMIT = 2\n")
    assert commit(tmp_path) == sha + "-dirty"
