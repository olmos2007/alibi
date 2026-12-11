"""Export only fictional judge inputs and the existing R4 query, not a real case."""
import json
from pathlib import Path
import sys
import tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from alibi.judge import sample_documents, build_challenge
from alibi.structured_ledger import extract_ledger
from alibi.report import evidence_report
from alibi.rules import R4_LOOP
from alibi import graph

CREATE = """UNWIND $rows AS row
MERGE (a:Account {id:row.src})
MERGE (b:Account {id:row.dst})
CREATE (a)-[:PAID {event_id:row.id,amount:row.amount,currency:row.currency,at:datetime(row.at)}]->(b)"""

def main(out):
    cases={}
    for amount in (1000,5000,100000):
        for closed in (True,False):
            docs=sample_documents(closed,amount)
            rows=[]
            for i,raw in enumerate(docs.values()):
                e=extract_ledger(raw.decode())["events"][0]
                rows.append({"id":str(i+1),"src":e["from_account"],"dst":e["to_account"],
                             "amount":e["amount"],"currency":e["currency"],"at":e["at"]})
            with tempfile.TemporaryDirectory() as tmp:
                path,_=build_challenge(Path(tmp),docs)
                report=evidence_report(path)
                expected=sum(f["rule"]=="R4" and f["facts"].get("check")=="round trip" for f in report["findings"])
                assert report["integrity"]["ok"] and expected==int(closed)
            db=graph.connect(":memory:")
            try:
                db.execute(CREATE,{"rows":rows})
                native=graph.q(db,R4_LOOP.cypher,R4_LOOP.params)
                assert len(native)==expected
                evidence=sorted({str(i) for r in native for i in r["evidence"]})
            finally:
                db.close()
            cases[f"{'closed' if closed else 'open'}-{amount}"]={"rows":rows,"expected_count":expected,"expected_evidence":evidence}
    out.write_text(json.dumps({"create":CREATE,"query":R4_LOOP.cypher,"params":R4_LOOP.params,"cases":cases},indent=2),encoding="utf-8")
if __name__=="__main__":
    main(Path(sys.argv[1]))
