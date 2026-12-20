import base64
import io
import json
from pathlib import Path
import secrets
import tempfile
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pykeepass import PyKeePass
from pykeepass.exceptions import CredentialsError

from receive import MAGIC, TransferError, build_database, publish_database, read_envelope, unpack


def fixture(key=None, credential_id=None, handle=None, rp="localhost"):
    if key is None:
        key = ec.generate_private_key(ec.SECP256R1()).private_bytes(
            serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption())
    return dict(rpId=rp, userName="disposable-test-account",
                credentialId=base64.b64encode(credential_id or secrets.token_bytes(32)).decode(),
                userHandle=base64.b64encode(handle or secrets.token_bytes(32)).decode(),
                key=base64.b64encode(key).decode())


def envelope(row):
    clear = json.dumps(row).encode() if isinstance(row, dict) else row
    code = secrets.token_hex(32)
    nonce = secrets.token_bytes(12)
    return MAGIC + nonce + AESGCM(bytes.fromhex(code)).encrypt(nonce, clear, MAGIC), code


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.row = fixture()
        self.blob, self.code = envelope(self.row)

    def test_identity_preserved(self):
        record = unpack(self.blob, self.code)
        self.assertEqual(record[:2], ("localhost", self.row["userName"]))
        for text, field in zip(record[2:4], ("credentialId", "userHandle")):
            self.assertEqual(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)),
                             base64.b64decode(self.row[field]))
        received = serialization.load_pem_private_key(record[4].encode(), None)
        exported = serialization.load_der_private_key(base64.b64decode(self.row["key"]), None)
        self.assertEqual(received.public_key().public_numbers(), exported.public_key().public_numbers())

    def test_corrupt_or_wrong_code(self):
        bad = (self.blob[:-1], self.blob[:-1] + bytes([self.blob[-1] ^ 1]),
               b"OVPASS02" + self.blob[8:], self.blob + b"X" * 20_000)
        for blob in bad:
            with self.subTest(len=len(blob)), self.assertRaises(TransferError):
                unpack(blob, self.code)
        with self.assertRaises(TransferError):
            unpack(self.blob, secrets.token_hex(32))

    def test_bad_payload_shapes(self):
        for row in ({**self.row, "password": "not-allowed"},
                    {**self.row, "rpId": "https://localhost"},
                    {**self.row, "rpId": "127.0.0.1"}, {**self.row, "rpId": "a.-bad.com"},
                    {**self.row, "credentialId": "a/"}, {**self.row, "userHandle": ""}, b'{"key":0,"key":1}'):
            with self.subTest(row=type(row)), self.assertRaises(TransferError):
                unpack(*envelope(row))

    def test_valid_but_unsupported_key(self):
        unsupported = ec.generate_private_key(ec.SECP384R1()).private_bytes(
            serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption())
        with self.assertRaisesRegex(TransferError, "Only P-256"):
            unpack(*envelope(fixture(key=unsupported)))

    def test_protected_database_reopen(self):
        record = unpack(self.blob, self.code)
        password = secrets.token_hex(20)
        blob = build_database(record, password)
        self.assertNotIn(record[-1].encode(), blob)
        self.assertNotIn(self.row["userName"].encode(), blob)
        with self.assertRaises(CredentialsError):
            PyKeePass(io.BytesIO(blob), password=secrets.token_hex(20))
        db = PyKeePass(io.BytesIO(blob), password=password)
        self.assertEqual(len(db.entries), 1)
        entry = db.entries[0]
        for name in ("PRIVATE_KEY_PEM", "USER_HANDLE", "CREDENTIAL_ID"):
            self.assertEqual(entry._element.xpath(
                f"./String[Key='KPEX_PASSKEY_{name}']/Value")[0].get("Protected"), "True")
        self.assertEqual(entry.get_custom_property("KPEX_PASSKEY_CREDENTIAL_ID"), record[2])

    def test_local_install_is_private_and_never_replaces(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            output = root / "new.kdbx"
            publish_database(output, b"first")
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(TransferError):
                publish_database(output, b"second")
            original = root / "original"
            original.write_bytes(self.blob)
            self.assertEqual(read_envelope(original), self.blob)
            link = root / "linked.kdbx"
            link.symlink_to(output)
            with self.assertRaises(TransferError):
                publish_database(link, b"second")
            with self.assertRaises(OSError):
                read_envelope(link)
            self.assertEqual(output.read_bytes(), b"first")
            self.assertTrue(link.is_symlink())
            self.assertFalse(list(root.glob(".ov-pending-*")))
            root.chmod(0o755)
            with self.assertRaises(TransferError):
                publish_database(root / "unsafe.kdbx", b"no")


if __name__ == "__main__":
    unittest.main()
