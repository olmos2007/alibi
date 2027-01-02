# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Files of a case are for their owner only, and a case can be locked with a password (D47).

A locked file is an ordinary `age` file (age-encryption.org/v1, a password with scrypt), so it can also be opened
without this program: `age -d -o case.rl case.rl.age`. A case is either open or locked, never both: `lock` removes the
open file after the locked one was read back and gave the same bytes, `unlock` the other way round."""
from __future__ import annotations

import os
import unicodedata
from pathlib import Path

LOCKED = ".age"
MIN_PASSWORD = 12


class Locked(RuntimeError):
    """The case is locked with a password, or a file could not be locked or opened."""


def locked_path(path: str | Path) -> Path:
    return Path(f"{path}{LOCKED}")


def is_locked(path: str | Path) -> bool:
    """Only the locked file is there."""
    return not Path(path).exists() and locked_path(path).exists()


def refuse_locked(path: str | Path) -> None:
    """Stop before a new, empty case is made where a locked one lies."""
    if is_locked(path):
        raise Locked(f"{path} is locked with a password. Open it first: python -m alibi unlock {path}")


def write_private(path: Path, data: bytes | str) -> None:
    """Write a file that only its owner can read. One that is there keeps the rights it has. (On Windows the rights
    come from the folder.)"""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600), "wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())


def _password(text: str) -> str:
    return unicodedata.normalize("NFC", text)       # 'й' typed as one letter or as two is one password


def check_new_password(text: str) -> None:
    if len(_password(text)) < MIN_PASSWORD or len(set(text)) < 4:
        raise Locked(f"The password needs at least {MIN_PASSWORD} characters, and not one character over and over. A short sentence is easy to remember.")


def _age():
    try:
        import pyrage
        from pyrage import passphrase
    except ImportError as e:
        raise Locked("Locking needs the package pyrage: python -m pip install -r requirements.txt") from e
    return passphrase, pyrage.DecryptError


def _put(path: Path, data: bytes, whole) -> None:
    """Write `data` at `path`, complete or not at all. `whole` reads the written file back and says if it is right."""
    part = path.with_name(path.name + ".part")
    try:
        part.unlink(missing_ok=True)
        write_private(part, data)
        if not whole(part.read_bytes()):
            raise Locked(f"{path} could not be written correctly. Nothing was removed.")
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)
    if os.name == "posix":                          # the new name is on the disk before the old file goes
        folder = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)


def _remove(path: Path, data: bytes, kept: Path) -> None:
    try:
        if path.read_bytes() != data:
            raise Locked(f"{path} was changed meanwhile and was left as it is. {kept} holds the state before the change.")
        path.unlink()
    except PermissionError as e:
        raise Locked(f"{kept} is ready, but {path} could not be removed: close the program that has it open and remove it yourself.") from e


def with_copy(path: str | Path) -> list[Path]:
    """The case and the copy that an import kept of it (case.backup.rl): the same case, so the same password."""
    path = Path(path)
    if path.suffix == LOCKED:
        path = path.with_suffix("")
    copy = path.with_name(f"{path.stem}.backup{path.suffix}")
    there = copy.exists() if path.exists() else is_locked(copy)
    return [path, copy] if path.suffix == ".rl" and there else [path]


def lock(paths: list[Path], password: str, *, keep: bool = False) -> list[Path]:
    """`path` -> `path`.age for each file. The open files are removed unless `keep`. All are checked before the first is locked."""
    check_new_password(password)
    for path in paths:
        if path.suffix == LOCKED or is_locked(path):
            raise Locked(f"{path} is locked already.")
        if not path.is_file():
            raise Locked(f"{path} not found.")
        if path.is_symlink():
            raise Locked(f"{path} is a link. Lock the file it points to: {path.resolve()}")
        if locked_path(path).exists():
            raise Locked(f"{locked_path(path)} exists already and may be another case: move it away or open it first. Nothing was changed.")
        if path.suffix == ".rl":
            _nobody_writes(path)
    passphrase, _ = _age()
    secret = _password(password)
    for path in paths:
        data = path.read_bytes()
        _put(locked_path(path), passphrase.encrypt(data, secret), lambda written, data=data: passphrase.decrypt(written, secret) == data)
        if not keep:
            _remove(path, data, locked_path(path))
    return [locked_path(path) for path in paths]


def unlock(paths: list[Path], password: str, *, keep: bool = False) -> list[Path]:
    """`path`.age -> `path` for each file (either name may be given). The locked files are removed unless `keep`."""
    paths = [p.with_suffix("") if p.suffix == LOCKED else p for p in map(Path, paths)]
    for path in paths:
        if not locked_path(path).is_file():
            raise Locked(f"{locked_path(path)} not found.")
        if path.exists():
            raise Locked(f"{path} exists already. Nothing was overwritten.")
    passphrase, wrong = _age()
    for path in paths:
        sealed = locked_path(path).read_bytes()
        try:
            data = passphrase.decrypt(sealed, _password(password))
        except wrong as e:
            raise Locked(f"{locked_path(path)} was not opened: the password is wrong, or the file was changed or cut off ({e}).") from e
        _put(path, data, lambda written, data=data: written == data)
        if not keep:
            _remove(locked_path(path), sealed, path)
    return paths


def _nobody_writes(path: Path) -> None:
    from . import graph
    import relate
    try:
        graph.connect(path, read_only=True).close()
    except relate.OperationalError as e:
        if "locked" in str(e):
            raise Locked(f"{path} is in use by another program (the app, an import). Close it first.") from e
