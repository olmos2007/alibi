"""Public UI, independent challenge cases and read-only evidence exports."""
import hashlib
import json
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
