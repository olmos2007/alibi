# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""G0 probe: does a Relate read_only connection refuse writes on its own (without ALIBI's regex)?"""
import os, tempfile, relate
p = os.path.join(tempfile.mkdtemp(), "t.rl")
db = relate.connect(p); db.execute("CREATE (:A {id: 1})"); db.close()
db = relate.connect(p, read_only=True)
for stmt in ["CREATE (:A {id: 2})", "MATCH (a:A) SET a.x = 1", "MATCH (a:A) DETACH DELETE a"]:
    try:
        db.execute(stmt); print("ACCEPTED:", stmt)
    except Exception as e:
        print("refused:", stmt, "->", type(e).__name__)
db.close()
db = relate.connect(p)
print("nodes after:", db.execute("MATCH (a:A) RETURN count(a) AS n, collect(a.x) AS x").data())
db.close()
