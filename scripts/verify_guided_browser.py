"""Real Chromium verification of the pinned Guided/Professional UI.
Run from the product checkout. Use synthetic demo data only.
"""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from playwright.sync_api import sync_playwright, expect

PIN="8e22049dc036614b99be81d21f918078b3342b53"
assert subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==PIN
out=Path(sys.argv[1]).resolve()
out.mkdir(parents=True,exist_ok=True)
original=hashlib.sha256(Path("case.rl").read_bytes()).hexdigest()
log=open(out/"streamlit.log","w",encoding="utf-8")
server=subprocess.Popen([sys.executable,"-m","streamlit","run","app.py",
    "--server.address=127.0.0.1","--server.port=8501","--server.headless=true",
    "--browser.gatherUsageStats=false"],stdout=log,stderr=subprocess.STDOUT,
    env={**os.environ,"ALIBI_LLM_BASE_URL":"http://127.0.0.1:9/v1"})
results=[]
errors=[]
def healthy(page):
    expect(page.locator('[data-testid="stException"]')).to_have_count(0)
def shot(page,name):
    healthy(page)
    page.screenshot(path=str(out/(name+".png")),full_page=True,animations="disabled",timeout=30000)
def metrics(page,n):
    # Streamlit may briefly retain old elements while a rerun replaces the view.
    # Select the metric by its exact label, then require exactly one and its exact value.
    metric=page.locator('[data-testid="stMetric"]').filter(
        has=page.locator('[data-testid="stMetricLabel"]').get_by_text("Findings",exact=True))
    expect(metric).to_have_count(1,timeout=60000)
    expect(metric.locator('[data-testid="stMetricValue"]')).to_have_text(str(n),timeout=60000)
def no_page_overflow(page):
    return page.evaluate("({width:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth})")

try:
    for _ in range(100):
        if server.poll() is not None:
            raise RuntimeError("Streamlit exited")
        try:
            with urllib.request.urlopen("http://127.0.0.1:8501/_stcore/health",timeout=1) as response:
                if response.status==200:break
        except OSError:time.sleep(.3)
    else:raise RuntimeError("Streamlit startup timeout")
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1,accept_downloads=True)
        page.set_default_timeout(45000)
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.goto("http://127.0.0.1:8501/")
        expect(page.get_by_role("heading",name="ALIBI | Guided investigation",exact=True)).to_be_visible(timeout=60000)
        metrics(page,16)
        expect(page.get_by_text("See original evidence",exact=True)).to_be_visible()
        expect(page.get_by_text("Source:",exact=False).first).to_be_visible()
        expect(page.get_by_role("tab")).to_have_count(0)
        shot(page,"01-guided-desktop")
        results.append({"check":"guided default and sources","passed":True})
        page.get_by_role("button",name="Open professional workspace",exact=True).click()
        expect(page.get_by_role("tab",name="Graph",exact=True)).to_be_visible(timeout=60000)
        expect(page.get_by_role("tab")).to_have_count(6)
        metrics(page,16)
        expect(page.get_by_role("heading",name="ALIBI | Guided investigation",exact=True)).to_have_count(0,timeout=60000)
        shot(page,"02-professional-findings")
        page.get_by_role("tab",name="Graph",exact=True).click()
        # pyvis layout finishes asynchronously; wait for the graph canvas, not arbitrary sleeps.
        panel=page.get_by_role("tabpanel",name="Graph",exact=True)
        expect(panel).to_be_visible(timeout=60000)
        expect(panel.locator("iframe").first).to_be_visible(timeout=60000)
        expect(panel.frame_locator("iframe").first.locator("canvas").first).to_be_visible(timeout=60000)
        shot(page,"03-professional-graph")
        results.append({"check":"professional six tabs and same bundled findings","passed":True})
        page.locator('[data-testid="stSidebar"]').get_by_text("Guided",exact=True).click()
        expect(page.get_by_role("heading",name="ALIBI | Guided investigation",exact=True)).to_be_visible(timeout=60000)
        # The challenge expander may retain a closed state after switching modes.
        challenge=page.get_by_text("Judge challenge — live, no AI",exact=True)
        build=page.get_by_role("button",name="Build and inspect fresh case",exact=True)
        if not build.is_visible():challenge.click()
        build.click()
        metrics(page,1)
        expect(page.get_by_text("Current case:",exact=False).first).to_be_visible()
        expect(page.get_by_text("Source:",exact=False).first).to_be_visible()
        shot(page,"04-guided-fresh-case")
        report=page.get_by_text("Export evidence report",exact=True)
        prepare=page.get_by_role("button",name="Prepare evidence report",exact=True)
        if not prepare.is_visible():report.click()
        prepare.click()
        download=page.get_by_role("button",name="Download JSON evidence report",exact=True)
        expect(download).to_be_visible(timeout=60000)
        with page.expect_download() as pending:
            download.click()
        pending.value.save_as(str(out/"evidence.json"))
        evidence=json.loads((out/"evidence.json").read_text(encoding="utf-8"))
        assert evidence["integrity"]["ok"] and len(evidence["findings"])==1
        assert evidence["findings"][0]["rule"]=="R4"
        page.get_by_role("button",name="Open professional workspace",exact=True).click()
        expect(page.get_by_role("tab",name="Graph",exact=True)).to_be_visible(timeout=60000)
        metrics(page,1)
        page.locator('[data-testid="stSidebar"]').get_by_text("Guided",exact=True).click()
        expect(page.get_by_role("heading",name="ALIBI | Guided investigation",exact=True)).to_be_visible()
        metrics(page,1)
        results.append({"check":"fresh case, report download, mode switch preserves finding","passed":True})
        if not build.is_visible():challenge.click()
        page.get_by_text("Close the money loop",exact=True).click()
        build.click()
        expect(page.get_by_text("No stored findings in this case.",exact=False).first).to_be_visible(timeout=60000)
        metrics(page,0)
        shot(page,"05-guided-open-loop")
        results.append({"check":"open-loop negative control","passed":True})
        mobile=browser.new_page(viewport={"width":390,"height":844},device_scale_factor=1,is_mobile=True,has_touch=True)
        mobile.goto("http://127.0.0.1:8501/")
        expect(mobile.get_by_role("heading",name="ALIBI | Guided investigation",exact=True)).to_be_visible(timeout=60000)
        metrics(mobile,16)
        shot(mobile,"06-guided-mobile")
        dimensions=no_page_overflow(mobile)
        assert dimensions["scroll"]<=dimensions["width"]+2,dimensions
        results.append({"check":"390px Guided viewport no document overflow","passed":True,"dimensions":dimensions})
        browser.close()
    assert hashlib.sha256(Path("case.rl").read_bytes()).hexdigest()==original
    results.append({"check":"bundled case unchanged","passed":True})
    print(json.dumps({"status":"passed","commit":PIN,"checks":results,"page_errors":errors},indent=2))
    (out/"browser-result.json").write_text(json.dumps({"status":"passed","commit":PIN,"checks":results,"page_errors":errors},indent=2),encoding="utf-8")
finally:
    server.terminate()
    try:server.wait(timeout=10)
    except subprocess.TimeoutExpired:server.kill()
    log.close()
