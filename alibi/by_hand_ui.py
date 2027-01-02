# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""The form in which a person enters what the program did not read, or takes back what it read wrongly (by_hand.py)."""
from __future__ import annotations

import html
import json
from pathlib import Path

from . import graph
from .by_hand import DEFAULT_ROLE, KINDS, WORDS, EntryError, enter, todo
from .schema import ALL_ROLES, RELATION_TYPES
from .settings import from_db

EVENT, TIE, LIMIT, NOTHING, WRONG = "An event", "A tie between two", "An approval limit", "Nothing for this case", "The program read it wrongly"
OTHER = "Another line…"
MONEY = ("PAYMENT", "APPROVAL", "JOURNAL_ENTRY")
ON_MACHINE = ("LOGIN", "LOGOFF", "FILE_ACCESS", "FILE_COPY", "USB_MOUNT", "USB_REMOVE", "VPN_LOGIN", "VPN_LOGOUT")


def label(code: str) -> str:
    return code.replace("_", " ").capitalize()


def _case(path: Path) -> dict:
    db = graph.connect(path, read_only=True)
    try:
        return {"todo": todo(db), "places": {x["id"]: x["name"] for x in from_db(db).locations},
                "texts": {r["id"]: (r["text"] or "").splitlines() for r in graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.text AS text ORDER BY id")}}
    finally:
        db.close()


def _read_here(path: Path, doc: str, line: int) -> list[dict]:
    db = graph.connect(path, read_only=True)
    try:
        return graph.facts_of_line(db, doc, line)
    finally:
        db.close()


def _event(st, places: dict) -> dict:
    a, b, c = st.columns([2, 2, 1])
    kind = a.selectbox("What happened", KINDS, index=KINDS.index("ARRIVAL"), format_func=label, key="hand_kind")
    e = {"kind": kind, "at": b.text_input("Date and time", placeholder="04.03.2026 02:30", key="hand_at")}
    if around := c.number_input("Give or take, minutes", 0, 1440, 0, key="hand_around"):
        e["give_or_take"] = int(around)
    people = []
    for i in range(2):
        a, b = st.columns(2)
        name = a.text_input("Who, full name as the document writes it" if i == 0 else "And who", key=f"hand_who_{i}")
        role = b.selectbox("Role" if i == 0 else "Their role", ["", *ALL_ROLES], key=f"hand_role_{i}",
                           format_func=lambda r: r or f"the usual one ({DEFAULT_ROLE.get(kind, 'subject')})")
        if name.strip():
            people.append([name, role])
    e["people"] = people
    a, b = st.columns(2)
    e["place"] = a.selectbox("Where", ["", *places], format_func=lambda i: places.get(i, "the line does not say"), key="hand_place")
    e["said_by"] = b.text_input("Told by (leave empty for a record)", key="hand_said_by")
    if kind in MONEY:
        a, b, c, d = st.columns(4)
        e["amount"] = a.number_input("Amount", min_value=0.0, value=None, key="hand_amount")
        e["currency"] = b.text_input("Currency", placeholder="UZS", key="hand_currency")
        if kind != "APPROVAL":
            e["from_account"] = c.text_input("From account", key="hand_from_account")
            e["to_account"] = d.text_input("To account", key="hand_to_account")
    if kind in ON_MACHINE:
        a, b = st.columns(2)
        e["device"] = a.text_input("Computer or device", key="hand_device")
        e["file"] = b.text_input("File", key="hand_file")
    if kind in ("SIGNATURE", "MESSAGE"):
        e["contract"] = st.text_input("Contract number", key="hand_contract")
    if kind in WORDS and kind == "DENIAL":
        a, b = st.columns(2)
        e["denies"] = {"relation": a.selectbox("Denies that they", list(RELATION_TYPES), format_func=label, key="hand_denies"),
                       "target": b.text_input("Whom or what", key="hand_denies_target")}
    return e


def _entry(st, what: str, places: dict) -> dict:
    if what == NOTHING:
        return {"nothing": True}
    if what == WRONG:
        return {"wrong": True}
    if what == LIMIT:
        a, b, c = st.columns(3)
        return {"limit_of": a.text_input("Whose limit", key="hand_limit_of"), "amount": b.number_input("Amount", min_value=0.0, value=None, key="hand_limit"),
                "currency": c.text_input("Currency", placeholder="UZS", key="hand_limit_currency")}
    if what == TIE:
        a, b, c = st.columns(3)
        return {"from": a.text_input("Who", key="hand_tie_from"), "relation": b.selectbox("Tie", list(RELATION_TYPES), format_func=label, key="hand_tie"),
                "to": c.text_input("Of whom or what", key="hand_tie_to")}
    return _event(st, places)


def render(st, path: Path) -> bool:
    """Draw the form. True if the case was changed: the caller then reads it again."""
    if done := st.session_state.pop("hand_done", None):
        st.success(done)
    with st.expander("Enter a fact by hand, or take back one read wrongly", expanded=bool(st.session_state.get("hand_open"))):
        st.caption("Read the line and say what it records. The entry is checked against the document, the rules run again, and your name stays with the fact.")
        case = _case(path)
        rows = case["todo"]
        by = st.text_input("Your name", key="hand_by")
        pick = st.selectbox("Line", [*range(len(rows)), OTHER], key="hand_line",
                            format_func=lambda i: i if i == OTHER else f"{rows[i]['document']}:{rows[i]['line']} · {rows[i]['text'][:110]}")
        if pick == OTHER:
            a, b = st.columns([3, 1])
            doc = a.selectbox("In document", list(case["texts"]), key="hand_document")
            line = int(b.number_input("Line number", 1, max(1, len(case["texts"][doc])), 1, key="hand_number"))
        else:
            doc, line = rows[pick]["document"], rows[pick]["line"]
            st.caption(f"Why it is here: {rows[pick]['why']}")
        lines = case["texts"][doc]
        near = range(max(1, line - 3), min(len(lines), line + 3) + 1)
        st.html("<pre style='white-space:pre-wrap;padding:10px;border-radius:6px;background:rgba(20,10,44,.85);color:#f1ecff'>" + "\n".join(
            (f"<b style='color:#fbb315'>{n:>3}  {html.escape(lines[n - 1])}</b>" if n == line else f"{n:>3}  {html.escape(lines[n - 1])}") for n in near) + "</pre>")
        facts = _read_here(path, doc, line)
        for x in facts:
            st.caption(f"Read from this line: {label(x['kind'])} · {x['text'][:160]}")
        what = st.radio("This line says", [EVENT, TIE, LIMIT, NOTHING, *([WRONG] if facts else [])], horizontal=True, key="hand_what")
        entry = {"document": doc, "line": line, **_entry(st, what, case["places"])}
        note = st.text_input("What is wrong with it" if what == WRONG else "Note (how you know it, if the document does not say it)", key="hand_note")
        same = json.dumps(entry, sort_keys=True, ensure_ascii=False)
        refused = st.session_state.get("hand_refused") or {}
        confirm = False
        if refused.get("entry") == same:
            st.warning("The document does not say this: " + "; ".join(refused["missing"]))
            confirm = st.checkbox("I know it from elsewhere and vouch for it (the note says how)", key="hand_confirm")
        if not st.button("Enter", type="primary", key="hand_enter"):
            return False
        try:
            rep = enter(path, [{**{k: v for k, v in entry.items() if v not in (None, "", [])}, "note": note, **({"confirm": True} if confirm else {})}], by, log=lambda *_: None)
        except EntryError as x:
            st.session_state["hand_open"] = True
            if x.missing and not confirm:
                st.session_state["hand_refused"] = {"entry": same, "missing": x.missing}
                st.rerun()
            st.error(str(x))
            return False
        said = rep["unchanged"] or [f"Entered: {doc}, line {line}."]
        said += [f"New finding: {f['title']}." for f in rep["new_findings"]] + [f"No longer found: {t}." for t in rep["gone_findings"]]
        st.session_state.update(hand_done=" ".join(said), hand_refused=None, hand_open=True)
        return True
