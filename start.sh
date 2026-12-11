#!/usr/bin/env bash
# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
#
# One-command launcher for Linux and macOS (also Git Bash on Windows). From the repository root:
#
#   bash start.sh                     set up if needed, check, start the app
#   bash start.sh --check-only        set up if needed and check, no server
#   bash start.sh --port 8502 --no-browser
#
# Steps: pick Python 3.12, 3.14 or 3.13; create .venv if it is missing; run
# "pip install -r requirements.txt" only when requirements.txt changed since the last install
# (or with --reinstall); run "python -m alibi check"; start Streamlit and open the browser.
# The same steps by hand are in README.md, "Quick start".
set -euo pipefail
cd "$(dirname "$0")"

CHECK_ONLY=0
OPEN_BROWSER=1
REINSTALL=0
PORT=8501
while [ $# -gt 0 ]; do
  case "$1" in
    --check-only) CHECK_ONLY=1 ;;
    --no-browser) OPEN_BROWSER=0 ;;
    --reinstall) REINSTALL=1 ;;
    --port) [ $# -ge 2 ] || { echo "--port needs a number" >&2; exit 2; }; PORT="$2"; shift ;;
    -h|--help) sed -n '5,14p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (try --help)" >&2; exit 2 ;;
  esac
  shift
done
case "$PORT" in ''|*[!0-9]*) echo "--port needs a number" >&2; exit 2 ;; esac

SUPPORTED='import sys; sys.exit(0 if (3, 12) <= sys.version_info[:2] <= (3, 14) else 1)'
STAMP=.venv/alibi-requirements.sha256

fail() { echo "$*" >&2; exit 1; }

venv_python() {
  if [ -x .venv/bin/python ]; then echo .venv/bin/python
  elif [ -f .venv/Scripts/python.exe ]; then echo .venv/Scripts/python.exe   # Git Bash on Windows
  else return 1
  fi
}

find_python() {
  local c v
  for c in python3.12 python3.14 python3.13 python3 python; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c "$SUPPORTED" >/dev/null 2>&1; then PY=("$c"); return 0; fi
  done
  if command -v py >/dev/null 2>&1; then   # the Python launcher, in Git Bash on Windows
    for v in 3.12 3.14 3.13; do
      if py "-$v" -c "$SUPPORTED" >/dev/null 2>&1; then PY=(py "-$v"); return 0; fi
    done
  fi
  return 1
}

echo "CONTRANEXIS (formerly ALIBI) launcher"

# 1. Python environment
if VPY=$(venv_python); then
  "$VPY" -c "$SUPPORTED" >/dev/null 2>&1 \
    || fail ".venv was made with a Python version this project does not support. Delete the .venv folder and run this again."
  echo "[1/4] Using the existing .venv"
else
  find_python \
    || fail "Python 3.12, 3.13 or 3.14 was not found. Install Python 3.12 or 3.14 (https://www.python.org/downloads/) and run this again."
  VERSION=$("${PY[@]}" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])')
  echo "[1/4] Creating .venv with Python $VERSION (${PY[*]})"
  case "$VERSION" in
    3.13.*) echo "      Note: the automated tests run on Python 3.12 and 3.14; 3.13 is expected to work but is not tested." ;;
  esac
  HAD_VENV_FOLDER=0
  [ -d .venv ] && HAD_VENV_FOLDER=1
  if ! "${PY[@]}" -m venv .venv || ! VPY=$(venv_python); then
    if [ "$HAD_VENV_FOLDER" = 0 ]; then rm -rf .venv; fi
    fail "Could not create .venv (see the message above). On Debian or Ubuntu, install the python3-venv package for your Python version first."
  fi
fi

# 2. Packages, only when requirements.txt changed since the last successful install
WANT=$("$VPY" -c 'import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' requirements.txt)
HAVE=""
if [ -f "$STAMP" ]; then HAVE=$(tr -d '[:space:]' < "$STAMP"); fi
if [ "$REINSTALL" = 1 ] || [ "$WANT" != "$HAVE" ]; then
  echo "[2/4] Installing packages from requirements.txt (the first run downloads about 120 MB)"
  "$VPY" -m pip install --disable-pip-version-check -r requirements.txt \
    || fail "pip install failed (see the message above). Check the internet connection and run this again."
  echo "$WANT" > "$STAMP"
else
  echo "[2/4] Packages already installed for this requirements.txt (pip skipped; --reinstall forces it)"
fi

# 3. Integrity check of the bundled case
echo "[3/4] Checking the bundled case: python -m alibi check"
"$VPY" -m alibi check \
  || fail "The check failed (see the lines above). If a package is missing, run again with --reinstall."
if [ "$CHECK_ONLY" = 1 ]; then
  echo "Check-only run finished: the app is ready to start."
  exit 0
fi

# 4. The app (Streamlit listens on 127.0.0.1 only, see .streamlit/config.toml)
URL="http://127.0.0.1:$PORT"
echo "[4/4] Starting the app at $URL (stop it with Ctrl+C)"
if [ "$OPEN_BROWSER" = 1 ]; then
  # Opens the browser once the server answers, so the page never shows "connection refused".
  "$VPY" -c '
import sys, time, urllib.request, webbrowser
url = sys.argv[1]
for _ in range(240):
    try:
        urllib.request.urlopen(url + "/_stcore/health", timeout=2)
    except Exception:
        time.sleep(0.5)
        continue
    webbrowser.open(url)
    break
' "$URL" >/dev/null 2>&1 &
  OPENER=$!
  trap 'kill "$OPENER" 2>/dev/null || true' EXIT
fi
"$VPY" -m streamlit run app.py --server.port "$PORT"
