# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Write reports/dependency_licenses.md: the licence each locked package declares about itself.

    python scripts/license_list.py        (in an environment installed from requirements-lock.txt)

Read from the installed packages' own metadata. It is a list, not legal advice."""
import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports" / "dependency_licenses.md"
# not installed on every system, so their licence is written down here
ELSEWHERE = {"colorama": "BSD-3-Clause (Windows only)"}


def locked() -> list[tuple[str, str]]:
    return re.findall(r"^([A-Za-z0-9_.-]+)==([^\s;\\]+)", (ROOT / "requirements-lock.txt").read_text(encoding="utf-8"), re.M)


def licence(name: str) -> str:
    try:
        m = metadata.metadata(name)
    except metadata.PackageNotFoundError:
        return ELSEWHERE.get(name.lower(), "not installed here")
    if m.get("License-Expression"):
        return m["License-Expression"]
    classes = [c.split(" :: ")[-1] for c in m.get_all("Classifier") or [] if c.startswith("License ::")]
    text = (m.get("License") or "").strip().splitlines()
    if classes or text:
        return ", ".join(classes) or text[0][:80]
    for f in metadata.files(name) or []:            # only the licence text itself comes with the package
        if f.name.upper().startswith(("LICENSE", "LICENCE")):
            return f"{f.locate().read_text(encoding='utf-8').strip().splitlines()[0][:80]} (its licence file)"
    return "not stated"


def main() -> int:
    rows, wrong = [], []
    for name, version in locked():
        rows.append((name, version, licence(name)))
        try:
            if metadata.version(name) != version:
                wrong.append(f"{name} {metadata.version(name)} installed, {version} locked")
        except metadata.PackageNotFoundError:
            pass
    if wrong:
        sys.exit("The environment does not match the lock: " + "; ".join(wrong))
    look = [r for r in rows if re.search(r"GPL|MPL|Mozilla|EUPL|CDDL|not stated|not installed|proprietary", r[2], re.I)]
    out = ["# Licences of the dependencies", "", "Written by `python scripts/license_list.py` from the metadata of the packages in "
           "`requirements-lock.txt`.", "Each package's own files decide; this is a list, not legal advice.", "",
           f"{len(rows)} packages. To look at before redistributing them with the program: "
           + ("; ".join(f"{n} ({x})" for n, _, x in look) or "none") + ".", "", "| Package | Version | Licence it declares |", "|---|---|---|"]
    OUT.write_text("\n".join(out + [f"| {n} | {v} | {x} |" for n, v, x in rows]) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(rows)} packages, {len(look)} to look at -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
