# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Public UI, independent challenge cases and read-only evidence exports."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
import pytest
from alibi.judge import build_challenge, sample_documents
from alibi.report import evidence_report, report_json
from alibi.pipeline import ROOT

@pytest.mark.parametrize("closed,expected", [(True,1),(False,0)])
def test_challenge_and_report(tmp_path, closed, expected):
    original=hashlib.sha256((ROOT/"case.rl").read_bytes()).hexdigest()
    path,result=build_challenge(tmp_path,sample_documents(closed,1700))
    assert result=={"documents":3,"events":3,"findings":expected,"integrity":True}
    before=path.read_bytes()
    data=json.loads(report_json(path))
    assert data["integrity"]["ok"] and data["latest_rule_run"]["rules_sha256"]
    assert data["audit_head"] and len(data["findings"])==expected
    assert len(data["documents"])==3
    assert all(d["extraction"]=="structured:alibi-ledger-v1" for d in data["documents"])
    if expected:
        f=data["findings"][0]
        assert f["rule"]=="R4" and len(f["evidence_docs"])==3
        assert len({s["doc"] for e in f["evidence"] for s in e["sources"]})==3
        assert all(s["line"]==3 for e in f["evidence"] for s in e["sources"])
        assert f["rule_explanation"]
    assert path.read_bytes()==before
    assert hashlib.sha256((ROOT/"case.rl").read_bytes()).hexdigest()==original

def test_bad_upload_is_not_published(tmp_path):
    with pytest.raises(ValueError):
        build_challenge(tmp_path,{"../escape.txt":b"data"})
    assert not list(tmp_path.iterdir())

def test_bad_content_is_not_published(tmp_path):
    with pytest.raises(ValueError):
        build_challenge(tmp_path,{"a.txt":b"bad"})
    assert not list(tmp_path.iterdir())

def test_streamlit_challenge_and_report(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("ALIBI_LLM_BASE_URL","http://127.0.0.1:9/v1")
    app=AppTest.from_file(str(ROOT/"app.py"),default_timeout=90).run()
    assert not app.exception
    app.button(key="judge_build").click().run()
    assert not app.exception, [e.message for e in app.exception]
    path=Path(app.session_state["case_file_input"])
    assert path != ROOT/"case.rl"
    assert evidence_report(path)["integrity"]["counts"]["findings"]==1
    app.button(key="prepare_report").click().run()
    assert not app.exception, [e.message for e in app.exception]
    assert json.loads(app.session_state["prepared_report"][1])["integrity"]["ok"]
    app.checkbox(key="judge_closed").set_value(False).run()
    app.button(key="judge_build").click().run()
    assert not app.exception, [e.message for e in app.exception]
    other=Path(app.session_state["case_file_input"])
    assert other != path and evidence_report(other)["integrity"]["counts"]["findings"]==0
    app.button(key="judge_return").click().run()
    assert not app.exception
    assert Path(app.session_state["case_file_input"])==ROOT/"case.rl"
    app.session_state["judge_workspace"].cleanup()


@pytest.mark.parametrize("change,message", [
    (lambda b: b"\xef\xbb\xbf" + b, "a.txt: The file starts with a byte order mark"),
    (lambda b: b.decode().encode("utf-16"), "a.txt: not UTF-8 text"),
    (lambda b: b + b"\n", "a.txt: Ledger line 4 is empty"),
])
def test_a_rejected_file_says_what_to_fix(tmp_path, change, message):
    good = sample_documents(True, 1000)["challenge_1.txt"]
    with pytest.raises(ValueError, match=message):
        build_challenge(tmp_path, {"a.txt": change(good)})
    assert not list(tmp_path.iterdir())

def test_report_command_writes_utf8_whatever_the_console(tmp_path):
    """A name outside the console's code page must neither stop the export nor change in it."""
    from alibi import graph
    path, _ = build_challenge(tmp_path, sample_documents(True, 1000))
    db = graph.connect(path)
    try:
        db.execute("MATCH (f:Finding) SET f.title = $t", {"t": "Счёт → İstanbul"})
    finally:
        db.close()
    run = subprocess.run([sys.executable, "-m", "alibi", "report", "--case", str(path)], cwd=ROOT,
                         env={**os.environ, "PYTHONIOENCODING": "cp1252"}, capture_output=True)
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout.decode("utf-8"))["findings"][0]["title"] == "Счёт → İstanbul"

def test_a_path_names_the_currency_of_the_transfer(tmp_path):
    from alibi import graph
    from alibi.agent import connect_dots, describe_path
    docs = {k: v.replace(b"|USD|", b"|EUR|") for k, v in sample_documents(False, 1000).items()}
    path, _ = build_challenge(tmp_path, docs)
    for case, a, b, text in ((path, "acct:zz0000000301", "acct:zz0000000302", "paid EUR 1,000 to"),
                             (ROOT / "case.rl", "org:caspian_route_logistics", "person:rustam_aliev", "paid USD 40,000 to Ostrava")):
        db = graph.connect(case, read_only=True)
        try:
            assert text in describe_path(connect_dots(db, a, b))
        finally:
            db.close()

def _texts(app):
    return [m.value for m in app.markdown]

def test_streamlit_describes_a_ledger_case_as_accounts(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("ALIBI_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    app.radio(key="workspace_mode").set_value("Professional").run()
    assert not app.exception
    assert {m.label: m.value for m in app.metric}["People & firms"] == "47"
    assert any(t.startswith("**16 findings** · explained") for t in _texts(app))
    flow = next(t.value for t in app.text_area if t.label == "Cypher (read-only)")
    app.button(key="judge_build").click().run()
    metrics = {m.label: m.value for m in app.metric}
    assert metrics["Accounts"] == "3" and "People & firms" not in metrics
    assert any(t.startswith("**1 finding** · explained") for t in _texts(app))
    assert any("points to a person" in i.value for i in app.info)
    app.checkbox(key="judge_closed").set_value(False).run()
    app.button(key="judge_build").click().run()
    assert not app.exception and "**0 findings**" in _texts(app)
    app.session_state["judge_workspace"].cleanup()
    # the ready-made query names the holders the documents state, and falls back to the account
    from alibi import graph
    rows = graph.read_query(ROOT / "case.rl", flow)["rows"]
    assert any(r["sender"] == "Aurelis Freight Group LLC" for r in rows) and all(r["sender"] and r["recipient"] for r in rows)
