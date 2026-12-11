"""Compare terminal connectors on the bundled case's supported entity projection."""
from collections import defaultdict, deque
from itertools import combinations
from statistics import median
from time import perf_counter_ns

from alibi import graph
from alibi.evidence_tree import connecting_edges, evidence_tree
from alibi.pipeline import ROOT
from alibi.schema import RELATION_TYPES


def run():
    path = ROOT/"case.rl"
    db = graph.connect(path, read_only=True)
    try:
        rows = graph.q(db, """MATCH (a)-[r]->(b) WHERE type(r) IN $types AND r.admissible=true
            AND r.grounded=true AND r.doc IS NOT NULL AND r.line>0 AND r.quote IS NOT NULL
            RETURN a.id AS source,b.id AS target,type(r) AS relation,r.doc AS document,
                   r.line AS line,r.quote AS quote""", {"types": sorted(RELATION_TYPES)})
    finally:
        db.close()
    neighbors = defaultdict(set)
    for row in rows:
        a,b = row["source"],row["target"]
        neighbors[a].add(b)
        neighbors[b].add(a)
    def bfs(a):
        prev, dist = {a:None}, {a:0}
        queue=deque([a])
        while queue:
            v=queue.popleft()
            for w in sorted(neighbors[v]):
                if w not in prev:
                    prev[w],dist[w]=v,dist[v]+1
                    queue.append(w)
        return prev,dist
    maps={a:bfs(a) for a in neighbors}
    counts=defaultdict(int)
    size=[0,0,0]
    timing=[[],[]]
    for ids in combinations(sorted(neighbors),3):
        a,b,c=ids
        if b not in maps[a][0] or c not in maps[a][0]:
            continue
        start=perf_counter_ns()
        parent,_=bfs(a)
        used=set()
        for end in (b,c):
            while end!=a:
                used.add(end)
                end=parent[end]
        timing[0].append(perf_counter_ns()-start)
        start=perf_counter_ns()
        tree=connecting_edges(ids,rows)
        timing[1].append(perf_counter_ns()-start)
        optimum=min(sum(maps[v][1][x] for v in ids) for x in maps[a][1])
        k=len(tree)
        counts["triples"]+=1
        counts["shorter"]+=k<len(used)
        counts["longer"]+=k>len(used)
        counts["optimal"]+=k==optimum
        for i,n in enumerate((len(used),k,optimum)):
            size[i]+=n
    print(dict(counts),"edge totals (root paths / connector / exact)",size)
    print("median us (BFS prebuilt adjacency / connector including adjacency)",[round(median(v)/1000,2) for v in timing])
    ids=["person:rustam_aliev","org:kestrel_supply","org:ostrava_trading_fze"]
    times=[]
    for _ in range(31):
        start=perf_counter_ns()
        answer=evidence_tree(path,ids)
        times.append(perf_counter_ns()-start)
    print("full query median ms",round(median(times)/1e6,3),"edges",len(answer["edges"]))


if __name__=="__main__":
    run()
