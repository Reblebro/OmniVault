"""OmniVault Desktop storage. Uses PyKeePass, not a local crypto implementation."""
import contextlib
import ctypes
import fcntl
import os
from pathlib import Path
import secrets
import stat
import string
import tempfile

from pykeepass import PyKeePass, create_database

NAME = "OmniVault.kdbx"
FLAGS = os.O_CLOEXEC | os.O_NOFOLLOW
SYMBOLS = "!@#$%^&*()-_=+[]{}:,.?"


def generate(length=32, symbols=True):
    if type(length) is not int or not 16 <= length <= 128:
        raise ValueError("Choose a length between 16 and 128.")
    groups = [string.ascii_lowercase, string.ascii_uppercase, string.digits]
    if symbols:
        groups.append(SYMBOLS)
    alphabet = "".join(groups)
    while True:
        result = "".join(secrets.choice(alphabet) for _ in range(length))
        if all(any(c in part for c in result) for part in groups):
            return result


def _check(st, directory=False):
    shape = stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1
    if not shape or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise PermissionError("Vault paths must be private, user-owned and not linked.")


def _create_without_replacement(directory, source, target):
    # Linux renameat2 with RENAME_NOREPLACE. Never leave a second hard link
    # if the process stops between publication and cleanup.
    libc = ctypes.CDLL(None, use_errno=True)
    fn = libc.renameat2
    fn.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    fn.restype = ctypes.c_int
    if fn(directory, os.fsencode(source), directory, os.fsencode(target), 1) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


class Vault:
    def __init__(self, directory):
        self.path = Path(directory)
        self.path.mkdir(mode=0o700, exist_ok=True)
        self.dfd = os.open(self.path, os.O_DIRECTORY | FLAGS)
        self.lockfd = None
        self.db = None
        self.phrase = None
        try:
            _check(os.fstat(self.dfd), directory=True)
            # Use the opened directory rather than resolving its pathname again.
            self.bound = Path(f"/proc/self/fd/{self.dfd}")
            self.lockfd = os.open(".lock", os.O_CREAT | os.O_RDWR | os.O_NONBLOCK | FLAGS,
                                  0o600, dir_fd=self.dfd)
            _check(os.fstat(self.lockfd))
            fcntl.flock(self.lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            self.close()
            raise

    def exists(self):
        try:
            s = os.stat(NAME, dir_fd=self.dfd, follow_symlinks=False)
        except FileNotFoundError:
            return False
        _check(s)
        return True

    def _open(self, name, phrase):
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NONBLOCK | FLAGS,
                               dir_fd=self.dfd), "rb") as f:
            _check(os.fstat(f.fileno()))
            db = PyKeePass(f, password=phrase)
        if db.version < (4, 0) or db.kdf_algorithm not in {"argon2", "argon2id"}:
            raise ValueError("OmniVault expects KDBX 4 with Argon2.")
        return db

    def unlock(self, phrase):
        db = self._open(NAME, phrase)
        self.db, self.phrase = db, phrase

    def create(self, phrase):
        if len(phrase) < 20 or len(phrase) > 512:
            raise ValueError("Use a unique master passphrase of 20–512 characters.")
        if self.exists():
            raise FileExistsError("Vault already exists.")
        self._write(phrase, create=True)
        self.unlock(phrase)

    def _write(self, phrase, create=False):
        fd, tmp = tempfile.mkstemp(prefix=".pending-", dir=self.bound)
        name = Path(tmp).name
        try:
            with os.fdopen(fd, "w+b") as f:
                if create:
                    create_database(f, password=phrase)
                else:
                    self.db.save(f)
                f.flush()
                os.fsync(f.fileno())
            self._open(name, phrase)
            if create:
                # Atomic creation, never overwrite any entry at the destination.
                _create_without_replacement(self.dfd, name, NAME)
            else:
                if not self.exists():
                    raise FileNotFoundError("Vault was moved.")
                os.replace(name, NAME, src_dir_fd=self.dfd, dst_dir_fd=self.dfd)
            os.fsync(self.dfd)
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(name, dir_fd=self.dfd)

    def entries(self):
        return list(self.db.entries) if self.db is not None else []

    def put(self, title, username, password, url="", entry=None):
        if self.db is None:
            raise RuntimeError("Vault is locked.")
        if (not title.strip() or not password or
            any(len(x) > lim for x, lim in ((title, 256), (username, 1024),
                                            (password, 4096), (url, 2048)))):
            raise ValueError("Enter a title and password within the field limits.")
        if entry is None:
            self.db.add_entry(self.db.root_group, title, username, password, url=url,
                              force_creation=True)
        else:
            if entry not in self.db.entries:
                raise ValueError("Select an entry from this vault.")
            entry.title, entry.username, entry.password, entry.url = title, username, password, url
        try:
            self._write(self.phrase)
        except BaseException:
            # The write may already have reached rename. Never retry silently or
            # keep a mutated in-memory database after an uncertain disk outcome.
            self.lock()
            raise

    def lock(self):
        self.db = None
        self.phrase = None

    def close(self):
        self.lock()
        if self.lockfd is not None:
            os.close(self.lockfd)
            self.lockfd = None
        if self.dfd is not None:
            os.close(self.dfd)
            self.dfd = None
