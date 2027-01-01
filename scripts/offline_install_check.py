# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Does the project install and work on a computer without internet? (D42)

    python scripts/offline_install_check.py --wheels ./wheels

1. With internet: downloads the files of requirements-lock.txt into --wheels, checking their hashes
   (skipped with --no-download, on the offline computer).
2. Without: installs them into a new virtual environment with `pip --no-index --require-hashes`.
3. Runs `check` on a copy of the bundled case, `investigate` on the bank demo and the app script, with every
   connection to another computer refused inside the process.

To install offline by hand, copy the repository and the wheels folder and run the pip line this prints.
The wheels fit the system and the Python version they were downloaded with."""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "requirements-lock.txt"
GUARD = """
import ipaddress, runpy, sys
def refuse(event, args):
    if event == "socket.connect" and isinstance(args[1], tuple):
        host = str(args[1][0])
        try: local = ipaddress.ip_address(host.split("%")[0]).is_loopback
        except ValueError: local = host == "localhost"
        if not local: raise SystemExit(f"tried to reach {host}")
    if event == "socket.getaddrinfo" and str(args[0] or "") not in ("", "localhost", "127.0.0.1", "::1", "0.0.0.0"):
        raise SystemExit(f"tried to look up {args[0]}")
sys.addaudithook(refuse)
"""
APP = """
from streamlit.testing.v1 import AppTest
a = AppTest.from_file("app.py", default_timeout=90).run()
assert not a.exception, [e.message for e in a.exception]
print("app script: ok")
"""


def run(cmd, **kw):
    print("+", " ".join(str(c) if "\n" not in str(c) else "<script>" for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, cwd=ROOT, **kw)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--wheels", type=Path, required=True)
    ap.add_argument("--no-download", action="store_true")
    a = ap.parse_args()
    if not a.no_download:
        run([sys.executable, "-m", "pip", "download", "-q", "--disable-pip-version-check", "--only-binary", ":all:",
             "--require-hashes", "-r", LOCK, "-d", a.wheels.resolve()])
    with tempfile.TemporaryDirectory() as tmp:
        env_dir = Path(tmp) / "venv"
        venv.create(env_dir, with_pip=True)
        py = env_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        # no index, and a proxy that does not exist: nothing can come from the network
        env = {**os.environ, "ALIBI_LLM_BASE_URL": "http://127.0.0.1:9/v1", "PIP_CONFIG_FILE": os.devnull,
               **{k: "http://127.0.0.1:9" for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")}}
        run([py, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-index", "--find-links", a.wheels.resolve(),
             "--require-hashes", "-r", LOCK], env=env)
        shutil.copy2(ROOT / "case.rl", Path(tmp) / "case.rl")
        alibi = GUARD + "sys.argv = ['alibi'] + sys.argv[1:]\nrunpy.run_module('alibi', run_name='__main__')\n"
        quiet = {"env": env, "stdout": subprocess.DEVNULL}
        run([py, "-c", alibi, "check", "--case", Path(tmp) / "case.rl"], **quiet)
        run([py, "-c", alibi, "investigate", "--cases", ROOT / "demo_bank_formats", "--out", Path(tmp) / "bank.rl", "--require-structured"], **quiet)
        run([py, "-c", GUARD + APP], env=env)
    print("Offline install and run: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
