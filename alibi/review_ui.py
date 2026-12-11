"""Streamlit controls for local forensic review."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .case_diff import compare, exclude_sources, simulate
from .documents import read_document
from .judge import sample_documents
from .legal_review import FIELDS, review


def _show_diff(st, result):
    st.write(f"{len(result['nodes'])} changed nodes · {len(result['edges'])} distinct edge changes")
    edges = result["edges"]
    if edges:
        dot = ["digraph changes {"]
        for edge in edges[:100]:
            color = "firebrick" if edge["change"] == "removed" else "forestgreen"
            a, b = (json.dumps(edge[t+"_type"] + ": " + edge[t], ensure_ascii=False)
                    for t in ("source","target"))
            label = json.dumps(f"{edge['change']} {edge['relation']} ×{edge['count']}")
            dot.append(f"{a} -> {b} [label={label}, color={color}]")
        st.graphviz_chart("\n".join([*dot, "}"]))
        if len(edges) > 100:
            st.caption("Graph shows the first 100 edge changes. Full results follow.")
    st.json(json.loads(json.dumps(result, default=str)), expanded=False)


def _uploads(files):
    documents = {}
    for f in files:
        if f.name in documents:
            raise ValueError(f"Duplicate document name: {f.name}")
        documents[f.name] = f.getvalue()
    return documents


def render(st, case_path):
    if not st.toggle("Open forensic review tools", key="open_forensic_review"):
        return
    with st.expander("Compare saved case graphs"):
        baseline = st.text_input("Earlier local .rl case path")
        if st.button("Compare with current case", disabled=not baseline):
            try:
                _show_diff(st, compare(Path(baseline), case_path))
            except Exception as exc:
                st.error(str(exc))
    with st.expander("What-if transfer sandbox"):
        st.caption("Edit amounts, dates and accounts, add or remove transfer lines. Both graphs are rebuilt in temporary cases.")
        uploads = st.file_uploader("Baseline ledger documents (optional)", type=["txt"],
                                   accept_multiple_files=True, key="scenario_sources")
        try:
            sources = _uploads(uploads) if uploads else sample_documents(True, 1000)
            scenario = {}
            for name, raw in sources.items():
                key = "scenario-" + name + hashlib.sha256(raw).hexdigest()
                edited = st.text_area(name, raw.decode("utf-8"), key=key)
                if edited.strip():
                    scenario[name] = edited.encode()
            if st.button("Run hypothetical scenario"):
                with TemporaryDirectory() as tmp:
                    _show_diff(st, simulate(Path(tmp), sources, scenario))
        except Exception as exc:
            st.error(str(exc))
    with st.expander("What if a source is withdrawn?"):
        saved = st.file_uploader("Saved and closed case snapshot", type=["rl"])
        ids = st.text_area("Document IDs to withdraw (one per line)")
        if st.button("Recompute without these sources", disabled=not saved or not ids.strip()):
            try:
                _show_diff(st, exclude_sources(saved.getvalue(), ids.splitlines()))
            except Exception as exc:
                st.error(str(exc))
    with st.expander("Contract due diligence"):
        st.caption("Upload local sources. Supply analyst-reviewed facts with exact source line references, or embed LEGAL JSON lines. Results are leads for review.")
        uploads = st.file_uploader("Contracts, mandates, minutes and amendments", type=["txt","md","docx","pdf"],
                                   accept_multiple_files=True, key="legal_sources")
        st.json(FIELDS, expanded=False)
        st.caption('Annotation format: [{"document":"contract.txt","line":1,"fact":{"kind":"contract", ...}}]. Use identical scope IDs only for simultaneously applicable clauses.')
        try:
            docs = {}
            with TemporaryDirectory() as tmp:
                for i, (name, data) in enumerate(_uploads(uploads or []).items()):
                    path = Path(tmp) / (str(i) + Path(name).suffix.lower())
                    path.write_bytes(data)
                    docs[name] = read_document(path)
            if docs:
                name = st.selectbox("Read source lines", list(docs))
                st.code("\n".join(f"{i}  {line}" for i,line in enumerate(docs[name].splitlines(),1)))
            annotations = st.text_area("Reviewed facts (JSON array)", "[]")
            if st.button("Check legal facts", disabled=not docs):
                rows = json.loads(annotations)
                if not isinstance(rows, list):
                    raise ValueError("Expected a JSON array")
                st.json(review(docs, rows))
        except Exception as exc:
            st.error(str(exc))
