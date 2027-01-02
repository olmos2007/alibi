# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Papers in layouts the reader had not seen (D48). Each of the five batches in tests/papers was written, with what it
says, before the reader saw it; the first reading found 42, 37, 22, 44 and 43 per cent of the facts; of the rest, three
quarters were listed for a person and a quarter was lost in silence (D50). After that the reader was improved on them, so these files no longer measure anything: they keep what it
can read now, and what it must not claim to have read."""
import json
from pathlib import Path

import pytest

from alibi import graph
from alibi.pipeline import build
from alibi.record_reader import read_records
from alibi.unread import unread_lines
from alibi.rules import run_rules
from tests.invented_cases import facts, write_case

FOLDER = Path(__file__).parent / "papers"


def batch(path: Path) -> tuple[dict, dict[str, tuple[str, list[str], list[str]]]]:
    """The settings of a batch and its papers: name -> (text, facts, unread lines)."""
    settings, papers, part = {}, {}, None
    for line in path.read_text(encoding="utf-8").split("\n"):
        if line.startswith("@places "):
            settings = json.loads(line[len("@places "):])
        elif line.startswith("=== "):
            part = ([], [], [])
            papers[line[4:]] = part
            now = part[0]
        elif part is not None and line in ("--- facts", "--- unread"):
            now = part[1 if line == "--- facts" else 2]
        elif part is not None:
            now.append(line)
    return settings, {name: ("\n".join(text), [x for x in said if x], [x for x in unread if x]) for name, (text, said, unread) in papers.items()}


BATCHES = {path.stem: batch(path) for path in sorted(FOLDER.glob("*.txt"))}


def read(settings: dict, name: str, text: str):
    return read_records(name, text, zone=settings["timezone"], places=settings["timezones"], locations=settings["locations"])


def props(raw: dict) -> list[str]:
    return [f"{e['name']}: " + ", ".join(f"{k} {v}" for k, v in sorted(e["props"].items())) for e in raw["entities"] if e["type"] in ("Person", "Organization") and e.get("props")]


@pytest.mark.parametrize("name, paper", [(name, paper) for name, (_, papers) in BATCHES.items() for paper in papers])
def test_every_paper_gives_what_was_written_out(name, paper):
    settings, papers = BATCHES[name]
    text, said, left = papers[paper]
    f = read(settings, paper, text)
    raw = f.raw()
    assert facts(raw) + props(raw) == said
    assert [text.splitlines()[n - 1].strip() for n in unread_lines(f)] == left


# what was planted in each batch, and nothing else; for the museum also the cycle the money of its own purchase makes
FINDINGS = {
    "canteen": ["R4 Money paid to Tansiq Taom LLC came back to Кодиров Бахром Адилович's own account: UZS 48,000,000 via 1 route(s)"],
    "garden": ["R4 Money paid to ОсОО «Арча Экспорт» came back to Мамытов Эрлан Кубанычевич's own account: KGS 850,000 via 1 route(s)"],
    "museum": ["R4 Money paid to ООО «Реставратор Плюс» came back to Лапин Игорь Олегович's own account: UZS 26,600,000 via 10 route(s)",
               "R4 Money round-trip: Городской музей -> ООО «Реставратор Плюс» -> Sam Art MChJ -> Городской музей",
               "R7 2 payments to ООО «Реставратор Плюс» each just under Лапин Игорь Олегович's UZS 100,000,000 limit"],
    "roads": ["R4 Money paid to ООО «Бетон Сити» came back to Рахимов Санжар Алишерович's own account: UZS 60,000,000 via 1 route(s)",
              "R6 Рахимов Санжар Алишерович approved UZS 485,000,000 to ООО «Бетон Сити», run by the approver's сестра"],
    "transport": ["R7 2 payments to Shina Servis LLC each just under Ахмедов Тимур Саидович's UZS 120,000,000 limit"],
}


@pytest.mark.parametrize("name", sorted(BATCHES))
def test_a_case_built_from_a_batch(name, tmp_path):
    """Reading paper by paper does not show what goes wrong later. Built as whole cases, the batches stopped a build
    (a person known only by a login), had true approvals refused (the amount stands above the list of approvers), got a
    payment counted twice (one account as an IBAN and without 'UZ20') and a false finding (founders sign before the
    day of registration)."""
    settings, papers = BATCHES[name]
    folder = write_case(tmp_path / "docs", {"name": name, **settings, "docs": {paper: text for paper, (text, _, _) in papers.items()}})
    build(folder, tmp_path / "case.rl", source="code", log=lambda *a: None)
    db = graph.connect(tmp_path / "case.rl")
    try:
        held = graph.q(db, "MATCH (x:Quarantine) RETURN x.doc AS doc, x.detail AS detail, x.reasons AS reasons ORDER BY x.doc")
        by_reader = [fact.split(": ", 1)[1] for _, said, _ in papers.values() for fact in said if fact.startswith("held ")]
        assert len(held) == len(by_reader) and all(any(why in str(h) for why in by_reader) for h in held), held
        assert sorted(f"{f['rule']} {f['title']}" for f in run_rules(db)) == FINDINGS[name]
    finally:
        db.close()


def test_all_batches_are_here():
    assert {name: len(papers) for name, (_, papers) in BATCHES.items()} == {"museum": 34, "transport": 31, "roads": 31, "garden": 24, "canteen": 24}
