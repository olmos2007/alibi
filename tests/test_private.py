# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""A case locked with a password, and files only their owner can read (D47)."""
import base64
import os
import shutil
from pathlib import Path

import pytest

from alibi import cli, graph, private
from alibi.extract import save_raw_cache
from alibi.investigate import investigate
from alibi.pipeline import backup_case, build
from alibi.private import Locked, lock, unlock, with_copy

ROOT = Path(__file__).resolve().parent.parent
PASSWORD = "кошка гуляет ночью"
# made by another program, `age -p` 1.3.2, with this password
BY_AGE = ("YWdlLWVuY3J5cHRpb24ub3JnL3YxCi0+IHNjcnlwdCBPT1JCREI5dk9RblVTQnduZlFOVlZRIDE4CmgxbEZtZWFGNWVIQjFEK0Z5RWpibHdNS2Fna1oycGNQa3o5"
          "YlE5RGp2YjQKLS0tIHdkR2ZmOUNEZnVacVVxUXpxaVdubWMvNTlhVzVWWVR1MUc1ZkYwbHEvc0EKhQ+tB11gU3/BywHwaEQd7Qfx5PVuBJJQDYwaFxvuG3dA0lRv"
          "IGFbve5AeVNmqfU3Aur4zsJCdHs=")
owner_only = pytest.mark.skipif(os.name != "posix", reason="on Windows the rights come from the folder")


def mode(path):
    return os.stat(path).st_mode & 0o777


def test_a_case_is_locked_and_opened_again(tmp_path):
    case = tmp_path / "case.rl"
    shutil.copy(ROOT / "case.rl", case)
    whole = case.read_bytes()
    assert lock([case], PASSWORD) == [tmp_path / "case.rl.age"]
    sealed = (tmp_path / "case.rl.age").read_bytes()
    assert [p.name for p in tmp_path.iterdir()] == ["case.rl.age"] and b"Rustam" in whole and b"Rustam" not in sealed
    assert unlock([tmp_path / "case.rl.age"], PASSWORD) == [case]
    assert [p.name for p in tmp_path.iterdir()] == ["case.rl"] and case.read_bytes() == whole
    if os.name == "posix":
        assert mode(case) == 0o600


@pytest.fixture
def note(tmp_path):
    (tmp_path / "note.txt.age").write_bytes(base64.b64decode(BY_AGE))
    return tmp_path / "note.txt"


def test_a_file_locked_by_the_age_tool_is_opened(note):
    assert unlock([note], PASSWORD, keep=True) == [note]
    assert note.read_text(encoding="utf-8") == "A locked note: кейс\n" and private.locked_path(note).exists()


@pytest.mark.parametrize("what", ["wrong password", "one byte changed", "cut off", "another file"])
def test_what_does_not_open_leaves_everything_as_it_was(note, what):
    there, password = private.locked_path(note), PASSWORD
    sealed = there.read_bytes()
    if what == "wrong password":
        password = PASSWORD + "."
    else:
        there.write_bytes({"one byte changed": sealed[:-5] + bytes([sealed[-5] ^ 1]) + sealed[-4:], "cut off": sealed[:-9], "another file": b"hello"}[what])
    before = there.read_bytes()
    with pytest.raises(Locked, match="the password is wrong, or the file was changed or cut off"):
        unlock([note], password)
    assert [p.name for p in note.parent.iterdir()] == ["note.txt.age"] and there.read_bytes() == before


class Quick:
    """In the place of the slow cipher (a password check takes seconds on purpose) where only the files are tested."""
    class Wrong(Exception):
        pass

    @staticmethod
    def encrypt(data, password):
        return password.encode() + b"\0" + data[::-1]

    @classmethod
    def decrypt(cls, sealed, password):
        head, _, data = sealed.partition(b"\0")
        if head != password.encode():
            raise cls.Wrong("no")
        return data[::-1]


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(private, "_age", lambda: (Quick, Quick.Wrong))


@pytest.fixture
def case(tmp_path, quick):
    shutil.copy(ROOT / "case.rl", tmp_path / "case.rl")
    return tmp_path / "case.rl"


def names(folder):
    return sorted(p.name for p in folder.iterdir())


def test_the_copy_an_import_kept_is_locked_and_opened_with_its_case(case):
    backup_case(case)
    lock(with_copy(case), PASSWORD)
    assert names(case.parent) == ["case.backup.rl.age", "case.rl.age"]
    unlock(with_copy(case), PASSWORD)
    assert names(case.parent) == ["case.backup.rl", "case.rl"]
    lock(with_copy(case), PASSWORD)             # and again: nothing of the first time is in the way
    assert names(case.parent) == ["case.backup.rl.age", "case.rl.age"]


def test_no_new_case_is_made_over_a_locked_one(case):
    lock([case], PASSWORD)
    for run in (lambda: graph.connect(case), lambda: graph.connect(case, read_only=True),
                lambda: build(ROOT / "demo_bank_formats", case, source="code", log=lambda *a: None),
                lambda: investigate(ROOT / "demo_bank_formats", case, log=lambda *a: None)):
        with pytest.raises(Locked, match="locked with a password. Open it first"):
            run()
    assert names(case.parent) == ["case.rl.age"]


def test_nothing_is_overwritten(case):
    lock([case], PASSWORD, keep=True)
    for run in (lambda: lock([case], PASSWORD), lambda: unlock([case], PASSWORD)):
        with pytest.raises(Locked, match="exists already"):
            run()
    assert names(case.parent) == ["case.rl", "case.rl.age"]


def test_a_case_that_changes_while_it_is_locked_is_not_removed(case, monkeypatch):
    put = private._put

    def and_meanwhile(path, data, whole):
        put(path, data, whole)
        case.write_bytes(case.read_bytes() + b"more")
    monkeypatch.setattr(private, "_put", and_meanwhile)
    with pytest.raises(Locked, match="changed meanwhile and was left as it is"):
        lock([case], PASSWORD)
    assert case.read_bytes().endswith(b"more")


def test_a_locked_file_that_does_not_open_again_removes_nothing(case, monkeypatch):
    monkeypatch.setattr(Quick, "encrypt", staticmethod(lambda data, password: password.encode() + b"\0" + data[1:]))
    with pytest.raises(Locked, match="could not be written correctly"):
        lock([case], PASSWORD)
    assert names(case.parent) == ["case.rl"]


def test_a_case_in_use_is_not_locked(case):
    db = graph.connect(case)
    try:
        with pytest.raises(Locked, match="in use by another program"):
            lock([case], PASSWORD)
    finally:
        db.close()
    assert names(case.parent) == ["case.rl"]


@pytest.mark.skipif(os.name != "posix", reason="links need rights on Windows")
def test_a_link_is_not_taken_for_the_file(case):
    link = case.with_name("link.rl")
    link.symlink_to(case)
    with pytest.raises(Locked, match="is a link"):
        lock([link], PASSWORD)


@pytest.mark.parametrize("password", ["", "short", "aaaaaaaaaaaaaaaa"])
def test_a_weak_password_is_refused(case, password):
    with pytest.raises(Locked, match="at least 12 characters"):
        lock([case], password)
    assert names(case.parent) == ["case.rl"]


def test_one_letter_typed_in_two_ways_is_one_password(case):
    lock([case], "ночной кий, зной")
    unlock([case], "ночной кий, зной".replace("й", "и\u0306"))
    assert names(case.parent) == ["case.rl"]


def test_the_commands(case, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("word").write_text(f"{PASSWORD}\n", encoding="utf-8")
    cli.main(["lock", "case.rl", "--password-file", "word"])
    assert "case.rl.age is locked; case.rl was removed." in (said := capsys.readouterr().out) and "without it nobody can open the file" in said
    with pytest.raises(SystemExit, match="Open it first: python -m alibi unlock case.rl"):
        cli.main(["check", "--case", "case.rl"])
    cli.main(["unlock", "case.rl", "--password-file", "word"])
    assert "case.rl is open." in capsys.readouterr().out and Path("case.rl").exists()
    answers = iter([PASSWORD, "something else"])
    monkeypatch.setattr("getpass.getpass", lambda prompt: next(answers))
    with pytest.raises(SystemExit, match="The two passwords are different"):
        cli.main(["lock", "case.rl"])
    assert Path("case.rl").exists()


def test_the_app_locks_a_case_and_opens_it(case):
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    app.radio(key="workspace_mode").set_value("Professional").run()
    app.text_input(key="case_file_input").set_value(str(case)).run()
    assert not app.exception and app.tabs

    def press(label):
        next(b for b in app.button if b.label == label).click()
        app.run()
        assert not app.exception
    app.text_input(key="lock_password").set_value(PASSWORD)
    app.text_input(key="lock_password_again").set_value("another one, longer")
    press("Lock this case")
    assert any("different" in e.value for e in app.error) and case.exists()
    app.text_input(key="lock_password").set_value(PASSWORD)
    app.text_input(key="lock_password_again").set_value(PASSWORD)
    press("Lock this case")
    assert names(case.parent) == ["case.rl.age"] and app.title[0].value == "This case is locked" and not app.tabs
    app.text_input(key="unlock_password").set_value("not this one")
    press("Open the case")
    assert any("the password is wrong" in e.value for e in app.error) and not case.exists()
    app.text_input(key="unlock_password").set_value(PASSWORD)
    press("Open the case")
    assert names(case.parent) == ["case.rl"] and app.tabs


@owner_only
def test_files_of_a_case_are_made_for_their_owner(tmp_path):
    case = tmp_path / "case.rl"
    build(ROOT / "demo_bank_formats", case, source="code", log=lambda *a: None)
    save_raw_cache(tmp_path / "cache", "doc", {"events": []})
    assert mode(case) == mode(tmp_path / "cache" / "doc.json") == mode(backup_case(case)) == 0o600
    case.chmod(0o640)                           # shared on purpose: it stays so
    build(ROOT / "demo_bank_formats", case, source="code", log=lambda *a: None)
    assert mode(case) == mode(backup_case(case)) == 0o640
