"""Bounded evidence retrieval. Never creates findings or writes to the case."""
from __future__ import annotations
from collections import Counter, defaultdict
import math
import re
from . import graph

# Transparent, fixed domain vocabulary, not a learned embedding model.
CONCEPTS = (
    ("payment","transfer","paid","wire","перевод","оплата","платеж","платёж","to'lov"),
    ("refund","return","round","loop","возврат","круговой","qaytarish"),
    ("contract","agreement","signature","signed","договор","подпись","shartnoma"),
    ("invoice","billing","receipt","счет","счёт","инвойс","hisob"),
    ("flight","travel","airport","рейс","перелет","перелёт","parvoz"),
    ("badge","entry","exit","presence","пропуск","вход","выход","kirish"),
    ("login","credential","password","логин","пароль","kirish"),
    ("file","copy","usb","download","файл","копирование","fayl"),
    ("registration","registered","company","регистрация","компания","korxona"),
    ("approval","approved","authorization","согласование","одобрение","tasdiq"),
    ("denial","denied","testimony","statement","отрицание","показания","bayonot"),
    ("ownership","owner","director","владелец","директор","egasi"),
)
STOP = set("the a an of to in for is on and or at by with what where when show find и в на по с из что где когда найди покажи".split())
MAX_EVENTS = 2000
MAX_SOURCES = 6000
MAX_HUB = 12
MAX_NEIGHBORS = 2
MAX_SEEDS = 5
MAX_RESULTS = 10

def tokens(text):
    return {x for x in re.findall(r"[^\W_]+",text.casefold()) if len(x)>1 and x not in STOP}

def _vector_from_tokens(t):
    return [float(bool(t.intersection(group))) for group in CONCEPTS]

def vector(text):
    return _vector_from_tokens(tokens(text))

def cosine(a,b):
    norm=math.sqrt(sum(x*x for x in a)*sum(x*x for x in b))
    return sum(x*y for x,y in zip(a,b))/norm if norm else 0.0

def rank_candidates(query, rows, links, lexical=None, semantic=None):
    """One expansion round via admitted event/entity edges. No recursive graph traversal."""
    q=tokens(query); v=_vector_from_tokens(q)
    if not q:
        return []
    docs={r["id"]:r for r in rows}
    terms={k:tokens(r["text"]) for k,r in docs.items()}
    vectors={k:_vector_from_tokens(t) for k,t in terms.items()}
    lrank={k:i for i,k in enumerate(lexical or (),1)}
    vrank={k:i for i,k in enumerate(semantic or (),1)}
    scored={}
    for k,r in docs.items():
        overlap=len(q&terms[k])/len(q)
        sim=cosine(v,vectors[k])
        # Semantic-only hits require a meaningful concept, not a nonzero vector-index score.
        if overlap==0 and sim<0.55:
            continue
        score=0.6*overlap+0.4*sim
        score+=0.04/(lrank[k]) if k in lrank else 0
        score+=0.04/(vrank[k]) if k in vrank else 0
        if score>=0.20:
            scored[k]={"id":k,"score":round(score,6),"origin":"direct","via":[]}
    seeds=sorted(scored,key=lambda k:(-scored[k]["score"],k))[:MAX_SEEDS]
    entities=defaultdict(set); reverse=defaultdict(set)
    for e,x in links:
        if e in docs and x:
            entities[e].add(x); reverse[x].add(e)
    for seed in seeds:
        shared=defaultdict(set)
        for x in entities[seed]:
            if 2<=len(reverse[x])<=MAX_HUB:
                for k in reverse[x]-{seed}:
                    shared[k].add(x)
        candidates=[]
        for k,via in shared.items():
            if k in scored:
                continue
            sim=cosine(vectors[seed],vectors[k])
            # A single shared low-degree entity is insufficient without topical overlap.
            if len(via)<2 and sim<0.55:
                continue
            score=scored[seed]["score"]*0.60
            if score>=0.20:
                candidates.append((score,k,sorted(via)))
        for score,k,via in sorted(candidates,key=lambda x:(-x[0],x[1]))[:MAX_NEIGHBORS]:
            if k not in scored:
                scored[k]={"id":k,"score":round(score,6),"origin":"one-hop context","via":via,"seed":seed}
    ordered=sorted(scored.values(),key=lambda r:(-r["score"],r["id"]))[:MAX_RESULTS]
    return [{**r,"sources":docs[r["id"]]["sources"]} for r in ordered]

def native_indexes(query, rows, *, batch_size=128):
    """Disposable Relate store; bounded parameter batches reduce statement overhead."""
    if not isinstance(batch_size,int) or not 1<=batch_size<=256:
        raise ValueError("Invalid index batch size")
    db=graph.connect(":memory:")
    status={}; lexical=[]; semantic=[]
    try:
        for i in range(0,len(rows),batch_size):
            batch=[{"id":r["id"],"text":r["text"]} for r in rows[i:i+batch_size]]
            db.execute("UNWIND $rows AS row CREATE (:SearchItem {id:row.id,text:row.text})",{"rows":batch})
        try:
            db.execute("CREATE FULLTEXT INDEX evidence_text FOR (n:SearchItem) ON EACH [n.text]")
            # Only literal Unicode word tokens reach the search expression.
            q=" ".join(sorted(tokens(query)-{"and","or","not"}))
            lexical=[r["id"] for r in graph.q(db,"MATCH (n:SearchItem) SEARCH n IN (FULLTEXT INDEX evidence_text FOR $q LIMIT 20) SCORE AS score RETURN n.id AS id ORDER BY score DESC, id",{"q":q})]
            status["fulltext"]="native"
        except Exception:
            status["fulltext"]="local token fallback"
        try:
            qv=vector(query)
            if any(qv):
                for i in range(0,len(rows),batch_size):
                    batch=[]
                    for row in rows[i:i+batch_size]:
                        v=vector(row["text"])
                        if any(v):
                            batch.append({"id":row["id"],"v":v})
                    if batch:
                        db.execute("UNWIND $rows AS row MATCH (n:SearchItem {id:row.id}) SET n.embedding=vector(row.v,12,FLOAT32)",{"rows":batch})
                db.execute("CREATE VECTOR INDEX evidence_vec FOR (n:SearchItem) ON (n.embedding) OPTIONS {indexConfig:{`vector.dimensions`:12,`vector.similarity_function`:'cosine'}}")
                semantic=[r["id"] for r in graph.q(db,"MATCH (n:SearchItem) SEARCH n IN (VECTOR INDEX evidence_vec FOR $v LIMIT 20) SCORE AS score RETURN n.id AS id ORDER BY score DESC, id",{"v":qv})]
                status["vector"]="native"
            else:
                status["vector"]="no supported query concept"
        except Exception:
            status["vector"]="local concept fallback"
    finally:
        db.close()
    return lexical,semantic,status

def search_case(path,query):
    if not 1<=len(query.strip())<=240 or not tokens(query):
        raise ValueError("Enter a query with words, up to 240 characters")
    db=graph.connect(path,read_only=True)
    try:
        db.statement_timeout=10
        events=graph.q(db,"MATCH (e:Event) WHERE e.admissible=true AND e.grounded=true RETURN e.id AS id ORDER BY id LIMIT 2001")
        if len(events)>MAX_EVENTS:
            raise ValueError("Experimental search supports at most 2000 admitted events; no silent truncation")
        raw=graph.q(db,"MATCH (e:Event)-[s:SOURCED_FROM]->(d:Document) WHERE e.admissible=true AND e.grounded=true AND s.admissible=true AND s.grounded=true RETURN e.id AS id,d.id AS doc,d.sha256 AS sha,s.line AS line,s.quote AS quote ORDER BY id,doc LIMIT 6001")
        if len(raw)>MAX_SOURCES:
            raise ValueError("Search source limit exceeded")
        grouped=defaultdict(list)
        for r in raw:
            if r["quote"] and r["line"] and r["sha"]:
                grouped[r["id"]].append({k:r[k] for k in ("doc","sha","line","quote")})
        rows=[{"id":k,"text":" ".join(s["quote"] for s in v),"sources":v} for k,v in sorted(grouped.items())]
        links=[]
        status={}
        try:
            rawlinks=graph.q(db,"MATCH (e:Event)-[:INVOLVES|FROM_ACCOUNT|TO_ACCOUNT|ON_DEVICE|TOUCHES|CONCERNS]->(x) WHERE e.admissible=true AND e.grounded=true RETURN DISTINCT e.id AS id,x.id AS entity ORDER BY id,entity LIMIT 12001")
            if len(rawlinks)>12000:
                raise ValueError("Link budget exceeded")
            links=[(r["id"],r["entity"]) for r in rawlinks]
            status["graph"]="bounded"
        except Exception:
            status["graph"]="unavailable; direct retrieval only"
    finally:
        db.close()
    try:
        lexical,semantic,search_status=native_indexes(query,rows) if rows else ([],[],{"fulltext":"empty","vector":"empty"})
    except Exception:
        lexical,semantic,search_status=[],[],{"fulltext":"local token fallback","vector":"local concept fallback"}
    results=rank_candidates(query,rows,links,lexical,semantic)
    # A stored finding can overlap with a retrieved event; overlap is not a new rule run.
    try:
        db=graph.connect(path,read_only=True)
        try:
            db.statement_timeout=10
            matched=graph.q(db,"MATCH (f:Finding)-[:EVIDENCE]->(e:Event) WHERE e.id IN $ids RETURN DISTINCT e.id AS id,f.id AS finding,f.rule AS rule ORDER BY id,finding LIMIT 201",{"ids":[r["id"] for r in results]})
            if len(matched)>200:
                raise ValueError("Finding cross-reference limit exceeded")
            by_event=defaultdict(list)
            for m in matched:
                by_event[m["id"]].append({"id":m["finding"],"rule":m["rule"]})
            for hit in results:
                hit["stored_findings"]=by_event[hit["id"]]
            status["cross_reference"]="stored findings only"
        finally:
            db.close()
    except Exception:
        status["cross_reference"]="unavailable; retrieval still works"
    return {"status":status|search_status,"results":results,
            "scope":"Search leads only, not findings or independent confirmation. Shared source is not corroboration."}

def render_hybrid(st,path):
    with st.expander("Hybrid evidence search (experimental)"):
        st.caption("Independent read-only retrieval. One context expansion, no hub flooding. Search relevance is not proof.")
        query=st.text_input("Search source evidence",max_chars=240,key="hybrid_query")
        if st.button("Search evidence",key="hybrid_run"):
            try:
                result=search_case(path,query)
                st.write(result["status"])
                st.caption(result["scope"])
                if not result["results"]:
                    st.info("No sufficiently relevant evidence in this search.")
                for hit in result["results"]:
                    st.markdown(f"**{hit['origin']} · relevance {hit['score']:.2f}**")
                    if hit["via"]:
                        st.text("Shared entities: "+", ".join(hit["via"]))
                    if hit.get("stored_findings"):
                        st.caption("Overlapping stored findings (not independent confirmation): "+", ".join(f["rule"]+" "+f["id"] for f in hit["stored_findings"]))
                    for s in hit["sources"]:
                        st.caption(f"{s['doc']} · line {s['line']} · SHA-256 {s['sha']}")
                        st.text(s["quote"])
            except Exception as exc:
                st.warning(f"Search unavailable: {exc}. The rule engine is unchanged.")
