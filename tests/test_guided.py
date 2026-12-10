# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Guided defaults, no LLM, same case and evidence across workspace switches."""
import hashlib
from pathlib import Path
from alibi.pipeline import ROOT
from alibi.guided import overview, finding_evidence
from alibi.llm import LLM


def test_guided_read_only_sources():
    path=ROOT/"case.rl"
    before=hashlib.sha256(path.read_bytes()).hexdigest()
    data=overview(path)
    assert data["documents"]==30 and len(data["findings"])==16
    for f in data["findings"]:
        pack=finding_evidence(path,f["id"])
        assert pack and any(e["sources"] for e in pack)
    assert hashlib.sha256(path.read_bytes()).hexdigest()==before


def test_guided_default_and_switch_preserves_case(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("ALIBI_LLM_BASE_URL","http://127.0.0.1:9/v1")
    def no_llm(*a,**kw): raise AssertionError("Guided must not contact the model")
    with monkeypatch.context() as m:
        m.setattr(LLM,"available",no_llm)
        app=AppTest.from_file(str(ROOT/"app.py"),default_timeout=90).run()
        assert not app.exception
        assert app.radio(key="workspace_mode").value=="Guided"
        assert not app.tabs and not app.text_area
        assert {m.label:m.value for m in app.metric}["Findings"]=="16"
        assert len(app.selectbox(key="guided_finding").options)==16
        app.button(key="judge_build").click().run()
        assert not app.exception, [e.message for e in app.exception]
        path=Path(app.session_state["case_file_input"])
        assert path!=ROOT/"case.rl"
        assert {m.label:m.value for m in app.metric}["Findings"]=="1"
    before=hashlib.sha256(path.read_bytes()).hexdigest()
    app.button(key="open_professional").click().run()
    assert not app.exception, [e.message for e in app.exception]
    assert app.radio(key="workspace_mode").value=="Professional"
    assert Path(app.session_state["case_file_input"])==path
    assert len(app.tabs)==6
    app.radio(key="workspace_mode").set_value("Guided").run()
    assert not app.exception
    assert Path(app.session_state["case_file_input"])==path
    assert {m.label:m.value for m in app.metric}["Findings"]=="1"
    assert hashlib.sha256(path.read_bytes()).hexdigest()==before
    app.session_state["judge_workspace"].cleanup()
