"""Read-only presentation helpers and isolated synthetic comparison."""
from __future__ import annotations
import tempfile
from pathlib import Path

LEVELS = ("Brief", "Essential", "Detailed")
CAUTION = "An investigative lead, not proof of wrongdoing or source authenticity."
LESSONS = (
    ("Choose a case", "Open Case file in the sidebar. The bundled case is synthetic and uses stored reference extraction."),
    ("Review a finding", "Select a finding. Brief, Essential and Detailed explain the same stored result without a model."),
    ("Check evidence", "Read original quotes and line numbers. A statement is not necessarily an established fact."),
    ("Explore relationships", "Open Professional, then Graph or Timeline. R10 distinguishes related evidence from independent sources."),
    ("Verify", "Open Verification Center and check the current case. A passing integrity check does not authenticate the original documents."),
    ("Experiment", "Open Evidence Lab to compare two fresh synthetic cases. Your current case is not modified."),
)

def explanation(finding, pack, level="Essential"):
    """Never use AI-authored text as a deterministic explanation."""
    if level not in LEVELS:
        raise ValueError("Unknown explanation level")
    base = finding.get("template_explanation")
    if not base and finding.get("explanation_source") == "template":
        base = finding.get("explanation")
    base = base or "No stored deterministic explanation is available. Review the rule and source evidence."
    refs = sorted({(str(s.get("doc") or "unknown"), str(s.get("line") or "unknown"))
                   for e in pack for s in e.get("sources", [])})
    result = {"title": finding.get("title"), "rule": finding.get("rule"),
              "summary": base, "caution": CAUTION}
    if level != "Brief":
        result.update(question=finding.get("question"), source_count=len({d for d, _ in refs}),
                      event_count=len(pack), references=refs)
    if level == "Detailed":
        result.update(facts=finding.get("facts") or {}, rule_sha256=finding.get("rule_sha256"),
                      evidence=pack, related=finding.get("corroborated_by") or [])
    return result

def compare_synthetic(amount):
    """Two real runs on disposable cases, no LLM and no current-case writes."""
    from .judge import build_challenge, sample_documents
    from .report import evidence_report
    with tempfile.TemporaryDirectory(prefix="contranexis-lab-") as temp:
        results = {}
        for label, closed in (("Closed", True), ("Open", False)):
            path, stats = build_challenge(Path(temp), sample_documents(closed, amount))
            report = evidence_report(path)
            results[label] = {"stats": stats, "findings": report["findings"],
                              "integrity": report["integrity"]["ok"]}
        return results

def render_explanation(st, finding, pack, level):
    result = explanation(finding, pack, level)
    st.text(result["summary"])
    if level != "Brief":
        st.caption(f"{result['event_count']} evidence events · {result['source_count']} source documents")
        if result["question"]:
            st.write("Rule checks:")
            st.text(result["question"])
        st.text("Verify the cited original records before drawing conclusions.")
    if level == "Detailed":
        st.caption("Stored rule facts and provenance (not an AI explanation)")
        st.json({"facts": result["facts"], "rule_sha256": result["rule_sha256"],
                 "source_lines": result["references"], "related_findings": result["related"]}, expanded=False)
    st.caption(CAUTION)

def render_academy(st):
    # Session-only; no browser tracking, filesystem preferences or case writes.
    ss = st.session_state
    if "academy_step" not in ss:
        ss["academy_step"] = 0
    if "academy_open" not in ss:
        ss["academy_open"] = True
    if st.sidebar.button("Help / restart quick tour", key="academy_restart"):
        ss["academy_step"], ss["academy_open"] = 0, True
    if not ss["academy_open"]:
        return
    step = ss["academy_step"]
    with st.container(border=True):
        st.subheader("Quick tour")
        st.progress((step + 1) / len(LESSONS))
        title, body = LESSONS[step]
        st.markdown(f"**{step+1}/{len(LESSONS)} · {title}**")
        st.write(body)
        a, b, c = st.columns(3)
        if a.button("Skip tour", key="academy_skip"):
            ss["academy_open"] = False
            st.rerun()
        if b.button("Back", key="academy_back", disabled=step == 0):
            ss["academy_step"] -= 1
            st.rerun()
        if c.button("Finish" if step == len(LESSONS)-1 else "Next", key="academy_next"):
            if step == len(LESSONS)-1:
                ss["academy_open"] = False
            else:
                ss["academy_step"] += 1
            st.rerun()

def render_verification(st, case_path):
    from .report import evidence_report
    with st.expander("Verification Center"):
        st.caption("Historical benchmark: sparse synthetic booked transfers, no LLM. Shared Ubuntu runner, Relate 1.5.0; commit 3d3cdc5.")
        st.table([{"Transfers": 1000, "Total s": 2.269, "Peak RSS MB": 81},
                  {"Transfers": 10000, "Total s": 15.102, "Peak RSS MB": 245},
                  {"Transfers": 100000, "Total s": 157.368, "Peak RSS MB": 1735}])
        st.markdown("[Benchmark run](https://github.com/olmos2007/alibi/actions/runs/48545388956) · "
                    "[All CI runs, including failures](https://github.com/olmos2007/alibi/actions)")
        st.caption("Historical results are not a test of this checkout. Current regression status: consult CI. Real-document accuracy and production certification are not established.")
        if st.button("Verify current case", key="verify_current_case"):
            try:
                report = evidence_report(case_path)
                if report["integrity"]["ok"]:
                    st.success("Current case integrity check passed.")
                else:
                    st.error("Current case integrity check failed.")
                st.json({"integrity": report["integrity"], "latest_rule_run": report["latest_rule_run"],
                         "audit_head": report["audit_head"]}, expanded=False)
            except Exception as exc:
                st.error(f"Verification could not complete: {exc}")

def render_lab(st):
    with st.expander("Evidence Lab — compare two fresh cases"):
        st.caption("Changes only the last recipient in a fictional three-transfer chain. Runs the actual local rules twice; no AI, no modification to your current case.")
        amount = st.number_input("Lab initial amount (USD)", min_value=100, max_value=100000,
                                 value=1000, step=100, key="lab_amount")
        if st.button("Run both cases", key="lab_run"):
            try:
                with st.spinner("Building and checking both temporary Relate cases..."):
                    results = compare_synthetic(int(amount))
                for label, result in results.items():
                    st.markdown(f"**{label} loop**")
                    st.write({"findings": result["stats"]["findings"], "integrity": result["integrity"]})
                    for f in result["findings"]:
                        st.text(f"{f['rule']} · {f['title']}")
                        for e in f["evidence"]:
                            for s in e.get("sources", []):
                                st.caption(f"{s['doc']} · line {s['line']}")
                                st.text(s.get("quote") or "")
                st.caption("The difference is an analytical signal on synthetic data, not proof of fraud.")
            except Exception as exc:
                st.error(f"Comparison could not complete: {exc}")
