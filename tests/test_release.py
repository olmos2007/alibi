# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Release files agree with each other (D42). The offline install itself: scripts/offline_install_check.py."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def pins(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    return {n.lower().replace("_", "-"): v for n, v in re.findall(r"^([A-Za-z0-9_.-]+)==([^\s;\\]+)", text, re.M)}


def test_the_lock_holds_the_direct_dependencies_and_a_hash_for_every_file():
    direct, lock = pins("requirements.txt"), pins("requirements-lock.txt")
    assert direct and {n: lock.get(n) for n in direct} == direct
    blocks = re.split(r"^(?=[A-Za-z0-9_.-]+==)", (ROOT / "requirements-lock.txt").read_text(encoding="utf-8"), flags=re.M)[1:]
    assert len(blocks) == len(lock) and all(re.search(r"--hash=sha256:[0-9a-f]{64}", b) for b in blocks)


def test_every_locked_package_has_a_licence_line():
    listed = {n.lower(): v for n, v in re.findall(r"^\| ([\w.-]+) \| ([^ ]+) \|", (ROOT / "reports" / "dependency_licenses.md")
                                                  .read_text(encoding="utf-8"), re.M)}
    assert {n: listed.get(n) for n in pins("requirements-lock.txt")} == pins("requirements-lock.txt")
