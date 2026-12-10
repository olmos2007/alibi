"""Actual Chromium smoke test against local synthetic demo; no external site."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "browser-artifacts"
URL = "http://127.0.0.1:8501"

def main():
    ARTIFACTS.mkdir(exist_ok=True)
    case = ROOT / "case.rl"
    before = hashlib.sha256(case.read_bytes()).hexdigest()
    env = dict(os.environ, ALIBI_LLM_BASE_URL="http://127.0.0.1:9/v1")
    with (ARTIFACTS / "streamlit.log").open("w", encoding="utf-8") as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", "app.py",
             "--server.headless=true", "--server.address=127.0.0.1",
             "--server.port=8501", "--browser.gatherUsageStats=false"],
            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            for _ in range(90):
                if server.poll() is not None:
                    raise RuntimeError("Streamlit exited before startup")
                try:
                    with urlopen(URL + "/_stcore/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    pass
                time.sleep(1)
            else:
                raise RuntimeError("Streamlit did not become ready")
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                page.set_default_timeout(45000)
                page.goto(URL)
                expect(page.get_by_role("heading", name="CONTRANEXIS | Guided investigation")).to_be_visible()
                expect(page.get_by_text("1/6 · Choose a case", exact=True)).to_be_visible()
                page.screenshot(path=str(ARTIFACTS / "desktop-tour.png"), full_page=True)
                page.get_by_role("button", name="Next", exact=True).click()
                expect(page.get_by_text("2/6 · Review a finding", exact=True)).to_be_visible()
                page.get_by_role("button", name="Back", exact=True).click()
                expect(page.get_by_text("1/6 · Choose a case", exact=True)).to_be_visible()
                page.get_by_role("button", name="Skip tour", exact=True).click()
                expect(page.get_by_role("heading", name="Quick tour")).to_have_count(0)
                page.get_by_role("button", name="Help / restart quick tour").click()
                expect(page.get_by_text("1/6 · Choose a case", exact=True)).to_be_visible()
                page.get_by_role("button", name="Skip tour", exact=True).click()
                page.get_by_text("Detailed", exact=True).click()
                expect(page.get_by_text("Stored rule facts and provenance (not an AI explanation)", exact=True)).to_be_visible()
                page.get_by_text("Verification Center", exact=True).click()
                page.get_by_role("button", name="Verify current case").click()
                expect(page.get_by_text("Current case integrity check passed.", exact=True)).to_be_visible()
                page.screenshot(path=str(ARTIFACTS / "desktop-verification.png"), full_page=True)
                page.get_by_text("Evidence Lab — compare two fresh cases", exact=True).click()
                page.get_by_role("button", name="Run both cases").click()
                expect(page.get_by_text("Closed loop", exact=True)).to_be_visible()
                expect(page.get_by_text("Open loop", exact=True)).to_be_visible()
                page.screenshot(path=str(ARTIFACTS / "desktop-lab.png"), full_page=True)
                expect(page.get_by_test_id("stException")).to_have_count(0)
                page.get_by_role("button", name="Open professional workspace").click()
                expect(page.get_by_role("tab", name="Graph", exact=True)).to_be_visible()
                expect(page.get_by_test_id("stException")).to_have_count(0)
                page.screenshot(path=str(ARTIFACTS / "desktop-professional.png"), full_page=True)
                mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
                mobile.set_default_timeout(45000)
                mobile.goto(URL)
                expect(mobile.get_by_role("heading", name="CONTRANEXIS | Guided investigation")).to_be_visible()
                expect(mobile.get_by_role("button", name="Skip tour")).to_be_visible()
                mobile.screenshot(path=str(ARTIFACTS / "mobile-tour.png"), full_page=True)
                mobile.get_by_role("button", name="Skip tour").click()
                expect(mobile.get_by_role("heading", name="Quick tour")).to_have_count(0)
                expect(mobile.get_by_test_id("stException")).to_have_count(0)
                mobile.screenshot(path=str(ARTIFACTS / "mobile-guided.png"), full_page=True)
                browser.close()
            assert hashlib.sha256(case.read_bytes()).hexdigest() == before
            print("Chromium desktop and narrow viewport smoke checks passed; bundled case unchanged.")
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()

if __name__ == "__main__":
    main()
