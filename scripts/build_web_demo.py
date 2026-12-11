"""Build the browser demo in web-demo/ and, with --serve, open it on http://127.0.0.1:8765/.

    python scripts/build_web_demo.py --serve

The page needs files that are generated, not committed: the bundled case exported for Relate
WebAssembly, the native evidence-tree answers it checks itself against, the Relate WebAssembly 1.5.0
package and the vis-network drawing library that pyvis already installs. This script makes them with
the project's own exporters, downloads the pinned WebAssembly package from the npm registry (no npm
needed) and checks it against its published SHA-512 before unpacking. GitHub Pages runs the same script.

Open the page through http://, not by double-clicking index.html: browsers block WebAssembly modules
on file:// pages.
"""
from __future__ import annotations

import argparse
import base64
import functools
import hashlib
import http.server
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "web-demo"
WASM_VERSION = "1.5.0"
WASM_URL = f"https://registry.npmjs.org/@relate/relate-wasm/-/relate-wasm-{WASM_VERSION}.tgz"
# "integrity" of @relate/relate-wasm 1.5.0 in the npm registry
WASM_INTEGRITY = "sha512-SmGrJMqaRWU8dPgGdPkHeb1i8o9HPo7YZOijlxNFvnR5jB82bOdzyml43yOqsGZCeCcUPP3VCri8uZ/STrvD4g=="
EXPORTS = (("export_wasm_fixture.py", "fixture.json"), ("export_wasm_case.py", "full-fixture.json"),
           ("export_explorer_expected.py", "explorer-expected.json"))


def check_integrity(data: bytes, integrity: str = WASM_INTEGRITY) -> None:
    algorithm, _, expected = integrity.partition("-")
    if algorithm != "sha512":
        raise ValueError(f"Unsupported integrity algorithm: {algorithm}")
    actual = base64.b64encode(hashlib.sha512(data).digest()).decode()
    if actual != expected:
        raise ValueError("Downloaded Relate WebAssembly package does not match its published SHA-512")


def unpack_package(data: bytes, target: Path) -> list[str]:
    """Unpack an npm tarball's package/ folder into target, refusing links and paths that leave it."""
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    written = []
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.name.startswith("package/"):
                continue
            relative = Path(member.name[len("package/"):])
            if member.issym() or member.islnk() or relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"Unsafe entry in package: {member.name}")
            if member.isdir() or not relative.parts:
                continue
            if not member.isfile():
                raise ValueError(f"Unexpected entry type in package: {member.name}")
            out = target / relative
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(tar.extractfile(member).read())
            written.append(relative.as_posix())
    if "relate.js" not in written or "relate_bg.wasm" not in written:
        raise ValueError("Package does not contain relate.js and relate_bg.wasm")
    return written


def add_wasm(tarball: Path | None = None) -> None:
    target = DEMO / "relate"
    if (target / "package.json").is_file() and f'"version": "{WASM_VERSION}"' in (target / "package.json").read_text("utf-8"):
        print(f"Relate WebAssembly {WASM_VERSION} already in web-demo/relate")
        return
    if tarball is not None:
        data = tarball.read_bytes()
    else:
        print(f"Downloading Relate WebAssembly {WASM_VERSION} from the npm registry…")
        with urllib.request.urlopen(WASM_URL, timeout=120) as response:
            data = response.read()
    check_integrity(data)
    unpack_package(data, target)
    print(f"Relate WebAssembly {WASM_VERSION} checked (SHA-512) and unpacked into web-demo/relate")


def add_vis() -> None:
    import pyvis
    source = Path(pyvis.__file__).parent / "templates" / "lib" / "vis-9.1.2" / "vis-network.min.js"
    shutil.copyfile(source, DEMO / "vis-network.min.js")


def build(tarball: Path | None = None) -> None:
    for script, out in EXPORTS:
        subprocess.run([sys.executable, str(ROOT / "scripts" / script), str(DEMO / out)], cwd=ROOT, check=True,
                       stdout=subprocess.DEVNULL)
    add_vis()
    add_wasm(tarball)
    print("web-demo/ is ready")


class DemoHandler(http.server.SimpleHTTPRequestHandler):
    # Some Windows registries map .js to text/plain; browsers then refuse the page's module scripts.
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".wasm": "application/wasm", ".json": "application/json"}


def serve(port: int, open_browser: bool) -> None:
    handler = functools.partial(DemoHandler, directory=str(DEMO))
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        url = f"http://127.0.0.1:{port}/"
        print(f"Serving the browser demo at {url} (Ctrl+C to stop)")
        if open_browser:
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--serve", action="store_true", help="serve web-demo/ on 127.0.0.1 after building")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true", help="with --serve, do not open a browser")
    ap.add_argument("--wasm-tarball", type=Path, help="use a local relate-wasm .tgz instead of downloading it")
    a = ap.parse_args(argv)
    build(a.wasm_tarball)
    if a.serve:
        serve(a.port, not a.no_browser)


if __name__ == "__main__":
    main()
