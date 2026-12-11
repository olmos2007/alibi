from pathlib import Path
import hashlib
from alibi.hybrid_search import rank_candidates, search_case, native_indexes

def row(i,text):
    return {"id":i,"text":text,"sources":[{"doc":i,"line":1,"quote":text,"sha":"test"}]}

def test_balanced_expansion():
    rows=[row("a","invoice payment alpha"),row("b","invoice beta"),row("c","unrelated travel"),row("d","ownership director"),row("e","contract agreement")]
    links=[("a","rare1"),("b","rare1"),("a","rare2"),("d","rare2"),("a","rare3"),("d","rare3"),("d","chain"),("e","chain")]
    hits=rank_candidates("alpha",rows,links)
    assert hits[0]["id"]=="a"
    assert {r["id"] for r in hits}=={"a","b","d"}
    assert all(r["origin"]=="one-hop context" for r in hits[1:])

def test_hubs_and_unrelated_not_retrieved():
    rows=[row("a","alpha invoice")]+[row(str(i),"invoice beta") for i in range(20)]
    assert [h["id"] for h in rank_candidates("alpha",rows,[(r["id"],"hub") for r in rows])]==["a"]
    assert rank_candidates("unmatched",rows,[])==[]

def test_native_search_indexes():
    rows=[row("a","invoice payment"),row("b","flight airport")]
    lexical,semantic,status=native_indexes("invoice",rows)
    assert status=={"fulltext":"native","vector":"native"}
    assert lexical[0]=="a" and semantic[0]=="a"

def test_case_read_only_and_sources():
    path=Path(__file__).resolve().parents[1]/"case.rl"
    before=hashlib.sha256(path.read_bytes()).hexdigest()
    result=search_case(path,"payment")
    assert result["results"]
    assert len(result["results"])<=10
    assert all(x["sources"] and all(s["quote"] and s["line"] and s["sha"] for s in x["sources"]) for x in result["results"])
    assert hashlib.sha256(path.read_bytes()).hexdigest()==before
