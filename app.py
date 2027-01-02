# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""ALIBI investigator UI (streamlit run app.py). Works only with the local case.rl."""
from __future__ import annotations

import html
import json
import os
import tempfile
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components
from pyvis.network import Network

from alibi import graph
from alibi.agent import ask_full, case_brief, connect_dots, describe_path, evidence_pack, explain_all, suspect_board
from alibi.documents import SUFFIXES
from alibi.hybrid_search import render_hybrid
from alibi.centrality import render_centrality
from alibi.evidence_experience import LEVELS, render_academy, render_explanation, render_lab, render_verification
from alibi.integrity import possible_same_entities
from alibi.llm import LLM
from alibi.presets import load_recorded, run_preset
from alibi.by_hand_ui import render as render_by_hand
from alibi.pipeline import ingest_new
from alibi.private import LOCKED, MIN_PASSWORD, Locked, is_locked, lock, unlock, with_copy, write_private
from alibi.rules import META_RULES, RULES, fmt_dt, load_findings, run_rules, write_findings
from alibi.settings import SettingsError, from_db as case_settings, zone_info


def fitted(net: Network) -> str:
    """pyvis html that fits the view after layout (offline JS)."""
    h = net.generate_html()
    fit = ("var _fit = function(){ network.fit({animation: false}); };"
           "network.once('stabilizationIterationsDone', function(){ network.setOptions({physics: false}); _fit(); });"
           "setTimeout(function(){ network.setOptions({physics: false}); _fit(); }, 3000);"
           # hidden tabs have width 0: refit on resize
           "new ResizeObserver(function(){ network.redraw(); _fit(); }).observe(container);")
    h = h.replace("return network;", fit + "\n                  return network;", 1)
    h = h.replace("border: 1px solid lightgray;", "border: none;")
    return h.replace("</head>", "<style>body{background:transparent;margin:0}.card{background:transparent;border:none}</style></head>", 1)

ROOT = Path(__file__).resolve().parent

st.set_page_config(page_title="CONTRANEXIS - forensic graph", page_icon=":mag:", layout="wide")

# --- colours ---
SEV = {  # colour + icon + label
    "critical": ("#dc3c3d", "▲ CRITICAL"),
    "high": ("#f18a59", "◆ HIGH"),
    "medium": ("#fbb315", "● MEDIUM"),
    "low": ("#9c9c9c", "○ LOW"),
}
LABEL_STYLE = {  # colour + shape per node type
    "Person": ("#338ced", "dot"), "Organization": ("#e76624", "box"), "Account": ("#00a888", "diamond"),
    "Device": ("#d28e05", "triangle"), "Location": ("#e24d8b", "square"), "File": ("#0aac23", "star"),
    "Contract": ("#9887ef", "hexagon"), "Event": ("#6b6b6b", "dot"), "Document": ("#9c9c9c", "ellipse"),
}
BASIS_COLOR = {"record": "#338ced", "testimony": "#e76624"}
EXTRACTION_LABEL = {"reference": "stored reference extraction, not a live AI run",
                    "cache": "extraction cached from an earlier AI run",
                    "code": "read by code, no AI model",
                    "structured:alibi-ledger-v1": "read now by the strict ledger adapter (no AI or cached extraction)",
                    "structured:booked-payment-csv-v1": "read now by the strict payment CSV adapter (no AI or cached extraction)",
                    "structured:swift-mt103": "read now by the exact SWIFT MT103 reader (no AI or cached extraction)",
                    "structured:swift-mt940": "read now by the exact SWIFT MT940 reader (no AI or cached extraction)",
                    "structured:iso20022-camt": "read now by the exact ISO 20022 reader (no AI or cached extraction)"}
NEW_COLOR = "#fbb315"   # always paired with the text label NEW
UPLOAD_DIR = ROOT / "uploads"
MODEL_CHECK_SECONDS = 600   # the sidebar also has a button to check at once


@st.cache_data(ttl=MODEL_CHECK_SECONDS, show_spinner=False)
def local_model_running(base_url: str, model: str) -> bool:
    """Whether the configured AI model answers, remembered for MODEL_CHECK_SECONDS. Streamlit reruns this
    script on every click, and on Windows a check of a port where nothing listens takes about 4 s
    (localhost tries ::1, then 127.0.0.1): without a model, Professional mode waited that long on each
    click. The arguments are the cache key, so another endpoint or model is checked anew. Importing
    documents needs no model."""
    return LLM().available()


st.markdown("""
<style>
  /* deep-space theme: nebula glow + two star layers over a dark violet base */
  .stApp {
    background:
      radial-gradient(1.5px 1.5px at 12% 18%, #fff 50%, transparent 51%),
      radial-gradient(1px 1px at 73% 9%, #e9d5ff 50%, transparent 51%),
      radial-gradient(1.5px 1.5px at 41% 63%, #fff 50%, transparent 51%),
      radial-gradient(1px 1px at 88% 72%, #c4b5fd 50%, transparent 51%),
      radial-gradient(1px 1px at 27% 86%, #fff 50%, transparent 51%),
      radial-gradient(1.2px 1.2px at 59% 34%, #f5d0fe 50%, transparent 51%),
      radial-gradient(2px 2px at 33% 41%, rgba(255,255,255,.9) 50%, transparent 51%),
      radial-gradient(1px 1px at 81% 55%, #fff 50%, transparent 51%),
      radial-gradient(ellipse 35% 30% at 70% 60%, rgba(168, 85, 247, .22), transparent 70%),
      radial-gradient(ellipse 60% 45% at 12% 8%, rgba(150, 70, 255, .62), transparent 70%),
      radial-gradient(ellipse 50% 40% at 88% 22%, rgba(240, 80, 210, .42), transparent 70%),
      radial-gradient(ellipse 70% 50% at 55% 105%, rgba(80, 110, 255, .45), transparent 70%),
      #0b0618;
    background-size: 340px 340px, 420px 420px, 380px 380px, 460px 460px, 300px 300px, 520px 520px,
                     610px 610px, 270px 270px, 100% 100%, 100% 100%, 100% 100%, 100% 100%, 100% 100%;
    background-attachment: fixed;
  }
  [data-testid="stHeader"] {background: transparent;}
  [data-testid="stSidebar"] {background: linear-gradient(180deg, rgba(38, 16, 82, .92), rgba(16, 8, 38, .94));
                             border-right: 1px solid rgba(177, 108, 255, .35);}
  [data-testid="stExpander"] details {background: rgba(24, 12, 52, .62); border: 1px solid rgba(177, 108, 255, .30);
                                      border-radius: 10px; backdrop-filter: blur(4px);}
  [data-testid="stMetricValue"] {color: #f5edff; text-shadow: 0 0 18px rgba(177, 108, 255, .55);}
  [role="tab"][aria-selected="true"] p {color: #d8b4fe; text-shadow: 0 0 10px rgba(216, 180, 254, .7);}
  .block-container {padding-top: 3.2rem;}
  p.alibi-title {font-family: ui-monospace, 'JetBrains Mono', Menlo, monospace !important; letter-spacing: .22em;
                font-size: 3rem !important; line-height: 1.15 !important; font-weight: 800; margin: 0; display: inline-block;
                background: linear-gradient(90deg, #c084fc, #f472b6 45%, #818cf8 80%, #67e8f9);
                -webkit-background-clip: text; background-clip: text; color: transparent;
                filter: drop-shadow(0 0 10px rgba(216, 160, 255, .95)) drop-shadow(0 0 28px rgba(168, 85, 247, .8));}
  p.alibi-sub {color: #c9b8f5 !important; margin-top: -2px;}
  .chip {display:inline-block; padding:1px 8px; border-radius:4px; font-size:.75rem; font-weight:700;
         font-family: ui-monospace, Menlo, monospace; color:#191919; margin-right:6px;}
  .rulechip {display:inline-block; padding:1px 7px; border-radius:4px; font-size:.75rem;
             border:1px solid rgba(177,108,255,.55); color:#e6dcff; font-family: ui-monospace, Menlo, monospace; margin-right:6px;}
  .quote {font-family: ui-monospace, Menlo, monospace; font-size: .8rem; background: rgba(120,70,220,.16);
          border-left: 3px solid #a855f7; padding: 4px 8px; margin: 2px 0 6px 0; white-space: pre-wrap;}
  .src {color:#b9a9e0; font-size:.75rem; font-family: ui-monospace, Menlo, monospace;}
  .hint {color:#d9ccf7; font-size:.86rem;}
  .why {color:#b9a9e0; font-size:.8rem;}
  .local {color:#0aac23; font-weight:600;}
  .doc pre {font-size: .78rem;}
  mark.ev {background: rgba(242,166,0,.30); color: inherit; padding: 0;}
</style>
""", unsafe_allow_html=True)

# --- sidebar ---
with st.sidebar:
    st.markdown("### Workspace")
    workspace_mode = st.radio("Interface mode", ["Guided", "Professional"], key="workspace_mode",
                              help="Guided: a step-by-step read-only overview. Professional: full investigation tools.")
    guided = workspace_mode == "Guided"
    explanation_level = st.radio("Explanation detail", LEVELS, index=1, key="explanation_level")
    st.caption("Start with one finding and its evidence." if guided else "Full investigation, graph, timeline and queries.")
    # server is bound to 127.0.0.1 in .streamlit/config.toml: case files are not exposed on the LAN
    if "judge_next_case" in st.session_state:
        st.session_state["case_file_input"] = st.session_state.pop("judge_next_case")
    with st.expander("Case file", expanded=not guided):
        case_path = Path(st.text_input("Relate file", value=str(ROOT / "case.rl"), key="case_file_input"))
        if not guided and case_path.is_file():
            with st.form("lock", clear_on_submit=True, border=False):
                first = st.text_input("Lock with a password", type="password", key="lock_password",
                                      help=f"At least {MIN_PASSWORD} characters. Without the password nobody can open the case again.")
                second = st.text_input("The same password again", type="password", key="lock_password_again")
                if st.form_submit_button("Lock this case"):
                    try:
                        if first != second:
                            raise Locked("The two passwords are different. Nothing was changed.")
                        with st.spinner("Locking..."):
                            lock(with_copy(case_path), first)
                        st.cache_data.clear()
                    except Locked as e:
                        st.error(str(e))
    with st.expander("Judge challenge — live, no AI", expanded=guided):
        from alibi.judge import build_challenge, sample_documents
        st.caption("Build a separate local case from booked payments. Accepts ALIBI-LEDGER/1 text or a supported CSV/TSV. The original case stays unchanged.")
        mode = st.radio("Challenge input", ["Synthetic transfers", "My structured files"], key="judge_mode")
        documents = None
        if mode == "Synthetic transfers":
            closed = st.checkbox("Close the money loop", value=True, key="judge_closed")
            amount = st.number_input("Initial transfer (USD)", min_value=100, max_value=100000, value=1000, step=100, key="judge_amount")
            documents = sample_documents(closed, int(amount))
        else:
            ledger_uploads = st.file_uploader("Structured payment files", type=["txt", "csv", "tsv"], accept_multiple_files=True, key="judge_upload")
            st.caption("1–10 files, up to 300 transfers. CSV/TSV: timestamp, from_account, to_account, amount, currency, status (BOOKED). Explicit time offset required. Files stay local.")
            if ledger_uploads and len({u.name for u in ledger_uploads}) == len(ledger_uploads):
                if sum(u.size for u in ledger_uploads) <= 256000:
                    documents = {u.name: u.getvalue() for u in ledger_uploads}
                else:
                    st.warning("Files exceed the interactive input limit.")
            elif ledger_uploads:
                st.warning("Duplicate file names.")
        if st.button("Build and inspect fresh case", key="judge_build", disabled=not documents):
            try:
                if "judge_workspace" not in st.session_state:
                    st.session_state["judge_workspace"] = tempfile.TemporaryDirectory(prefix="alibi-judge-")
                with st.spinner("Building and checking the new Relate case..."):
                    out, result = build_challenge(Path(st.session_state["judge_workspace"].name), documents)
                st.session_state["judge_next_case"] = str(out)
                st.session_state["judge_result"] = {"path":str(out), **result}
                st.cache_data.clear()
                st.rerun()
            except (ValueError, RuntimeError, OSError) as e:
                st.error(str(e))
        if st.session_state.get("judge_result", {}).get("path") == str(case_path):
            r = st.session_state["judge_result"]
            st.success(f"Fresh case built: {r['documents']} documents, {r['events']} events, {r['findings']} finding{'' if r['findings'] == 1 else 's'}; integrity passed at build.")
            st.caption("Evidence comes from the uploaded documents. A finding is not a verdict or an estimate of undetected events.")
        if st.button("Return to bundled case", key="judge_return"):
            st.session_state["judge_next_case"] = str(ROOT / "case.rl")
            st.rerun()
    if guided:
        st.caption("For importing general documents, editing a case or exploring the full graph, switch to Professional. Guided mode never calls an AI endpoint.")
    else:
        llm = LLM()
        llm_up = local_model_running(llm.cfg.base_url, llm.cfg.model)
        st.markdown(f"**Local AI model**  \n`{llm.cfg.model}`  \n`{llm.cfg.base_url}`")
        if llm_up and llm.is_local():
            st.markdown("<span class='local'>● local AI model is running - data stays on this machine</span>", unsafe_allow_html=True)
        elif llm_up:
            st.warning("This AI endpoint is NOT on this machine. Case data would leave it.")
        else:
            st.caption(f"○ No local AI model running (checked again every {MODEL_CHECK_SECONDS // 60} min). Findings "
                       "still work: they come from fixed rules, and explanations are filled in from templates.")
            st.button("Check for the AI model now", key="model_recheck", on_click=local_model_running.clear)
        st.divider()
        sev_filter = st.multiselect("Severity", list(SEV), default=list(SEV))
        st.divider()
        st.markdown("### Add evidence")
        uploads = st.file_uploader(f"New documents ({', '.join(SUFFIXES)})", type=[s[1:] for s in SUFFIXES],
                                   accept_multiple_files=True, key="uploader")
        if st.button("Add to case → re-check", type="primary", use_container_width=True, disabled=not uploads):
            UPLOAD_DIR.mkdir(exist_ok=True)
            paths = []
            for up in uploads:
                dest = UPLOAD_DIR / Path(up.name).name
                write_private(dest, up.getvalue())
                paths.append(dest)
            try:
                with st.status(f"Ingesting {len(paths)} document(s)...", expanded=True) as status:
                    rep = ingest_new(case_path, paths, log=st.write, source="code")
                    status.update(label=f"{len(rep['new_findings'])} new finding(s)", state="complete")
                    st.cache_data.clear()
                st.rerun()
            except RuntimeError as e:
                st.error(str(e))
        st.caption("New documents are read by code, with no AI model: bank formats, records, interviews and statements. To try it: "
                   "demo_upload/31_bank_statement_rustam_aliev_personal_2026-04.txt. Lines that were not understood are "
                   "listed for a person to read.")
        st.divider()
        if st.button("Re-check with all rules", use_container_width=True):
            db = graph.connect(case_path)
            try:
                with graph.transaction(db):     # old findings are replaced only if the whole run succeeds
                    new_ids = write_findings(db, run_rules(db))
            finally:
                db.close()
            st.cache_data.clear()
            st.rerun()
        if st.button("Explain findings with local AI", use_container_width=True, disabled=not llm_up):
            with st.spinner("Explaining each finding from its evidence..."):
                db = graph.connect(case_path)
                try:
                    explain_all(db, llm, log=lambda *a: None)
                finally:
                    db.close()
            st.cache_data.clear()
            st.rerun()
        if st.button("Clear NEW labels", use_container_width=True):
            db = graph.connect(case_path)
            try:
                db.execute("MATCH (m:CaseMeta) REMOVE m.last_ingest_at, m.last_ingest_docs, m.last_new_findings, m.last_ingest_by")
            finally:
                db.close()
            st.cache_data.clear()
            st.rerun()
        rule_names = {r.id: r.name for r in RULES} | {m[0]: m[1] for m in META_RULES}  # R2, R4 have two checks each
        st.caption("Rules used: " + ", ".join(f"{rid} {name}" for rid, name in sorted(rule_names.items(), key=lambda x: int(x[0][1:]))))

if is_locked(case_path):
    st.title("This case is locked")
    st.caption(f"{case_path.name}{LOCKED} can be opened with its password only.")
    with st.form("unlock"):
        password = st.text_input("Password", type="password", key="unlock_password")
        if st.form_submit_button("Open the case", type="primary"):
            try:
                with st.spinner("Opening..."):
                    unlock(with_copy(case_path), password)
                st.cache_data.clear()
                st.rerun()
            except Locked as e:
                st.error(str(e))
    st.stop()
if not case_path.exists():
    st.error(f"{case_path} not found. Build it first:  `python -m alibi build --source ground_truth && python -m alibi detect`")
    st.stop()


def render_report(case_path):
    with st.expander("Export evidence report"):
        st.caption("Local JSON export includes source hashes, stored rule findings, quotes, audit head and integrity checks. It may contain confidential evidence. It is not a legal attestation.")
        report_key = (str(case_path.resolve()), case_path.stat().st_mtime_ns, case_path.stat().st_size)
        if st.button("Prepare evidence report", key="prepare_report"):
            from alibi.report import report_json
            try:
                st.session_state["prepared_report"] = (report_key, report_json(case_path))
            except Exception as e:
                st.session_state.pop("prepared_report", None)
                st.error(str(e))
        prepared = st.session_state.get("prepared_report")
        if prepared and prepared[0] == report_key:
            st.download_button("Download JSON evidence report", data=prepared[1], file_name="alibi-evidence-report.json",
                               mime="application/json", key="download_report")


@st.cache_data(show_spinner=False, max_entries=64)
def tree_picture(result_json: str, height: int = 360) -> str:
    """Draw a minimal evidence tree: chosen entities ringed in yellow, connecting entities plain."""
    result = json.loads(result_json)
    net = Network(height=f"{height}px", width="100%", bgcolor="rgba(0,0,0,0)", font_color="#efefef",
                  directed=True, cdn_resources="in_line")
    net.set_options('{"physics":{"barnesHut":{"springLength":140}},"interaction":{"hover":true},'
                    '"edges":{"font":{"size":11,"color":"#e8dcff","strokeWidth":0},"width":2}}')
    chosen = set(result["terminals"])
    for nid, info in result["nodes"].items():
        color, shape = LABEL_STYLE.get(info["label"], ("#9c9c9c", "dot"))
        net.add_node(nid, label=info["name"][:30], shape=shape, size=18 if nid in chosen else 13,
                     title=f"{info['label']} · {info['name']}" + (" (selected)" if nid in chosen else " (connects)"),
                     color={"background": color, "border": NEW_COLOR if nid in chosen else color},
                     borderWidth=4 if nid in chosen else 1)
    for e in result["edges"]:
        net.add_edge(e["source"], e["target"], label=e["relation"], color="#b89cff",
                     title=f"{e['document']} · line {e['line']}: {e['quote']}")
    return fitted(net)


def render_evidence_tree(case_path, key: str, defaults=None, intro: str = "") -> None:
    """Pick entities; show the smallest set of source-cited relationships that connects them."""
    from alibi.evidence_tree import MAX_TERMINALS, evidence_tree, tree_entities
    try:
        options = tree_entities(case_path)
    except Exception as exc:
        st.info(f"Evidence tree unavailable for this case: {exc}")
        return
    if len(options) < 2:
        st.info("This case has too few source-cited relationships between people, companies or accounts to connect.")
        return
    by_id = {o["id"]: o for o in options}
    if intro:
        st.caption(intro)
    picked = st.multiselect("Entities to connect", list(by_id), default=[d for d in (defaults or []) if d in by_id],
                            max_selections=MAX_TERMINALS, key=key,
                            format_func=lambda i: f"{by_id[i]['name']} · {by_id[i]['label']}")
    if len(picked) < 2:
        st.caption("Choose at least two entities.")
        return
    try:
        result = evidence_tree(case_path, picked)
    except ValueError as exc:
        st.info(f"{exc}. A missing connection is not proof that none exists; the documents may not record it.")
        return
    extra = len(result["nodes"]) - len(result["terminals"])
    st.success(f"{len(result['edges'])} source-cited relationship(s) connect the {len(picked)} selected entities"
               + (f" through {extra} other entit{'y' if extra == 1 else 'ies'}" if extra else "")
               + f" · {result['method']}.")
    components.html(tree_picture(json.dumps(result, sort_keys=True)), height=380)
    names = {nid: info["name"] for nid, info in result["nodes"].items()}
    for e in result["edges"]:
        st.markdown(f"**{html.escape(names.get(e['source'], e['source']))}** —{e['relation']}→ "
                    f"**{html.escape(names.get(e['target'], e['target']))}**")
        st.caption(f"Source: {e['document']} · line {e['line']} · quote checked against the stored document")
        st.text(e["quote"])
    st.caption("Fewest relationships that link the selection (exact for two or three entities). "
               "Payments and events are not used. A connection is an investigative lead, not proof of wrongdoing.")


render_academy(st)

from alibi.review_ui import render as render_forensic_review
render_forensic_review(st, case_path)

if guided:
    # A focused, read-only view. Do not load the global graph, initialize an LLM,
    # generate hidden visualizations or run the rule engine on mode switches.
    st.markdown("""
    <style>
      .stApp {background: #10151f;}
      [data-testid="stSidebar"] {background: #171f2d; border-right: 1px solid #354155;}
      [data-testid="stExpander"] details {background: #192231; border: 1px solid #354155; backdrop-filter:none;}
      [data-testid="stMetricValue"] {text-shadow:none;}
      .block-container {max-width: 980px; padding-top: 2.5rem;}
    </style>
    """, unsafe_allow_html=True)
    from alibi.guided import overview, finding_evidence
    st.title("CONTRANEXIS | Guided investigation")
    st.caption("1. Choose a case · 2. Review a finding · 3. Check the source")
    st.caption("A finding is a reason to investigate, not proof of wrongdoing.")
    try:
        data = overview(case_path)
    except Exception as exc:
        st.error(f"Could not read the selected case: {exc}")
        st.stop()
    if case_path.resolve() == (ROOT / "case.rl").resolve():
        st.info("You are viewing the included synthetic demonstration. Its findings use stored reference extraction, not a live AI run.")
    else:
        st.caption("Current case: " + case_path.name)
    c1, c2, c3 = st.columns(3)
    c1.metric("Documents", data["documents"])
    c2.metric("Findings", len(data["findings"]))
    c3.metric("Needs review", data["held"], help="Facts held back from the rules.")
    if data["held"]:
        st.warning("Some proposed facts were held back. Review them in Professional → Source documents.")
    st.caption("These are stored analysis results. Guided mode does not rerun the rules or verify source authenticity.")
    st.subheader("Review a finding")
    findings = data["findings"]
    if not findings:
        st.info("No stored findings in this case. This does not prove that the records are correct.")
    else:
        by_id = {f["id"]: f for f in findings}
        chosen = st.selectbox("Choose a finding", list(by_id), key="guided_finding",
                              format_func=lambda k: f"{by_id[k]['severity'].title()} · {by_id[k]['title']}")
        f = by_id[chosen]
        st.subheader(f["title"])
        st.caption(f"{f['severity'].title()} priority · {f['rule_name']} · {f['rule']}")
        st.markdown("**Why it matters**")
        pack = finding_evidence(case_path, chosen)
        render_explanation(st, f, pack, explanation_level)
        with st.expander("See original evidence", expanded=True):
            for event in pack:
                st.markdown(f"**{event['kind'].replace('_', ' ').title()}** · {event['at']}")
                st.caption("Recorded event" if event["basis"] == "record" else "Statement — not established fact")
                for source in event["sources"]:
                    st.caption(f"Source: {source['doc']} · line {source['line']}")
                    st.text(source["quote"] or "")
        st.caption("Compare the cited source lines with the original records before drawing a conclusion.")
        from alibi.evidence_tree import finding_parties
        try:
            parties = finding_parties(case_path, chosen)
        except Exception:
            parties = []
        if len(parties) >= 2:
            st.markdown("**How the parties of this finding are connected**")
            render_evidence_tree(case_path, key=f"guided_tree_{chosen}", defaults=parties,
                                 intro="The smallest set of source-cited relationships (Steiner tree) that links "
                                       "the people, companies and accounts this finding names.")
    with st.expander("Connect any people, companies or accounts (evidence tree)"):
        render_evidence_tree(case_path, key="guided_tree_any",
                             defaults=["person:rustam_aliev", "org:kestrel_supply", "org:ostrava_trading_fze"],
                             intro="Pick two or more entities. CONTRANEXIS finds the fewest source-cited relationships "
                                   "in the Relate graph that link them, and quotes the line behind each one.")
    render_report(case_path)
    render_verification(st, case_path)
    render_lab(st)
    render_hybrid(st, case_path)
    render_centrality(st, case_path)
    st.button("Open professional workspace", key="open_professional",
              on_click=lambda: st.session_state.update(workspace_mode="Professional"))
    st.stop()


# --- data loading (read-only, cached on file mtime) ---
@st.cache_data(show_spinner=False)
def load(path: str, mtime: float, _llm_up: bool = False) -> dict:
    # _llm_up is the sidebar's model check, passed in so the case summary does not check a second time
    # (about 4 s on Windows when no model runs). The leading underscore keeps it out of the cache key:
    # as before, the summary is computed once per case file version.
    db = graph.connect(path, read_only=True)
    try:
        findings = load_findings(db)
        packs = {f["id"]: evidence_pack(db, f) for f in findings}
        events = graph.q(db, """
            MATCH (e:Event)
            OPTIONAL MATCH (e)-[r:INVOLVES]->(p:Person)
            OPTIONAL MATCH (e)-[:AT]->(l:Location)
            OPTIONAL MATCH (e)-[:CLAIMED_BY]->(c:Person)
            OPTIONAL MATCH (e)-[s:SOURCED_FROM]->(d:Document)
            RETURN e.id AS id, e.kind AS kind, e.at AS at, e.end_at AS end_at, e.basis AS basis,
                   e.summary AS summary, e.interval_scope AS scope, p.name AS person, p.id AS person_id, r.role AS role,
                   l.name AS loc, c.name AS claimant, collect(DISTINCT d.id)[0] AS doc
        """)
        nodes = graph.q(db, """
            MATCH (n) WHERE NOT n:Event AND NOT n:Document AND NOT n:Finding AND NOT n:CaseMeta AND NOT n:Quarantine
                  AND NOT n:RuleRun AND NOT n:AuditEntry
            RETURN n.id AS id, labels(n)[0] AS label, coalesce(n.name, n.id) AS name, n.title AS title
        """)
        edges = graph.q(db, """
            MATCH (a)-[r]->(b)
            WHERE type(r) IN ['HOLDS','PAID','OWNS','DIRECTOR_OF','RELATED_TO','ISSUED_TO','EMPLOYED_BY','PARTY_TO','LOCATED_IN']
            RETURN DISTINCT a.id AS a, b.id AS b, type(r) AS type, r.amount AS amount, r.currency AS currency, r.kind AS kind
        """)
        implicated = graph.q(db, "MATCH (f:Finding)-[:IMPLICATES]->(n) RETURN n.id AS id, collect(f.rule) AS rules")
        corro = graph.q(db, "MATCH (a:Finding)-[c:CORROBORATES]->(b:Finding) RETURN a.id AS a, b.id AS b, "
                            "c.score AS score, c.shared_events AS ev, c.entities AS ents, c.independent AS independent")
        docs = graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.title AS title, d.doc_type AS type, d.text AS text, "
                           "d.extraction AS extraction, d.sha256 AS sha, d.file_sha256 AS file_sha, d.parser AS parser, "
                           "d.model AS model, d.prompt_sha256 AS prompt, d.unread_lines AS unread, d.read_as AS read_as, "
                           "d.scan_doubts AS doubts ORDER BY d.id")
        held = graph.q(db, "MATCH (x:Quarantine) RETURN x.doc AS doc, x.item AS item, x.kind AS kind, x.detail AS detail, "
                           "x.quote AS quote, x.line AS line, x.reasons AS reasons, x.settled_by AS settled_by ORDER BY x.doc, x.line")
        stats = graph.stats(db)
        same = possible_same_entities(db)
        board = suspect_board(db)
        structured_only = bool(docs) and all((d["extraction"] or "").startswith("structured:") for d in docs)
        own = case_settings(db)
        settings = {"name": own.name, "zone": own.timezone, "source": own.source, "places": len(own.locations),
                    "changed": [f"{r} {k} {v}" for r, values in sorted(own.rules.items()) for k, v in sorted(values.items())]}
        brief, brief_src = (case_brief(db, allow_llm=_llm_up and not structured_only) if findings
                            else ("No stored findings. This is not proof that every record is correct.", "deterministic"))
        payments = graph.q(db, "MATCH (a:Account)-[p:PAID]->(b:Account) RETURN "
                           "[(o)-[:HOLDS]->(a) | o.name][0] AS sender_holder, a.id AS sender, "
                           "[(o)-[:HOLDS]->(b) | o.name][0] AS recipient_holder, b.id AS recipient, "
                           "p.amount AS amount, p.currency AS currency, toString(p.at) AS time, p.event_id AS event ORDER BY p.at")
        meta = (graph.q(db, "MATCH (m:CaseMeta {id: 'meta'}) RETURN m.last_new_findings AS ids, "
                            "m.last_ingest_docs AS docs, toString(m.last_ingest_at) AS at, m.last_ingest_by AS by") or [{"ids": [], "docs": [], "at": None, "by": None}])[0]
        explained = graph.q(db, "MATCH (f:Finding) RETURN count(f) AS n, "
                                "sum(CASE WHEN f.explanation_source STARTS WITH 'llm' THEN 1 ELSE 0 END) AS llm")[0]
    finally:
        db.close()
    return dict(findings=findings, packs=packs, events=events, nodes=nodes, edges=edges,
                implicated={r["id"]: r["rules"] for r in implicated}, docs=docs, stats=stats,
                board=board, held=held, same=same, brief=brief, brief_src=brief_src, explained=explained, corro=corro, meta=meta,
                payments=payments, structured_only=structured_only, settings=settings)


try:
    D = load(str(case_path), case_path.stat().st_mtime, _llm_up=llm_up)
except SettingsError as e:
    st.error(f"This case cannot be shown: {e}")
    st.stop()
NEW = set(D["meta"]["ids"] or []) & {f["id"] for f in D["findings"]}
findings = sorted((f for f in D["findings"] if f["severity"] in sev_filter), key=lambda f: f["id"] not in NEW)

# --- header ---
st.markdown("<p class='alibi-title'>CONTRANEXIS</p><p class='alibi-sub'>Local forensic & audit graph agent · "
            "one Relate file · no cloud</p>", unsafe_allow_html=True)
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Documents", D["stats"]["nodes"].get("Document", 0))
c2.metric("Events on the timeline", D["stats"]["nodes"].get("Event", 0))
if D["structured_only"]:
    # a ledger names accounts only; the graph's other nodes are the built-in list of places
    c3.metric("Accounts", D["stats"]["nodes"].get("Account", 0))
else:
    c3.metric("People & firms", sum(v for k, v in D["stats"]["nodes"].items() if k not in ("Event", "Document", "Finding", "CaseMeta", "Quarantine", "RuleRun", "AuditEntry")))
c4.metric("Findings", len(D["findings"]), help="Found by fixed Cypher rules, not by the AI")
c5.metric("Case file size", f"{case_path.stat().st_size / 1024:.0f} KB")
if D["structured_only"]:
    st.caption("Fresh structured records · deterministic parsing · no cached extraction or AI needed.")
if D["settings"]["source"] != "default":
    own = D["settings"]
    st.caption(f"Settings of this case ({own['source']}): time zone {own['zone']}, {own['places']} places"
               + (f", rule thresholds set for it: {'; '.join(own['changed'])}" if own["changed"] else "") + ".")
render_report(case_path)
render_verification(st, case_path)
render_lab(st)
render_hybrid(st, case_path)
render_centrality(st, case_path)

if NEW:
    src = {d["id"]: d["extraction"] for d in D["docs"]}
    hand = f"entered by hand, {D['meta']['by']}" if D["meta"]["by"] else None
    added = ", ".join(f"{d} ({hand or EXTRACTION_LABEL.get(src.get(d) or '', 'read by the local AI')})"
                      for d in D["meta"]["docs"] or []) or "re-run"
    st.markdown(f"<div style='border:1px solid {NEW_COLOR};border-radius:6px;padding:8px 12px;margin-bottom:8px'>"
                f"<b style='color:{NEW_COLOR}'>NEW</b> · {len(NEW)} new finding(s) after {html.escape(added)}: "
                + "; ".join(html.escape(f"[{f['rule']}] {f['title']}") for f in D["findings"] if f["id"] in NEW)
                + "<br><span class='src'>marked NEW in the list below and outlined in yellow on the graph and timeline</span></div>",
                unsafe_allow_html=True)

tab_f, tab_g, tab_t, tab_s, tab_d, tab_q = st.tabs(
    ["Findings", "Graph", "Timeline", "People & links", "Source documents", "Ask the case"])


def chip(sev):
    color, label = SEV[sev]
    return f"<span class='chip' style='background:{color}'>{label}</span>"


def show_answer(res: dict) -> None:
    """Rows of a read-only question, with what the reader must know about them."""
    if res["reads_held_back"]:
        st.warning(graph.HELD_BACK_NOTE)
    st.dataframe(pd.DataFrame(res["rows"]), use_container_width=True)
    if res["truncated"]:
        st.caption(f"First {graph.QUERY_MAX_ROWS} rows shown.")


@st.cache_data(show_spinner=False, max_entries=64)
def mini_graph(pack: list[dict], height=330) -> str:
    # Cached: Streamlit reruns the whole script on every click, and drawing the 16 finding graphs again
    # took about 2 s per click. The same evidence always gives the same picture.
    net = Network(height=f"{height}px", width="100%", bgcolor="rgba(0,0,0,0)", font_color="#efefef",
                  directed=True, cdn_resources="in_line")
    net.set_options('{"physics":{"barnesHut":{"springLength":110}},"interaction":{"hover":true},'
                    '"edges":{"font":{"size":10,"color":"#c9b8f5","strokeWidth":0}}}')
    added = set()

    def add(nid, label, group, title="", color=None):
        if nid in added:
            return
        base, shape = LABEL_STYLE[group]
        color = color or base
        net.add_node(nid, label=label[:28], color=color, shape=shape, title=title or label, size=14)
        added.add(nid)
    for e in pack:
        eid = e["id"]
        add(eid, f"{e['kind']}\n{e['at'][:16]}", "Event", e["summary"] or e["kind"], BASIS_COLOR.get(e["basis"]))
        if e["location"]:
            add("L:" + e["location"], e["location"].split(",")[0], "Location")
            net.add_edge(eid, "L:" + e["location"], label="AT", color="#7c5cc4")
        for w in e["who"]:
            name = w.rsplit(" (", 1)[0]
            add("P:" + name, name, "Person")
            net.add_edge(eid, "P:" + name, label=w.rsplit("(", 1)[-1].rstrip(")"), color="#7c5cc4")
        for s in e["sources"]:
            add("D:" + s["doc"], s["doc"][:2] + " " + s["doc"][3:22], "Document", s["quote"])
            net.add_edge(eid, "D:" + s["doc"], label=f"line {s['line']}", color="#5b4691", dashes=True)
    return fitted(net)


with tab_f:
    left, right = st.columns([3, 2])
    with left:
        n_ai = D["explained"]["llm"]
        how = f"by the local AI: {n_ai}, from templates: {D['explained']['n'] - n_ai}" if n_ai else "from templates (no AI)"
        st.markdown(f"**{len(findings)} finding{'' if len(findings) == 1 else 's'}**"
                    + (f" · explained {how}" if findings else ""))
    with right:
        st.caption("Fixed rules decide *what* looks wrong. The AI only explains *why*, quoting the source lines. "
                   "Each finding is a lead to check, not a verdict.")
    with st.container(border=True):
        by = "built from the rules, no AI" if D["brief_src"] == "deterministic" else "written by the local AI"
        st.markdown(f"**Case summary** <span class='src'>({by})</span>", unsafe_allow_html=True)
        if D["brief_src"] == "deterministic":
            st.markdown("\n".join(f"- {line}" for line in D["brief"].splitlines()))
        else:
            st.write(D["brief"])
    for f in findings:
        # R10: only a finding read from other documents is independent support; one from the same documents is related
        n_back = sum(1 for c in f.get("corroborated_by") or [] if c.get("independent"))
        header = ("NEW  ·  " if f["id"] in NEW else "") + f"{SEV[f['severity']][1]}  ·  {f['title']}" \
                 + (f"   ·  backed by {n_back} finding" + ("s" if n_back > 1 else "") + " from other documents"
                    if n_back else "")
        with st.expander(header, expanded=False):
            st.markdown(chip(f["severity"]) + f"<span class='rulechip'>{f['rule']} · {f['rule_name']}</span>"
                        f"<br><span class='hint'>What this rule checks: {html.escape(f['question'])}</span>", unsafe_allow_html=True)
            src = f.get("explanation_source", "template")
            render_explanation(st, f, D["packs"][f["id"]], explanation_level)
            if src.startswith("llm") and st.checkbox("Show optional stored AI explanation", key=f"stored_ai_{f['id']}"):
                st.text(f["explanation"])
            if f.get("corroborated_by"):
                lines = []
                for c in f["corroborated_by"]:
                    why = []
                    if c["shared_events"]:
                        why.append(f"{c['shared_events']} fact(s) in common")
                    if c["entities"]:
                        why.append("both involve " + ", ".join(c["entities"][:3]))
                    if c["documents"]:
                        why.append(f"{len(c['documents'])} document(s) in common")
                    if c["near"]:
                        why.append("same day")
                    why.append("independent: rests on other documents" if c.get("independent") else
                               "not independent: same documents or facts")
                    lines.append(f"<span class='rulechip'>{c['rule']}</span>{html.escape(c['title'])} "
                                 f"<span class='why'> - {html.escape(', '.join(why))}</span>")
                st.markdown("<b>Related findings (R10)</b><br>" + "<br>".join(lines), unsafe_allow_html=True)
            st.caption("Deterministic explanation above. Stored AI commentary, if available, is optional.")
            pack = D["packs"][f["id"]]
            g, ev = st.columns([2, 3])
            with g:
                components.html(mini_graph(pack), height=345)
                st.caption("Blue = record (log, bank statement) · orange = statement (what someone said) · dashed line = source document")
            with ev:
                for e in pack:
                    span = e["at"] + (f"  →  {e['end_at']}" if e["end_at"] else "")
                    who = f" · claimed by **{e['claimant']}**" if e["claimant"] else ""
                    basis = "record" if e["basis"] == "record" else "statement"
                    st.markdown(f"**{e['kind'].replace('_', ' ').capitalize()}** · {span}{' · ' + e['location'] if e['location'] else ''} · *{basis}*{who}")
                    if e.get("review"):
                        st.caption("Check: " + e["review"])
                    for s in e["sources"]:
                        st.markdown(f"<div class='quote'>{html.escape(s['quote'] or '')}</div>"
                                    f"<div class='src'>↳ source: {s['doc']}, {'page %s, ' % s['page'] if s.get('page') else ''}line {s['line']}</div>", unsafe_allow_html=True)

with tab_g:
    g1, g2 = st.columns(2)
    show_findings = g1.toggle("Show findings and how they back each other", value=True)
    show_events = g2.toggle("Show events (dense)", value=False)
    labels_on = st.multiselect("Entity types", [k for k in LABEL_STYLE if k not in ("Event", "Document")],
                               default=["Person", "Organization", "Account", "Device", "File", "Contract"])
    net = Network(height="680px", width="100%", bgcolor="rgba(0,0,0,0)", font_color="#efefef", directed=True,
                  cdn_resources="in_line")
    net.set_options('{"physics":{"forceAtlas2Based":{"gravitationalConstant":-60,"springLength":120},'
                    '"solver":"forceAtlas2Based","stabilization":{"iterations":400}},"interaction":{"hover":true},'
                    '"edges":{"font":{"size":11,"color":"#9c9c9c","strokeWidth":0}},"nodes":{"font":{"size":15}}}')
    shown = set()
    for n in D["nodes"]:
        if n["label"] not in labels_on or n["id"].startswith("device:any_"):
            continue
        color, shape = LABEL_STYLE[n["label"]]
        rules = D["implicated"].get(n["id"], [])
        is_new = any(n["id"] in f["subjects"] for f in D["findings"] if f["id"] in NEW)
        ring = NEW_COLOR if is_new else "#dc3c3d"
        border = {"borderWidth": 6 if is_new else 4, "color": {"background": color, "border": ring}} if rules else {"color": color}
        title = f"{n['label']}: {n['name']}" + (f"\n{n['title']}" if n.get("title") else "") + \
                (f"\nimplicated in: {', '.join(sorted(set(rules)))}" if rules else "")
        label = ("acct …" + n["name"].replace(" ", "")[-4:]) if n["label"] == "Account" else n["name"][:26]
        net.add_node(n["id"], label=label, shape=shape, title=title, size=18 if rules else 12, **border)
        shown.add(n["id"])
    for e in D["edges"]:
        if e["a"] in shown and e["b"] in shown:
            lab = e["type"] + (f" {e['amount']:,.2f} {e.get('currency') or 'currency unknown'}" if e.get("amount") is not None else "")
            net.add_edge(e["a"], e["b"], label=lab, color="#e76624" if e["type"] == "PAID" else "#666",
                         width=2 if e["type"] == "PAID" else 1)
    if show_events:
        for ev in D["events"]:
            if ev["person"] and "Person" in labels_on:
                pid = ev["person_id"]
                if pid in shown:
                    if ev["id"] not in shown:
                        net.add_node(ev["id"], label=ev["kind"], shape="dot", size=5,
                                     color=BASIS_COLOR.get(ev["basis"], "#6b6b6b"), title=ev["summary"] or ev["kind"])
                        shown.add(ev["id"])
                    net.add_edge(ev["id"], pid, color="#333")
    if show_findings:
        for f in D["findings"]:
            if f["severity"] not in sev_filter:
                continue
            new = f["id"] in NEW
            net.add_node(f["id"], label=("NEW " if new else "") + f["rule"], shape="star", size=26 if new else 16,
                         color={"background": SEV[f["severity"]][0], "border": NEW_COLOR if new else "#191919"},
                         borderWidth=5 if new else 1, title=f"{SEV[f['severity']][1]} {f['rule']}: {f['title']}")
            shown.add(f["id"])
            for sid in f["subjects"]:
                if sid in shown:
                    net.add_edge(f["id"], sid, color=NEW_COLOR if new else "#7a3a3a", dashes=True, width=2 if new else 1)
        for c in D["corro"]:
            if c["a"] in shown and c["b"] in shown:
                net.add_edge(c["a"], c["b"], color="#9887ef", width=1 + min(c["score"], 12) / 3, arrows="",
                             dashes=not c["independent"],
                             title=f"R10 · {'independent sources' if c['independent'] else 'same documents or facts'}"
                                   f" · score {c['score']}")
    components.html(fitted(net), height=700)
    st.caption("★ = finding (colour = severity) · violet = R10 link (solid: independent sources, dashed: same "
               "documents or facts; thicker = more in common) · red ring = implicated · "
               "yellow ring / label NEW = from the last ingest · orange edges = money (PAID)")


def show_payments() -> None:
    if not D["payments"]:
        return
    st.markdown("#### Financial chronology")
    # a holder is shown only where a document states who holds the account
    st.dataframe(pd.DataFrame(D["payments"]).dropna(axis=1, how="all"), use_container_width=True, hide_index=True)
    st.caption("Amounts and currencies from the PAID projection; account identifiers do not establish ownership.")


with tab_t:
    if D["structured_only"]:
        show_payments()
    ev = pd.DataFrame(D["events"])
    if not ev.empty:
        ev = ev[ev["person"].notna()].copy()
    if ev.empty:
        st.info("No person-linked events in this case."
                + (" The transfers are in the financial chronology." if D["payments"] else ""))
    else:
        case_tz = zone_info(D["settings"]["zone"])          # times are shown in the time zone of the case
        ev["at_l"] = ev["at"].apply(lambda t: t.astimezone(case_tz))
        ev["end_l"] = ev["end_at"].apply(lambda t: t.astimezone(case_tz) if t is not None and not pd.isna(t) else None)
        ev["day"] = ev["at_l"].apply(lambda t: t.date())
        evidence_ids = {i for f in D["findings"] for i in f["evidence"]}
        new_evidence = {i for f in D["findings"] if f["id"] in NEW for i in f["evidence"]}
        days = sorted(ev["day"].unique())
        default = days.index(pd.Timestamp("2026-04-02").date()) if pd.Timestamp("2026-04-02").date() in days else 0
        day = st.select_slider(f"Day (times shown in the time zone of the case, {D['settings']['zone']})", options=days, value=days[default],
                               format_func=lambda d: d.strftime("%a %d.%m.%Y"))
        lo = pd.Timestamp(day).tz_localize(case_tz)
        hi = lo + pd.Timedelta(days=1)
        in_day = ev[(ev["at_l"] < hi) & (ev["end_l"].fillna(ev["at_l"]) >= lo)]
        people = sorted(in_day["person"].unique())
        fig = go.Figure()
        iv = in_day[in_day["scope"].notna() & in_day["end_l"].notna()]
        for _, r in iv.iterrows():
            x0, x1 = max(r["at_l"], lo), min(r["end_l"], hi)
            hot = r["id"] in evidence_ids
            fig.add_trace(go.Scatter(
                x=[x0, x1], y=[r["person"]] * 2, mode="lines", line=dict(width=12, color="#3d5f8a" if not hot else "#1b64be"),
                hovertemplate=f"<b>{r['kind']}</b> {html.escape(str(r['loc']))}<br>{r['at_l']:%H:%M} → {r['end_l']:%d.%m %H:%M}<extra></extra>",
                showlegend=False, opacity=0.55))
            fig.add_annotation(x=x0 + (x1 - x0) / 2, y=r["person"], text=r["kind"].replace("_", "-").lower(),
                               showarrow=False, font=dict(size=9, color="#cfcfcf"), yshift=11)
        pts = in_day[in_day["scope"].isna()]
        for basis, sym in (("record", "circle"), ("testimony", "diamond")):
            sub = pts[pts["basis"] == basis]
            if sub.empty:
                continue
            hot = sub["id"].isin(evidence_ids)
            fig.add_trace(go.Scatter(
                x=sub["at_l"], y=sub["person"], mode="markers", name=f"{basis}" + (" (statement)" if basis == "testimony" else ""),
                marker=dict(symbol=sym, size=[13 if h else 9 for h in hot], color=BASIS_COLOR[basis],
                            line=dict(width=[3 if h else 1 for h in hot],
                                      color=[(NEW_COLOR if i in new_evidence else "#dc3c3d") if h else "#191919"
                                             for h, i in zip(hot, sub["id"])])),
                customdata=sub[["kind", "loc", "claimant", "summary", "doc"]].fillna("-").values,
                hovertemplate="<b>%{customdata[0]}</b> %{x|%H:%M:%S}<br>%{customdata[1]}<br>claimed by: %{customdata[2]}"
                              "<br>%{customdata[3]}<br><i>%{customdata[4]}</i><extra></extra>"))
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name="evidence of a finding",
                                 marker=dict(size=12, color="rgba(0,0,0,0)", line=dict(width=3, color="#dc3c3d"))))
        fig.update_layout(height=140 + 60 * max(1, len(people)), template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)",
                          plot_bgcolor="rgba(0,0,0,0)", margin=dict(l=10, r=10, t=30, b=10),
                          xaxis=dict(range=[lo, hi], gridcolor="#2f2152", tickformat="%H:%M"),
                          yaxis=dict(categoryorder="array", categoryarray=people[::-1], gridcolor="#2f2152"),
                          legend=dict(orientation="h", y=1.08, x=0), hoverlabel=dict(font_family="monospace"))
        st.plotly_chart(fig, use_container_width=True)
        st.caption("Bars = time spans (in the building per the turnstiles, flights, hotel stays). ● record · ◆ what someone said. "
                   "Red ring = used as evidence by a finding.")
        with st.expander("Table view"):
            st.dataframe(in_day[["at_l", "person", "role", "kind", "loc", "basis", "claimant", "doc"]]
                         .sort_values("at_l").rename(columns={"at_l": "time (UTC+05)"}), use_container_width=True, hide_index=True)
    if not D["structured_only"]:
        show_payments()

with tab_s:
    st.markdown("#### Who do the findings point to?")
    st.caption("Risk score = findings that involve the person or contradict what they said, weighted by severity "
               "(critical 5 · high 3 · medium 2). A list of leads, not a verdict.")
    if not D["board"]:
        st.info("No finding in this case points to a person.")
    for p in D["board"]:
        with st.container(border=True):
            a, b = st.columns([1, 4])
            a.metric(p["name"], p["score"], help=p.get("title") or "")
            b.markdown(" ".join(chip(f["severity"]) + f"<span class='rulechip'>{f['rule']}</span>{html.escape(f['title'])}<br>"
                                for f in p["findings"]), unsafe_allow_html=True)
    if D["same"]:
        with st.expander(f"Possibly one and the same: {len(D['same'])} pair(s) with close names, kept separate"):
            st.caption("The spelling alone does not settle it, so nothing was merged and the findings treat them as two. Check the documents.")
            st.dataframe(pd.DataFrame([{"first": p["a_name"], "first id": p["a"], "second": p["b_name"], "second id": p["b"]}
                                       for p in D["same"]]), use_container_width=True, hide_index=True)
    st.markdown("#### Connect the dots")
    names = {n["name"]: n["id"] for n in D["nodes"] if n["label"] in ("Person", "Organization", "Account", "Device")}
    opts = sorted(names)
    x, y = st.columns(2)
    a_name = x.selectbox("From", opts, index=opts.index("Caspian Route Logistics LLC") if "Caspian Route Logistics LLC" in opts else 0)
    b_name = y.selectbox("To", opts, index=opts.index("Rustam Aliev") if "Rustam Aliev" in opts else int(len(opts) > 1))
    if a_name != b_name:
        db = graph.connect(case_path, read_only=True)
        try:
            steps = connect_dots(db, names[a_name], names[b_name])
        finally:
            db.close()
        if steps:
            st.success(describe_path(steps))
            for s in steps:
                if s.get("doc"):
                    st.markdown(f"<div class='quote'>{html.escape(s['quote'] or '')}</div><div class='src'>↳ {s['doc']}</div>",
                                unsafe_allow_html=True)
        else:
            st.info("No chain of facts links these two.")
    st.markdown("#### Minimal evidence tree (Steiner)")
    render_evidence_tree(case_path, key="pro_tree",
                         defaults=["person:rustam_aliev", "org:kestrel_supply", "org:ostrava_trading_fze"],
                         intro="Connect two to sixteen entities with the fewest source-cited relationships. "
                               "Each relationship is checked against its quoted document line.")

with tab_d:
    if render_by_hand(st, case_path):
        st.cache_data.clear()
        st.rerun()
    if D["held"]:
        seen = sum(1 for h in D["held"] if h["settled_by"])
        with st.expander(f"Held back for review: {len(D['held'])} fact(s) the documents do not support - no rule uses them"
                         + (f" ({seen} already dealt with by a person)" if seen else "")):
            st.caption("They were read from a document, but the quote is not in it, the time is not stated next to it, a person / "
                       "device / file it names does not appear, or the row lacks something. They are kept here so you can check them.")
            st.dataframe(pd.DataFrame([{"document": h["doc"], "line": h["line"], "what": f"{h['item']} {h['kind']}",
                                        "detail": h["detail"], "quote": h["quote"], "why held": "; ".join(h["reasons"] or []),
                                        **({"dealt with by": h["settled_by"]} if seen else {})}
                                       for h in D["held"]]), use_container_width=True, hide_index=True)
    unread = [(d["id"], n, (d["text"] or "").splitlines()[n - 1].strip()) for d in D["docs"] for n in d.get("unread") or []]
    if unread:
        with st.expander(f"For you to read: {len(unread)} line(s) code did not understand"):
            st.caption("These lines hold a day, a time, an amount or a denial that gave no fact: somebody else's words, a plan, "
                       "a time without a day, or a wording the reader does not know. No rule has seen them.")
            st.dataframe(pd.DataFrame([{"document": d, "line": n, "text": t} for d, n, t in unread]), use_container_width=True, hide_index=True)
    doc_ids = [d["id"] for d in D["docs"]]
    pick = st.selectbox("Document", doc_ids, index=doc_ids.index("16_access_control_log_HQ_2026-03-12")
                        if "16_access_control_log_HQ_2026-03-12" in doc_ids else 0)
    doc = next(d for d in D["docs"] if d["id"] == pick)
    used = {}
    for f in D["findings"]:
        for e in D["packs"][f["id"]]:
            for s in e["sources"]:
                if s["doc"] == pick and s["line"]:
                    used.setdefault(s["line"], set()).add(f["rule"])
    lines = (doc["text"] or "").splitlines()
    unsure = {int(n): words for n, _, words in (x.partition(": ") for x in doc.get("doubts") or [])}
    doubt = lambda i: f"   ← the scan is not clear: {html.escape(unsure[i])}" if i in unsure else ""  # noqa: E731
    body = "\n".join(
        (f"<mark style='background:rgba(242,166,0,.30);color:inherit'>{i:>3}  {html.escape(l)}   ← "
         f"{', '.join(sorted(used[i]))}{doubt(i)}</mark>" if i in used
         else f"<span style='color:#f2a600'>{i:>3}  {html.escape(l)}   ← not read by code{doubt(i)}</span>" if i in (doc.get("unread") or [])
         else f"<span style='color:#f2a600'>{i:>3}  {html.escape(l)}{doubt(i)}</span>" if i in unsure
         else f"{i:>3}  {html.escape(l)}") for i, l in enumerate(lines, 1))
    how = EXTRACTION_LABEL.get(doc.get("extraction") or "", f"read by the local AI ({(doc.get('extraction') or '')[4:]})"
                               if (doc.get("extraction") or "").startswith("llm:") else "source of facts not recorded")
    st.caption(f"{doc['type']} · facts: {how} · highlighted lines are quoted as evidence by findings (rule codes on the right)")
    if unsure:
        st.caption(f"Read from a scan. {len(unsure)} lines have words the recognition is not sure of; a fact that stands on one of them waits in the "
                   "review. `python -m alibi scan FILE --sheet` writes these lines out for a person to compare with the page.")
    if doc.get("read_as"):
        st.caption("Short names and words read as the only one of the case who fits: " + " · ".join(doc["read_as"]))
    prov = [f"file SHA-256 {doc['file_sha'][:16]}…" if doc.get("file_sha") else "",
            f"text SHA-256 {doc['sha'][:16]}…" if doc.get("sha") else "", f"read by {doc['parser']}" if doc.get("parser") else "",
            f"model {doc['model']}, prompt {doc['prompt'][:12]}…" if doc.get("model") and doc.get("prompt") else ""]
    if any(prov):
        st.caption("Provenance: " + " · ".join(x for x in prov if x))
    st.html(f"<pre style='font-family:ui-monospace,Menlo,monospace;font-size:12.5px;line-height:1.45;"
            f"color:#f1ecff;background:rgba(20,10,44,.85);padding:14px;border-radius:6px;overflow-x:auto'>{body}</pre>")

with tab_q:
    st.caption("Ask in plain English (the local AI turns it into a read-only Cypher query), or write Cypher yourself. "
               "Nothing here can change the case file.")
    question = st.text_input("Question", placeholder="Which payments went to companies registered after the payment date?")
    if question and llm_up:
        try:
            cypher, res = ask_full(llm, case_path, question)
            st.code(cypher, language="cypher")
            show_answer(res)
        except Exception as e:
            st.error(str(e))
    elif question:
        st.info("No local AI model running - try a ready-made question or the Cypher box below.")

    recorded = load_recorded()
    if recorded and not D["structured_only"]:
        with st.expander("Ready-made questions (work without AI)", expanded=not llm_up):
            labels = [p["question"] for p in recorded["presets"]]
            pick = st.radio("Preset", labels, label_visibility="collapsed")
            preset = recorded["presets"][labels.index(pick)]
            st.caption(f"Pre-recorded: the Cypher below was written by hand for this question (no model involved); "
                       f"the answer was computed from {recorded['case_file']} on {recorded['recorded']}.")
            st.code(preset["cypher"], language="cypher")
            if st.button("Re-run live on the open case file", key="preset_live"):
                db = graph.connect(case_path, read_only=True)
                try:
                    st.dataframe(pd.DataFrame(run_preset(db, preset)), use_container_width=True)
                except Exception as e:
                    st.error(str(e))
                finally:
                    db.close()
            else:
                st.dataframe(pd.DataFrame(preset["answer"]), use_container_width=True)

    examples = {
        "Money flow": "MATCH (a:Account)-[p:PAID]->(b:Account) RETURN "
                      "coalesce([(o)-[:HOLDS]->(a) | o.name][0], a.id) AS sender, "
                      "coalesce([(o)-[:HOLDS]->(b) | o.name][0], b.id) AS recipient, "
                      "p.amount AS amount, p.currency AS currency, p.at AS at ORDER BY at",
        "Who was in HQ on 12 March": "MATCH (s:Event {kind:'ON_SITE'})-[:INVOLVES]->(p:Person) WHERE date(s.at) = date('2026-03-12') "
                                     "RETURN p.name AS person, s.at AS in_at, s.end_at AS out_at ORDER BY in_at",
        "All statements by Rustam Aliev": "MATCH (e:Event)-[:CLAIMED_BY]->(:Person {id:'person:rustam_aliev'}) "
                                          "MATCH (e)-[s:SOURCED_FROM]->(d) RETURN e.kind AS kind, e.at AS at, s.quote AS quote, d.id AS doc ORDER BY at",
    }
    ex = st.selectbox("Example", list(examples))
    cy = st.text_area("Cypher (read-only)", value=examples[ex], height=110)
    if st.button("Run"):
        try:
            show_answer(graph.read_query(case_path, cy))
        except Exception as e:
            st.error(str(e))
