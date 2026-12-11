# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Work the app does again on every click in Professional mode.

Found while timing a judge's first launch (2026-12-11, Windows 11, no AI model running). Streamlit reruns
the whole script on every click. Each rerun checked for the AI model (a check of a port where nothing
listens takes about 4 s on Windows), the case summary checked a second time when the case was first
read, and the 16 finding graphs were drawn again (about 2 s). The model answer is now kept for
MODEL_CHECK_SECONDS (a sidebar button checks at once), the summary reuses it, and each finding graph is
drawn once."""
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]


def _professional(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from alibi.llm import LLM

    st.cache_data.clear()          # start cold, like a judge's first visit: no cached case data or model answer
    monkeypatch.setenv("ALIBI_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    calls = []

    def available(self):
        calls.append(self.cfg.base_url)
        return False

    monkeypatch.setattr(LLM, "available", available)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    assert not app.exception, [e.message for e in app.exception]
    assert calls == []             # Guided mode never asks for the model
    app.radio(key="workspace_mode").set_value("Professional").run()
    assert not app.exception, [e.message for e in app.exception]
    assert app.tabs
    return app, calls


def test_professional_mode_checks_for_the_model_once_not_on_every_click(monkeypatch):
    app, calls = _professional(monkeypatch)
    app.run()
    app.run()
    assert not app.exception, [e.message for e in app.exception]
    # one check for three runs, and none from the case summary (it used to make a second one)
    assert calls == ["http://127.0.0.1:9/v1"]
    assert any("checked again every 10 min" in c.value for c in app.sidebar.caption)


def test_the_check_now_button_asks_for_the_model_again(monkeypatch):
    app, calls = _professional(monkeypatch)
    assert len(calls) == 1
    app.button(key="model_recheck").click().run()
    assert not app.exception, [e.message for e in app.exception]
    assert len(calls) == 2         # the button dropped the kept answer
    app.run()
    assert len(calls) == 2         # and the new answer is kept again


def test_professional_reruns_reuse_the_finding_graphs(monkeypatch):
    from pyvis.network import Network

    drawn = []
    real = Network.generate_html

    def counting(self, *args, **kwargs):
        drawn.append(1)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Network, "generate_html", counting)
    app, _ = _professional(monkeypatch)
    first = len(drawn)
    assert first >= 2              # the finding graphs and the case graph
    app.run()
    assert not app.exception, [e.message for e in app.exception]
    assert len(drawn) - first == 1   # only the case graph, which follows the filters, is drawn again


def test_document_import_still_asks_for_the_model_itself():
    src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "@st.cache_data(ttl=MODEL_CHECK_SECONDS" in src and "MODEL_CHECK_SECONDS = 600" in src
    # ingest_new checks for the model when it runs, so a model started a few seconds ago is used
    assert "rep = ingest_new(case_path, paths, llm=llm, log=st.write)" in src


def test_with_a_model_running_the_case_summary_still_asks_it(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from alibi.llm import LLM

    st.cache_data.clear()
    monkeypatch.setenv("ALIBI_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    asked = []
    monkeypatch.setattr(LLM, "available", lambda self: True)

    def chat(self, system, user, **kwargs):
        asked.append(user)
        return "Summary written by the model."

    monkeypatch.setattr(LLM, "chat", chat)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    app.radio(key="workspace_mode").set_value("Professional").run()
    assert not app.exception, [e.message for e in app.exception]
    assert len(asked) == 1         # the kept answer "running" reaches the case summary, which asks the model
    assert any("written by the local AI" in m.value for m in app.markdown)
    assert not [b for b in app.sidebar.button if b.key == "model_recheck"]   # no check-now button while running
