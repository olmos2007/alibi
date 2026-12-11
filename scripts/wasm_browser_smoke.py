"""Browser parity gate for all six native/WASM fixtures."""
import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright, expect

def main():
    root=Path(__file__).resolve().parents[1]
    out=root/"wasm-artifacts"
    out.mkdir(exist_ok=True)
    server=subprocess.Popen([sys.executable,"-m","http.server","8765","--bind","127.0.0.1","--directory",str(root/"web-demo")])
    try:
        for _ in range(30):
            try:
                with urlopen("http://127.0.0.1:8765/",timeout=1):
                    break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError("HTTP server unavailable")
        reports={}
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page(viewport={"width":1200,"height":850})
            page.set_default_timeout(30000)
            page.goto("http://127.0.0.1:8765/r4.html")
            expect(page.locator("#status")).to_have_text("Relate WASM ready")
            for amount in ("1000","5000","100000"):
                page.locator("#amount").select_option(amount)
                page.locator("#run").click()
                expect(page.locator("#status")).to_have_text("PASS — native/WASM agreement")
                result=json.loads(page.locator("#result").inner_text())
                assert result["closed"]["findings"]==1 and result["open"]["findings"]==0
                assert result["closed"]["agreement"] and result["open"]["agreement"]
                reports[amount]=result
                page.screenshot(path=str(out/f"wasm-{amount}.png"),full_page=True)
            page.goto("http://127.0.0.1:8765/full.html")
            expect(page.locator("#status")).to_have_text("Rule bridge ready")
            page.locator("#run").click()
            expect(page.locator("#status")).to_have_text("PASS — rule-query and R10 parity")
            full=json.loads(page.locator("#result").inner_text())
            assert full["passed"] and len(full["rules"])==11 and full["r10"]["agreement"]
            assert {r["rule"] for r in full["rules"]}=={f"R{i}" for i in range(1,10)}
            (out/"full-parity.json").write_text(json.dumps(full,indent=2),encoding="utf-8")
            print(json.dumps(full,indent=2))
            page.screenshot(path=str(out/"wasm-full-rules.png"),full_page=True)
            page.goto("http://127.0.0.1:8765/")
            page.wait_for_function("window.contranexis !== undefined")
            assert page.evaluate("window.contranexis.ready"), page.evaluate("window.contranexis.error")
            expect(page.locator("#status")).to_contain_text("Ready.")
            explorer=page.evaluate("window.contranexis.parityCheck()")
            assert explorer["passed"] and explorer["selections"]>=500, explorer
            assert page.locator("#findings li").count()==16
            expect(page.locator("#tree")).to_contain_text("exact Steiner tree")
            expect(page.locator("#tree")).to_contain_text("3/3 quotes found on their cited line")
            (out/"explorer-parity.json").write_text(json.dumps(explorer,indent=2),encoding="utf-8")
            print(json.dumps(explorer,indent=2))
            page.screenshot(path=str(out/"wasm-explorer.png"),full_page=True)
            browser.close()
        (out/"parity.json").write_text(json.dumps(reports,indent=2))
        print(json.dumps(reports,indent=2))
    finally:
        server.terminate()
        server.wait(timeout=10)

if __name__=="__main__":
    main()
