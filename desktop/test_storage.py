import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from storage import NAME, RECOVERED, Vault, generate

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

    def test_verified_backup_and_recovery_refuses_wrong_key_and_overwrite(self):
        self.v.create(PHRASE)
        self.v.put("Before", "", VALUE)
        backup = self.v.backup()
        self.assertEqual(self.v.backups(), [backup])
        self.assertEqual((self.root / backup).read_bytes(), (self.root / NAME).read_bytes())
        self.v.put("After", "", VALUE + "new")
        newer = (self.root / NAME).read_bytes()
        self.v.lock()
        with self.assertRaises(Exception):
            self.v.restore(backup, "incorrect master phrase")
        self.assertFalse((self.root / RECOVERED).exists())
        self.v.restore(backup, PHRASE)
        saved = (self.root / RECOVERED).read_bytes()
        with self.assertRaises(FileExistsError):
            self.v.restore(backup, PHRASE)
        self.assertEqual((self.root / RECOVERED).read_bytes(), saved)
        self.assertEqual((self.root / NAME).read_bytes(), newer)
        self.v.close()
        copy = Vault(self.root, recovered=True)
        self.addCleanup(copy.close)
        copy.unlock(PHRASE)
        self.assertEqual([e.title for e in copy.entries()], ["Before"])
        with self.assertRaises(PermissionError):
            copy.put("No edits", "", VALUE)

    def test_restore_rejects_modified_or_linked_backup(self):
        self.v.create(PHRASE)
        name = self.v.backup()
        path = self.root / name
        damaged = bytearray(path.read_bytes())
        damaged[-10] ^= 1
        path.write_bytes(damaged)
        self.v.lock()
        with self.assertRaises(Exception):
            self.v.restore(name, PHRASE)
        path.unlink()
        path.symlink_to(self.root / NAME)
        with self.assertRaises(OSError):
            self.v.restore(name, PHRASE)
        self.assertFalse((self.root / RECOVERED).exists())
        self.assertFalse(list(self.root.glob(".pending-copy-*")))

    def test_recovery_note_without_password_is_preserved_and_backed_up(self):
        self.v.create(PHRASE)
        note = "example-offline-code-one\nexample-offline-code-two"
        self.v.put("Recovery", "", "", notes=note)
        e, = self.v.entries()
        self.v.put("GitHub recovery", "", "", entry=e)
        saved = self.root / NAME
        self.assertNotIn(b"example-offline-code-one", saved.read_bytes())
        backup = self.v.backup()
        self.v.lock()
        self.v.restore(backup, PHRASE)
        self.v.close()
        restored = Vault(self.root, recovered=True)
        self.addCleanup(restored.close)
        restored.unlock(PHRASE)
        e, = restored.entries()
        self.assertEqual((e.title, e.notes), ("GitHub recovery", note))
        with self.assertRaises(PermissionError):
            restored.put("Rewrite", "", "", entry=e, notes="not allowed")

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
