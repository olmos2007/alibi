"""The browser-demo builder checks the downloaded package and unpacks it safely."""
import base64
import hashlib
import io
import tarfile

import pytest

from scripts.build_web_demo import DemoHandler, check_integrity, unpack_package


def tarball(entries):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data, kind in entries:
            info = tarfile.TarInfo(name)
            if kind == "file":
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            else:
                info.type = tarfile.SYMTYPE
                info.linkname = data
                tar.addfile(info)
    return buf.getvalue()


def integrity(data):
    return "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()


def test_integrity_must_match():
    data = b"package bytes"
    check_integrity(data, integrity(data))
    with pytest.raises(ValueError, match="does not match"):
        check_integrity(data + b"!", integrity(data))
    with pytest.raises(ValueError, match="Unsupported"):
        check_integrity(data, "sha1-abc")


def test_unpacks_package_folder_only(tmp_path):
    data = tarball([("package/relate.js", b"export {}", "file"), ("package/relate_bg.wasm", b"\0asm", "file"),
                    ("package/snippets/a.js", b"x", "file"), ("other/ignored.txt", b"y", "file")])
    written = unpack_package(data, tmp_path / "relate")
    assert sorted(written) == ["relate.js", "relate_bg.wasm", "snippets/a.js"]
    assert (tmp_path / "relate" / "relate_bg.wasm").read_bytes() == b"\0asm"
    assert not (tmp_path / "relate" / "ignored.txt").exists()


@pytest.mark.parametrize("entry", [("package/../escape.js", b"x", "file"), ("package/link.js", "/etc/passwd", "link")])
def test_refuses_entries_that_leave_the_folder(tmp_path, entry):
    data = tarball([("package/relate.js", b"export {}", "file"), ("package/relate_bg.wasm", b"\0asm", "file"), entry])
    with pytest.raises(ValueError, match="Unsafe"):
        unpack_package(data, tmp_path / "relate")
    assert not (tmp_path / "escape.js").exists()


def test_requires_the_engine_files(tmp_path):
    with pytest.raises(ValueError, match="relate.js and relate_bg.wasm"):
        unpack_package(tarball([("package/README.md", b"x", "file")]), tmp_path / "relate")


def test_local_server_sends_module_and_wasm_types():
    # Windows registries can map .js to text/plain, and browsers then refuse module scripts.
    assert DemoHandler.extensions_map[".js"] == "text/javascript"
    assert DemoHandler.extensions_map[".wasm"] == "application/wasm"
