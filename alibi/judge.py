# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Community challenge: create a separate case from explicit structured input."""
from __future__ import annotations
import re
import tempfile
from pathlib import Path
from . import graph, pipeline
from .integrity import check
from .rules import run_rules, write_findings
from .structured_ledger import HEADER, COLUMNS, extract_ledger

MAX_DOCS = 10
MAX_ROWS = 300
MAX_BYTES = 256_000
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}\.txt", re.ASCII)


def sample_documents(closed: bool, amount: int) -> dict[str, bytes]:
    if type(closed) is not bool or type(amount) is not int or not 100 <= amount <= 100000:
        raise ValueError("Choose an integer amount from 100 to 100000")
    a,b,c,d = ("ZZ0000000301","ZZ0000000302","ZZ0000000303","ZZ0000000304")
    rows = [(a,b,amount),(b,c,amount*9//10),(c,a if closed else d,amount*8//10)]
    head = HEADER+"\n"+COLUMNS+"\n"
    return {f"challenge_{i}.txt": (head+f"2026-11-{20+i}T09:00:00+05:00|{src}|{dst}|{value}.00|USD|BOOKED\n").encode()
            for i,(src,dst,value) in enumerate(rows,1)}


def build_challenge(workspace: Path, documents: dict[str, bytes]) -> tuple[Path, dict]:
    """Validate every file, build in a unique temporary subdirectory, never touch a current case."""
    if not 1 <= len(documents) <= MAX_DOCS:
        raise ValueError("Choose 1–10 text documents")
    if len({n.casefold() for n in documents}) != len(documents):
        raise ValueError("Document names must be unique (ignoring case)")
    if any(not SAFE_NAME.fullmatch(n) for n in documents):
        raise ValueError("Use simple ASCII .txt names, without paths")
    if any(not isinstance(b,bytes) for b in documents.values()) or sum(map(len,documents.values())) > MAX_BYTES:
        raise ValueError("Input exceeds the 256000-byte challenge limit")
    count = 0
    for name, data in documents.items():
        try:
            count += len(extract_ledger(data.decode("utf-8"))["events"])
        except UnicodeDecodeError:
            raise ValueError(f"{name}: not UTF-8 text; save it as UTF-8 without BOM") from None
        except ValueError as e:
            raise ValueError(f"{name}: {e}") from None
    if count > MAX_ROWS:
        raise ValueError("Interactive challenge accepts at most 300 transfers")
    with tempfile.TemporaryDirectory(prefix="input-",dir=workspace) as temp:
        source=Path(temp)
        for name, data in documents.items():
            (source/name).write_bytes(data)
        # unique output directory; if a build or verification fails, remove its artifacts.
        result_dir=Path(tempfile.mkdtemp(prefix="case-",dir=workspace))
        out=result_dir/"challenge.rl"
        try:
            result=pipeline.build(source,out,source="structured_ledger",log=lambda *a:None)
            db=graph.connect(out)
            try:
                with graph.transaction(db):
                    found=run_rules(db)
                    write_findings(db,found)
                integrity=check(db)
            finally:
                db.close()
            if not integrity["ok"] or result["quarantined"]:
                raise RuntimeError("Challenge integrity check failed")
            return out, {"documents":result["documents"],"events":integrity["counts"]["events"],
                         "findings":len(found),"integrity":True}
        except BaseException:
            import shutil
            shutil.rmtree(result_dir,ignore_errors=True)
            raise
