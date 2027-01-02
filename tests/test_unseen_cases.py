# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""The two cases written for measuring (unseen_cases/) stay as they were written."""
import hashlib
import json
from pathlib import Path

import pytest

from alibi.documents import read_document
from alibi.extract import parse_dt
from alibi.schema import ALL_ROLES, EVENT_KINDS, RELATION_TYPES

CASES = Path(__file__).resolve().parent.parent / "unseen_cases"


def test_the_frozen_files_are_unchanged():
    frozen = json.loads((CASES / "frozen.json").read_text(encoding="utf-8"))["files"]
    now = {p.relative_to(CASES).as_posix(): hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
           for case in ("clinic", "silk") for p in (CASES / case).rglob("*") if p.is_file()}
    assert now == frozen


@pytest.mark.parametrize("case", ["clinic", "silk"])
def test_every_reference_fact_quotes_its_document(case):
    reference = json.loads((CASES / case / "reference.json").read_text(encoding="utf-8"))
    docs = {p.stem: read_document(p).splitlines() for p in (CASES / case / "documents").iterdir()}
    assert set(docs) == {k for k in reference if not k.startswith("_")}
    for name, lines in docs.items():
        for r in reference[name]["relations"]:
            assert r["type"] in RELATION_TYPES and any(r["quote"] in ln for ln in lines), (name, r)
        for e in reference[name]["events"]:
            assert any(e["quote"] in ln for ln in lines), (name, e["quote"])
            assert e["kind"] in EVENT_KINDS and parse_dt(e["at"])[0] and all(p["role"] in ALL_ROLES for p in e["participants"])
