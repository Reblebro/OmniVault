from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from storage import NAME, Vault
from nordpass import InvalidImport, read_import

PHRASE = "disposable driftwood orbit linen amber"
HEADER = "name,url,username,password,note,folder,type,totp\n"
FIRST = "Harbor,https://example.invalid,sailor,test-secret,Sea notes,Boats,password,\n"
OTHER = "Token,,example-user,fake-secret,,,password,123456\n"


class ImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "example.csv"
        self.root = Path(tmp.name) / "vault"
        self.vault = Vault(self.root)
        self.addCleanup(self.vault.close)
        self.vault.create(PHRASE)

    def write(self, text):
        self.path.write_text(text, encoding="utf-8")
        self.path.chmod(0o600)

    def test_preview_preserve_notes_folders_repeat_and_conflict(self):
        self.write(HEADER + FIRST + OTHER)
        before = (self.root / NAME).read_bytes()
        report = self.vault.preview_import(self.path)
        self.assertEqual(report[1:], (1, 0, 0, 1))
        self.assertEqual((self.root / NAME).read_bytes(), before)
        self.assertEqual(self.vault.apply_import(self.path, report), 1)
        self.assertEqual(self.vault.preview_import(self.path)[1:], (0, 1, 0, 1))
        self.write(HEADER + FIRST.replace("test-secret", "different-fake"))
        report = self.vault.preview_import(self.path)
        self.assertEqual(report[1:], (0, 0, 1, 0))
        self.assertEqual(self.vault.apply_import(self.path, report), 0)
        self.vault.lock()
        self.vault.unlock(PHRASE)
        e, = self.vault.entries()
        self.assertEqual((e.title, e.notes, e.parentgroup.name, e.password),
                         ("Harbor", "Sea notes", "Boats", "test-secret"))
        self.assertNotIn(b"test-secret", (self.root / NAME).read_bytes())

    def test_changed_file_cannot_apply_and_failed_write_rolls_back(self):
        self.write(HEADER + FIRST)
        report = self.vault.preview_import(self.path)
        self.write(HEADER + FIRST.replace("sailor", "captain"))
        with self.assertRaises(InvalidImport):
            self.vault.apply_import(self.path, report)
        before = (self.root / NAME).read_bytes()
        report = self.vault.preview_import(self.path)
        with patch("storage.os.replace", side_effect=OSError("test interruption")):
            with self.assertRaises(OSError):
                self.vault.apply_import(self.path, report)
        self.assertIsNone(self.vault.db)
        self.assertEqual((self.root / NAME).read_bytes(), before)

    def test_malformed_public_and_linked_csv_rejected(self):
        self.write(HEADER + "wrong,count\n")
        with self.assertRaises(InvalidImport):
            read_import(self.path)
        self.write(HEADER + FIRST)
        self.path.chmod(0o644)
        with self.assertRaises(InvalidImport):
            read_import(self.path)
        self.path.unlink()
        self.path.symlink_to(self.root / NAME)
        with self.assertRaises(InvalidImport):
            read_import(self.path)
