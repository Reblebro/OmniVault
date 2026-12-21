"""Real Linux process interruption at otherwise normal vault save boundaries."""
from pathlib import Path
import os
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from storage import NAME, Vault

PHRASE = "fake crash drill harbor red fern coil"
OLD = "disposable-example-before"
NEW = "disposable-example-after"


def writer(directory, phase):
    original_replace = os.replace

    def pause_before_or_after(*args, **kwargs):
        if phase == "after":
            original_replace(*args, **kwargs)
        print("ready", flush=True)
        signal.pause()
        raise AssertionError("Writer was meant to be terminated.")

    vault = Vault(directory)
    try:
        vault.unlock(PHRASE)
        entry, = vault.entries()
        with patch("storage.os.replace", side_effect=pause_before_or_after):
            vault.put(entry.title, "", NEW, entry=entry)
    finally:
        vault.close()


class InterruptedWrite(unittest.TestCase):
    def test_sigkill_before_and_after_atomic_publish(self):
        for phase, expected in (("before", OLD), ("after", NEW)):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "vault"
                vault = Vault(root)
                try:
                    vault.create(PHRASE)
                    vault.put("Test login", "", OLD)
                    backup = vault.backup()
                    original = (root / NAME).read_bytes()
                finally:
                    vault.close()
                process = subprocess.Popen([sys.executable, __file__, "--writer", str(root), phase],
                                           stdout=subprocess.PIPE, text=True)
                try:
                    with selectors.DefaultSelector() as wait:
                        wait.register(process.stdout, selectors.EVENT_READ)
                        self.assertTrue(wait.select(timeout=25), "Writer did not reach save boundary.")
                        self.assertEqual(process.stdout.readline().strip(), "ready")
                    process.kill()
                    self.assertEqual(process.wait(timeout=5), -signal.SIGKILL)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=5)
                    process.stdout.close()
                self.assertEqual((root / backup).read_bytes(), original)
                self.assertEqual((root / NAME).read_bytes() == original, phase == "before")
                recovered = Vault(root)
                try:
                    recovered.unlock(PHRASE)
                    entry, = recovered.entries()
                    self.assertEqual(entry.password, expected)
                finally:
                    recovered.close()

    def test_external_replacement_rejects_stale_edit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "vault"
            vault = Vault(root)
            try:
                vault.create(PHRASE)
                vault.put("Example", "", OLD)
                outside = root / "replacement"
                shutil.copy2(root / NAME, outside)
                os.replace(outside, root / NAME)
                snapshot = (root / NAME).read_bytes()
                with self.assertRaisesRegex(OSError, "outside OmniVault"):
                    vault.put("Stale request", "", NEW)
                self.assertIsNone(vault.db)
                self.assertEqual((root / NAME).read_bytes(), snapshot)
                vault.unlock(PHRASE)
                self.assertEqual(vault.entries()[0].password, OLD)
            finally:
                vault.close()


if __name__ == "__main__" and len(sys.argv) == 4 and sys.argv[1] == "--writer":
    writer(sys.argv[2], sys.argv[3])
