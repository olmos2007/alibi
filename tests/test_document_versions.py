import hashlib
import json

from alibi import graph
from alibi.cli import main


def test_versions_preserves_history_order_and_reads_legacy_case(tmp_path, capsys):
    path = tmp_path / "versions.rl"
    db = graph.connect(path)
    try:
        db.execute("CREATE (:Document {id:'z', sha256:'current', previous_sha256:['b','a','b']})")
        db.execute("CREATE (:Document {id:'a', sha256:'text', file_sha256:'raw'})")
    finally:
        db.close()
    before = hashlib.sha256(path.read_bytes()).digest()
    main(["versions", "--case", str(path)])
    report = json.loads(capsys.readouterr().out)
    assert report["schema"] == "alibi.document-digests.v1"
    assert report["documents"] == [
        {"document_id": "a", "current_text_sha256": "text", "current_file_sha256": "raw",
         "previous_text_sha256": []},
        {"document_id": "z", "current_text_sha256": "current", "current_file_sha256": None,
         "previous_text_sha256": ["b", "a", "b"]},
    ]
    assert hashlib.sha256(path.read_bytes()).digest() == before
