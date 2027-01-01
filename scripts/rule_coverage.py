# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Write reports/rule_coverage.md from the cases of tests/test_rule_matrix.py (which runs them)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.test_rule_matrix import REPORT, table  # noqa: E402

if __name__ == "__main__":
    REPORT.write_text(table(), encoding="utf-8", newline="\n")
    print(f"-> {REPORT}")
