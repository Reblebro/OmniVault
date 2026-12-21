"""OmniVault Desktop storage. Uses PyKeePass, not a local crypto implementation."""
import contextlib
import ctypes
from datetime import datetime, timezone
import fcntl
import os
from pathlib import Path
import secrets
import re
import stat
import string
import tempfile

from pykeepass import PyKeePass, create_database
from nordpass import InvalidImport, Row, plan, read_import

NAME = "OmniVault.kdbx"
RECOVERED = "OmniVault-Recovered.kdbx"
BACKUP_PATTERN = re.compile(r"OmniVault-Backup-[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}\.kdbx")
MAX_FILE_SIZE = 32 * 1024 * 1024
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


def _identity(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


class Vault:
    def __init__(self, directory, recovered=False):
        self.name = RECOVERED if recovered else NAME
        self.path = Path(directory)
        self.path.mkdir(mode=0o700, exist_ok=True)
        self.dfd = os.open(self.path, os.O_DIRECTORY | FLAGS)
        self.lockfd = None
        self.db = None
        self.phrase = None
        self.original = None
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
            s = os.stat(self.name, dir_fd=self.dfd, follow_symlinks=False)
        except FileNotFoundError:
            return False
        _check(s)
        return True

    def _open(self, name, phrase, record_identity=False):
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NONBLOCK | FLAGS,
                               dir_fd=self.dfd), "rb") as f:
            st = os.fstat(f.fileno())
            _check(st)
            if not 0 < st.st_size <= MAX_FILE_SIZE:
                raise ValueError("Unexpected vault file size.")
            db = PyKeePass(f, password=phrase)
            if _identity(st) != _identity(os.fstat(f.fileno())):
                raise OSError("Vault changed while it was opening.")
        if db.version < (4, 0) or db.kdf_algorithm not in {"argon2", "argon2id"}:
            raise ValueError("OmniVault expects KDBX 4 with Argon2.")
        return (db, _identity(st)) if record_identity else db

    def _assert_unchanged(self):
        s = os.stat(self.name, dir_fd=self.dfd, follow_symlinks=False)
        _check(s)
        if _identity(s) != self.original:
            raise OSError("Vault changed outside OmniVault. Reopen it before editing.")

    def unlock(self, phrase):
        self.lock()
        db, original = self._open(self.name, phrase, record_identity=True)
        self.db, self.phrase, self.original = db, phrase, original

    def create(self, phrase):
        if self.name != NAME:
            raise PermissionError("Use the primary vault to create a new vault.")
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
                _create_without_replacement(self.dfd, name, self.name)
            else:
                self._assert_unchanged()
                os.replace(name, self.name, src_dir_fd=self.dfd, dst_dir_fd=self.dfd)
                self.original = _identity(os.stat(self.name, dir_fd=self.dfd, follow_symlinks=False))
            os.fsync(self.dfd)
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(name, dir_fd=self.dfd)

    def entries(self):
        return list(self.db.entries) if self.db is not None else []

    def put(self, title, username, password, url="", entry=None, notes=None):
        if self.name != NAME:
            raise PermissionError("Recovered vaults are read-only in this preview.")
        if self.db is None:
            raise RuntimeError("Vault is locked.")
        saved_note = ((entry.notes or "") if entry is not None else "") if notes is None else notes
        if (not title.strip() or not (password or saved_note.strip()) or
            any(len(x) > lim for x, lim in ((title, 256), (username, 1024),
                                            (password, 4096), (url, 2048), (saved_note, 16384)))):
            raise ValueError("Enter a title and either a password or a recovery note.")
        if entry is not None and entry not in self.db.entries:
            raise ValueError("Select an entry from this vault.")
        try:
            self._assert_unchanged()
            if entry is None:
                self.db.add_entry(self.db.root_group, title, username, password, url=url,
                                  notes=saved_note, force_creation=True)
            else:
                entry.title, entry.username, entry.password, entry.url = title, username, password, url
                if notes is not None:
                    entry.notes = saved_note
            self._write(self.phrase)
        except BaseException:
            # The write may already have reached rename. Never retry silently or
            # keep a mutated in-memory database after an uncertain disk outcome.
            self.lock()
            raise

    def _import_plan(self, source):
        if self.db is None or self.name != NAME:
            raise RuntimeError("Unlock the primary vault to import passwords.")
        token, rows, unsupported = read_import(source)
        known = [Row(e.title or "", e.username or "", e.password or "", e.url or "",
                     e.notes or "", "" if e.parentgroup.uuid == self.db.root_group.uuid else e.parentgroup.name)
                 for e in self.db.entries]
        additions, repeats, conflicts = plan(known, rows)
        return token, additions, repeats, conflicts, unsupported

    def preview_import(self, source):
        token, additions, repeats, conflicts, unsupported = self._import_plan(source)
        return token, len(additions), repeats, conflicts, unsupported

    def apply_import(self, source, previous):
        token, additions, repeats, conflicts, unsupported = self._import_plan(source)
        current = (token, len(additions), repeats, conflicts, unsupported)
        if current != previous:
            raise InvalidImport("The file or vault changed. Preview the import again.")
        if not additions:
            return 0
        # No editing existing rows. If anything fails after mutation, lock and
        # force a fresh read from disk before a retry.
        try:
            self._assert_unchanged()
            root = self.db.root_group
            groups = {g.name: g for g in root.subgroups}
            for row in additions:
                target = root
                if row.folder:
                    if row.folder not in groups:
                        groups[row.folder] = self.db.add_group(root, row.folder)
                    target = groups[row.folder]
                self.db.add_entry(target, row.title, row.username, row.password,
                                  url=row.url, notes=row.note, force_creation=True)
            self._write(self.phrase)
        except BaseException:
            self.lock()
            raise
        return len(additions)

    def change_passphrase(self, current, new, repeat):
        if self.name != NAME or self.db is None:
            raise PermissionError("Unlock the primary vault first.")
        if new != repeat:
            raise ValueError("The new passphrases don’t match.")
        if not 20 <= len(new) <= 512:
            raise ValueError("Use a new passphrase of 20–512 characters.")
        if new == current:
            raise ValueError("Choose a different new passphrase.")
        self._assert_unchanged()
        candidate = self._open(self.name, current)
        try:
            self.db = candidate
            self.db.password = new
            self._write(new)
        finally:
            # Failure may be after replacement. Reopen from disk either way.
            self.lock()

    def backups(self):
        return sorted((name for name in os.listdir(self.dfd) if BACKUP_PATTERN.fullmatch(name)),
                      reverse=True)

    def _verified_copy(self, source, target, phrase):
        fd, temp_path = tempfile.mkstemp(prefix=".pending-copy-", dir=self.bound)
        temp_name = Path(temp_path).name
        try:
            with os.fdopen(fd, "wb") as out:
                with os.fdopen(os.open(source, os.O_RDONLY | os.O_NONBLOCK | FLAGS,
                                       dir_fd=self.dfd), "rb") as inp:
                    info = os.fstat(inp.fileno())
                    _check(info)
                    if not 0 < info.st_size <= MAX_FILE_SIZE:
                        raise ValueError("Unexpected vault file size.")
                    # Bound the read even if another process changes the file.
                    data = inp.read(MAX_FILE_SIZE + 1)
                    if len(data) != info.st_size:
                        raise OSError("Vault changed while being read.")
                    out.write(data)
                out.flush()
                os.fsync(out.fileno())
            self._open(temp_name, phrase)
            _create_without_replacement(self.dfd, temp_name, target)
            os.fsync(self.dfd)
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(temp_name, dir_fd=self.dfd)

    def backup(self):
        if self.db is None or self.name != NAME:
            raise RuntimeError("Unlock the primary vault before making a backup.")
        self._assert_unchanged()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        name = f"OmniVault-Backup-{stamp}-{secrets.token_hex(4)}.kdbx"
        self._verified_copy(self.name, name, self.phrase)
        return name

    def restore(self, backup, phrase):
        if self.db is not None or self.name != NAME or not BACKUP_PATTERN.fullmatch(backup):
            raise ValueError("Select an OmniVault backup while the vault is locked.")
        self._verified_copy(backup, RECOVERED, phrase)

    def lock(self):
        self.db = None
        self.phrase = None
        self.original = None

    def close(self):
        self.lock()
        if self.lockfd is not None:
            os.close(self.lockfd)
            self.lockfd = None
        if self.dfd is not None:
            os.close(self.dfd)
            self.dfd = None
