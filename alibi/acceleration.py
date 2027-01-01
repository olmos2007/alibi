"""Opt-in bounded, process-local acceleration. Never caches final findings or skips validation."""
from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
from threading import Lock
from pathlib import Path

from . import graph
from .documents import read_document
from .schema import DEFAULT_TZ

class AccelerationContext:
    """One operation/session only; no persistent sensitive cache."""
    def __init__(self, workers=4, max_entries=16, max_bytes=8_000_000):
        if type(workers) is not int or not 1<=workers<=4:
            raise ValueError("workers must be 1–4")
        if not 1<=max_entries<=64 or not 1<=max_bytes<=32_000_000:
            raise ValueError("Invalid cache limits")
        self.workers=workers
        self.max_entries=max_entries
        self.max_bytes=max_bytes
        self._items=OrderedDict()
        self._bytes=0
        self._lock=Lock()
        self.hits=0
        self.misses=0
        self.rule_hits=0
        self.rule_misses=0
        self._rule=None

    def parse_ledger(self,text,zone=DEFAULT_TZ):
        from .structured_ledger import extract_ledger
        # Cache is scoped to this live process and exact parser implementation.
        key=(extract_ledger,zone,hashlib.sha256(text.encode()).digest())
        with self._lock:
            if key in self._items:
                raw,size=self._items.pop(key)
                self._items[key]=(raw,size)
                self.hits+=1
                return deepcopy(raw)
            self.misses+=1
        raw=extract_ledger(text,zone)
        size=len(json.dumps(raw,ensure_ascii=False).encode())
        if size<=self.max_bytes:
            with self._lock:
                if key in self._items:
                    self._bytes-=self._items.pop(key)[1]
                while self._items and (len(self._items)>=self.max_entries or self._bytes+size>self.max_bytes):
                    self._bytes-=self._items.popitem(last=False)[1][1]
                self._items[key]=(deepcopy(raw),size)
                self._bytes+=size
        return raw

    def prepare(self,paths):
        """Bounded windows; yield in original order, never share a registry or connection."""
        def read(p):
            text=read_document(p)
            # Preserve duplicate/skip behavior: parse only on consumption by caller.
            return p,text
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            for i in range(0,len(paths),self.workers):
                yield from pool.map(read,paths[i:i+self.workers])

    def rule_rows(self,db,rule):
        from .rules import R4_LOOP,rule_sha256
        if rule is not R4_LOOP:
            return graph.q(db,rule.cypher,rule.params)
        # Exact ordered graph projection of every value read by R4_LOOP.
        # Include edge multiplicity, endpoint IDs and every property, even unused ones.
        # The query depends only on Account nodes, PAID edges and incoming HOLDS names.
        # Refuse oversized or unsupported projections; do the normal full query.
        try:
            accounts=graph.q(db,"MATCH (a:Account) RETURN a {.*} AS props LIMIT 2001")
            payments=graph.q(db,"MATCH (a:Account)-[r:PAID]->(b:Account) RETURN a.id AS a,b.id AS b,r {.*} AS props LIMIT 4001")
            holders=graph.q(db,"MATCH (h)-[r:HOLDS]->(a:Account) RETURN h {.*} AS holder,a.id AS a,r {.*} AS props LIMIT 4001")
            # Holder selection uses [0], so multiple holders may depend on graph order.
            # Likewise multiple equivalent payment edges can change the first path chosen.
            # Do not reuse when these cases are present.
            if len(accounts)>2000 or len(payments)>4000 or len(holders)>4000:
                raise ValueError("Projection budget exceeded")
            if len({r["a"] for r in holders})!=len(holders):
                raise ValueError("Multiple holders")
            # Preserve returned order as part of the fingerprint, not just a set.
            def typed(v):
                from datetime import datetime,date
                if isinstance(v,datetime):
                    return {"datetime":v.isoformat()}
                if isinstance(v,date):
                    return {"date":v.isoformat()}
                raise TypeError(type(v).__name__)
            fingerprint=hashlib.sha256(json.dumps([rule_sha256(rule),accounts,payments,holders],
                sort_keys=True,separators=(",",":"),default=typed,allow_nan=False).encode()).digest()
        except Exception:
            self.rule_misses+=1
            self._rule=None
            return graph.q(db,rule.cypher,rule.params)
        # No cache across connections: preserve native ordering assumptions.
        # The only supported use is repeated evaluation inside one transaction.
        if self._rule is not None and self._rule[0] is db and self._rule[1]==fingerprint:
            self.rule_hits+=1
            return deepcopy(self._rule[2])
        self.rule_misses+=1
        rows=graph.q(db,rule.cypher,rule.params)
        self._rule=(db,fingerprint,deepcopy(rows)) if len(rows)<=256 and all(r.get('n_variants')==1 for r in rows) else None
        return rows

    def clear_rule(self):
        self._rule=None

    def stats(self):
        return {"parse_hits":self.hits,"parse_misses":self.misses,"rule_hits":self.rule_hits,
                "rule_misses":self.rule_misses,"cache_entries":len(self._items),"cache_bytes":self._bytes,
                "workers":self.workers}


def parallel_preview(path, workers=4):
    """Full R1–R9 preview on an immutable private snapshot, no publication.
    R10, audit and authoritative findings are still produced by normal detect.
    """
    import shutil
    import tempfile
    import time
    from .integrity import check
    from .rules import (active_rules, INADMISSIBLE_EVENTS, TYPED_RELATION_GUARD,
                        render_rule_rows, order_findings, rules_for, rules_sha256)
    from .schema import RELATION_TYPES
    if type(workers) is not int or not 1<=workers<=4:
        raise ValueError("workers must be 1–4")
    path=Path(path)
    if not path.is_file():
        raise ValueError("A persistent case file is required")
    if path.stat().st_size>256*1024*1024:
        raise ValueError("Preview snapshot exceeds 256 MiB; use native detect")
    def digest(p):
        with p.open("rb") as f:
            return hashlib.file_digest(f,"sha256").hexdigest()
    started=time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="contranexis-preview-") as tmp:
        snapshot=Path(tmp)/"preview.rl"
        sha=digest(path)
        shutil.copyfile(path,snapshot)
        if digest(snapshot)!=sha or digest(path)!=sha:
            raise RuntimeError("Case changed during snapshot; retry with closed writers")
        db=graph.connect(snapshot,read_only=True)
        try:
            db.statement_timeout=30
            if not check(db)["ok"]:
                raise ValueError("Case integrity failed; no preview")
            if graph.q(db,INADMISSIBLE_EVENTS) or graph.q(db,TYPED_RELATION_GUARD,{"types":sorted(RELATION_TYPES)}):
                raise ValueError("Native quarantine guard requires repair; run detect")
            selected = active_rules(db)
            sha_rules = rules_sha256(rules_for(db))
        finally:
            db.close()
        def evaluate(rule):
            conn=graph.connect(snapshot,read_only=True)
            try:
                conn.statement_timeout=30
                return render_rule_rows(conn,rule,graph.q(conn,rule.cypher,rule.params))
            finally:
                conn.close()
        mode="parallel" if workers>1 else "sequential"
        t=time.perf_counter()
        if workers>1:
            try:
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    groups=list(pool.map(evaluate,selected))
            except Exception:
                # Discard all partial results. Re-run every query sequentially.
                mode="sequential fallback"
                groups=[evaluate(rule) for rule in selected]
        else:
            groups=[evaluate(rule) for rule in selected]
        findings=order_findings([f for group in groups for f in group])
        rule_seconds=time.perf_counter()-t
        if digest(snapshot)!=sha:
            raise RuntimeError("Read-only snapshot changed")
        return {"mode":mode,"case_sha256":sha,"rules_sha256":sha_rules,
                "rule_seconds":rule_seconds,"total_seconds":time.perf_counter()-started,
                "scope":"Read-only R1–R9 preview, no R10 recomputation or publication; original detect remains authoritative.",
                "findings":findings}
