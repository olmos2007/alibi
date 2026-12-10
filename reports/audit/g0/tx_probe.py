# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""G0 probe: does Relate 1.5 roll back a multi-statement write when autocommit is off?"""
import os, sys, tempfile
import relate
d = tempfile.mkdtemp()
p = os.path.join(d, "t.rl")
db = relate.connect(p)
print("autocommit default:", db.autocommit)
db.execute("CREATE (:A {id: 1})")
try:
    db.autocommit = False
    db.execute("CREATE (:A {id: 2})")
    db.execute("CREATE (:A {id: 3})")
    db.rollback()
    n = db.execute("MATCH (a:A) RETURN count(a) AS n").data()[0]["n"]
    print("after rollback, nodes:", n, "(1 means rollback works)")
    db.execute("CREATE (:A {id: 4})")
    db.commit()
    n = db.execute("MATCH (a:A) RETURN count(a) AS n").data()[0]["n"]
    print("after commit, nodes:", n)
except Exception as e:
    print("ERROR", type(e).__name__, e)
db.close()
db = relate.connect(p)
print("reopened, nodes:", db.execute("MATCH (a:A) RETURN count(a) AS n").data()[0]["n"])
db.close()
