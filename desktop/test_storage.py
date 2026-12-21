import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from storage import NAME, Vault, generate

PHRASE = "disposable tide clay forest orbit specimen"
VALUE = "syntheticEntryNotARealCredential"


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "vault"
        self.v = Vault(self.root)
        self.addCleanup(self.v.close)

    def test_generate(self):
        for length in (16, 32, 128):
            p = generate(length, False)
            self.assertEqual(len(p), length)
            self.assertTrue(p.isalnum())
            self.assertTrue(any(c.isupper() for c in p))
            self.assertTrue(any(c.islower() for c in p))
            self.assertTrue(any(c.isdigit() for c in p))
        self.assertTrue(any(not c.isalnum() for c in generate()))
        with self.assertRaises(ValueError):
            generate(15)

    def test_create_save_edit_reopen(self):
        self.v.create(PHRASE)
        self.v.put("Harbor", "sailor@example.invalid", VALUE)
        path = self.root / NAME
        self.assertNotIn(VALUE.encode(), path.read_bytes())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.v.lock()
        self.assertEqual(self.v.entries(), [])
        with self.assertRaises(Exception):
            self.v.unlock("wrong test password")
        self.v.unlock(PHRASE)
        e, = self.v.entries()
        self.assertEqual(e.password, VALUE)
        self.v.put("Renamed", e.username, VALUE + "2", entry=e)
        self.v.close()
        self.v = Vault(self.root)
        self.addCleanup(self.v.close)
        self.v.unlock(PHRASE)
        self.assertEqual([(e.title, e.password) for e in self.v.entries()],
                         [("Renamed", VALUE + "2")])

    def test_no_overwrites_or_parallel_instance(self):
        self.v.create(PHRASE)
        before = (self.root / NAME).read_bytes()
        with self.assertRaises(FileExistsError):
            self.v.create(PHRASE)
        with self.assertRaises(BlockingIOError):
            Vault(self.root)
        self.assertEqual((self.root / NAME).read_bytes(), before)

    def test_failed_save_keeps_original_locks_and_cleans_tmp(self):
        self.v.create(PHRASE)
        before = (self.root / NAME).read_bytes()
        with patch("storage.os.replace", side_effect=OSError("fixture")):
            with self.assertRaises(OSError):
                self.v.put("Test", "", VALUE)
        self.assertEqual(self.v.entries(), [])
        self.assertEqual((self.root / NAME).read_bytes(), before)
        self.assertFalse(list(self.root.glob(".pending-*")))

    def test_encrypted_copy_reopens_as_separate_vault(self):
        self.v.create(PHRASE)
        self.v.put("Backup", "", VALUE)
        self.v.close()
        restored = Path(self.tmp.name) / "restored"
        restored.mkdir(mode=0o700)
        shutil.copy2(self.root / NAME, restored / NAME)
        copy = Vault(restored)
        self.addCleanup(copy.close)
        copy.unlock(PHRASE)
        self.assertEqual(copy.entries()[0].password, VALUE)

    def test_symlink_and_permissions(self):
        other = Path(self.tmp.name) / "other"
        other.write_text("unchanged")
        (self.root / NAME).symlink_to(other)
        with self.assertRaises((PermissionError, OSError)):
            self.v.unlock(PHRASE)
        with self.assertRaises(PermissionError):
            self.v.create(PHRASE)
        self.assertEqual(other.read_text(), "unchanged")
        self.root.chmod(0o755)
        with self.assertRaises(PermissionError):
            Vault(self.root)
