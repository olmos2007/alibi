# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""The one-command launchers (start.ps1, start.sh) and the README commands that call them.

CI runs both launchers end to end with the check-only flag (submission-check.yml, job "launcher");
these tests keep the scripts, the README and the tested Python versions in step."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PS1 = ROOT / "start.ps1"
SH = ROOT / "start.sh"


def text(path):
    return path.read_text(encoding="utf-8")


def test_launchers_are_plain_ascii():
    # Windows PowerShell 5.1 reads a script without a byte-order mark in the ANSI code page:
    # a dash or a quote mark outside ASCII would be garbled and could break the script.
    for path in (PS1, SH):
        assert path.read_bytes().isascii(), path.name


def test_start_sh_keeps_lf_line_endings():
    assert b"\r" not in SH.read_bytes()            # bash stops at the first CRLF line
    assert text(SH).startswith("#!/usr/bin/env bash\n")
    assert "*.sh text eol=lf" in text(ROOT / ".gitattributes").splitlines()


@pytest.mark.parametrize("path", [PS1, SH], ids=lambda p: p.name)
def test_launcher_runs_the_documented_steps_on_files_that_exist(path):
    src = text(path)
    for step in ("-m venv .venv", "-m pip install --disable-pip-version-check -r requirements.txt",
                 "-m alibi check", "-m streamlit run app.py", "alibi-requirements.sha256", "/_stcore/health"):
        assert step in src, (path.name, step)
    for name in ("requirements.txt", "app.py", "alibi/__main__.py", ".streamlit/config.toml"):
        assert (ROOT / name).is_file(), name
    assert ".venv/" in text(ROOT / ".gitignore").splitlines()   # the install stamp lives in an ignored folder


def test_launchers_accept_the_python_versions_ci_tests():
    matrix = re.search(r"python: \[([^\]]+)\]", text(ROOT / ".github" / "workflows" / "tests.yml")).group(1)
    tested = re.findall(r'"(3\.\d+)"', matrix)
    assert tested, matrix
    for path in (PS1, SH):
        src = text(path)
        assert "(3, 12) <= sys.version_info[:2] <= (3, 14)" in src, path.name
        for version in tested:
            assert (3, 12) <= tuple(map(int, version.split("."))) <= (3, 14), version
            assert version in src, (path.name, version)


def test_both_launchers_have_a_check_only_mode():
    assert "[switch]$CheckOnly" in text(PS1)
    assert "--check-only) CHECK_ONLY=1" in text(SH)


def test_readme_try_it_block_and_quick_start_use_the_launchers():
    readme = text(ROOT / "README.md")
    top = readme.split("### How it uses Relate", 1)[0]
    assert "### Try it in one command" in top
    assert ("git clone --depth 1 --branch main https://github.com/olmos2007/alibi.git && cd alibi && bash start.sh"
            in top)
    assert ("git clone --depth 1 --branch main https://github.com/olmos2007/alibi.git; cd alibi; "
            "powershell -ExecutionPolicy Bypass -File .\\start.ps1") in top
    assert "https://youtu.be/MwMiBYas6pk" in top
    quick = readme.split("\n## Quick start", 1)[1].split("\n### Verify the submission", 1)[0]
    assert "bash start.sh" in quick and ".\\start.ps1" in quick
    assert "py -3.14" in quick                     # the Windows steps no longer require 3.12 exactly


@pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None,
                    reason="bash checks run on Linux and macOS (on Windows, 'bash' may be WSL)")
def test_start_sh_parses_and_rejects_unknown_options_before_doing_anything():
    subprocess.run(["bash", "-n", str(SH)], check=True)
    bad = subprocess.run(["bash", str(SH), "--no-such-option"], capture_output=True, text=True)
    assert bad.returncode == 2 and "Unknown option" in bad.stderr


def _powershell():
    return shutil.which("powershell") or shutil.which("pwsh")


@pytest.mark.skipif(_powershell() is None, reason="needs Windows PowerShell or PowerShell 7")
def test_start_ps1_parses():
    path = str(PS1).replace("'", "''")
    script = ("$t = $null; $e = $null; "
              f"[void][System.Management.Automation.Language.Parser]::ParseFile('{path}', [ref]$t, [ref]$e); "
              "if ($e.Count) { $e | ForEach-Object { $_.ToString() }; exit 1 }")
    run = subprocess.run([_powershell(), "-NoProfile", "-NonInteractive", "-Command", script],
                         capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stdout + run.stderr
