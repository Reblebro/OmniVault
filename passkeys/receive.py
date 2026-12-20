"""Offline import of an explicitly approved OmniVault iOS transfer; no browser IPC."""
from __future__ import annotations

import argparse
import base64
import getpass
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import warnings

from cryptography.exceptions import InvalidTag, UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pykeepass import PyKeePass, create_database

MAGIC = b"OVPASS01"
MAX_CLEAR = 16_384
MAX_ENVELOPE = len(MAGIC) + 12 + MAX_CLEAR + 16
OPEN_SAFE = os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK


class TransferError(Exception):
    """Errors must not include credential data or transfer codes."""


def unique_fields(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise TransferError("Duplicate fields in the transfer.")
        result[name] = value
    return result


def decode_b64(value, minimum, maximum):
    if type(value) is not str or len(value) > 4 * ((maximum + 2) // 3):
        raise TransferError("Invalid binary field in the transfer.")
    try:
        decoded = base64.b64decode(value, validate=True)
    except ValueError:
        raise TransferError("Invalid binary field in the transfer.") from None
    if not minimum <= len(decoded) <= maximum or base64.b64encode(decoded).decode("ascii") != value:
        raise TransferError("Invalid binary field in the transfer.")
    return decoded


def url_b64(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def unpack(blob, transfer_code):
    if type(transfer_code) is not str or not re.fullmatch("[0-9a-f]{64}", transfer_code):
        raise TransferError("Use the 64-character lowercase transfer code.")
    if not len(MAGIC) + 12 + 16 < len(blob) <= MAX_ENVELOPE or not blob.startswith(MAGIC):
        raise TransferError("Not a supported encrypted OmniVault transfer.")
    try:
        clear = AESGCM(bytes.fromhex(transfer_code)).decrypt(
            blob[len(MAGIC):len(MAGIC) + 12], blob[len(MAGIC) + 12:], MAGIC
        )
    except InvalidTag:
        raise TransferError("Wrong transfer code or damaged file. Nothing was imported.") from None
    try:
        data = json.loads(clear, object_pairs_hook=unique_fields)
    except (UnicodeError, ValueError, RecursionError):
        raise TransferError("Invalid transfer payload.") from None
    if type(data) is not dict or set(data) != {"rpId", "userName", "credentialId", "userHandle", "key"}:
        raise TransferError("Unexpected transfer payload fields.")
    rp = data["rpId"]
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if type(rp) is not str or len(rp) > 253 or not re.fullmatch(fr"(?:{label}\.)+{label}|localhost", rp):
        raise TransferError("Invalid relying-party hostname.")
    try:
        ipaddress.ip_address(rp)
    except ValueError:
        pass
    else:
        raise TransferError("Expected a relying-party hostname, not an IP address.")
    username = data["userName"]
    if type(username) is not str or len(username) > 254 or (username and not username.isprintable()):
        raise TransferError("Invalid username in the transfer.")
    credential_id = decode_b64(data["credentialId"], 1, 1023)
    user_handle = decode_b64(data["userHandle"], 1, 64)
    der = decode_b64(data["key"], 1, 512)
    try:
        key = serialization.load_der_private_key(der, password=None)
    except (TypeError, ValueError, UnsupportedAlgorithm):
        raise TransferError("The transfer does not contain a supported private key.") from None
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise TransferError("Only P-256 passkeys are supported by this preview.")
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode("ascii")
    return rp, username, url_b64(credential_id), url_b64(user_handle), pem


def build_database(record, password):
    if type(password) is not str or not 20 <= len(password) <= 1024 or not password.isprintable():
        raise TransferError("Use a unique database passphrase of at least 20 printable characters.")
    rp, username, credential_id, user_handle, pem = record
    db = create_database(io.BytesIO(), password=password)
    if db.version != (4, 0) or db.kdf_algorithm not in {"argon2", "argon2id"}:
        raise TransferError("The database library did not select the expected KDBX profile.")
    entry = db.add_entry(db.root_group, rp, username, "",
                         url=f"{'http' if rp == 'localhost' else 'https'}://{rp}")
    properties = {
        "USERNAME": (username, False),
        "RELYING_PARTY": (rp, False),
        "CREDENTIAL_ID": (credential_id, True),
        "USER_HANDLE": (user_handle, True),
        "PRIVATE_KEY_PEM": (pem, True),
        # A user-approved copy is a backed-up credential.
        "FLAG_BE": ("1", False),
        "FLAG_BS": ("1", False),
    }
    for name, (value, protect) in properties.items():
        entry.set_custom_property("KPEX_PASSKEY_" + name, value, protect=protect)
    output = io.BytesIO()
    db.save(output)
    blob = output.getvalue()
    reopened = PyKeePass(io.BytesIO(blob), password=password)
    if len(reopened.entries) != 1 or any(
        reopened.entries[0].get_custom_property("KPEX_PASSKEY_" + name) != value
        for name, (value, _) in properties.items()
    ):
        raise TransferError("Database did not verify. Nothing was written.")
    return blob


def read_envelope(path):
    with os.fdopen(os.open(path, os.O_RDONLY | OPEN_SAFE), "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise TransferError("Select a regular encrypted transfer file.")
        return file.read(MAX_ENVELOPE + 1)


def publish_database(destination, blob):
    if destination.suffix != ".kdbx":
        raise TransferError("Choose a new .kdbx file in an owner-only folder.")
    root = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY | OPEN_SAFE)
    try:
        info = os.fstat(root)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise TransferError("Destination folder must be owned by you and mode 700.")
        temp = ".ov-pending-" + secrets.token_hex(16)
        with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | OPEN_SAFE,
                               0o600, dir_fd=root), "wb") as out:
            try:
                out.write(blob)
                out.flush()
                os.fsync(out.fileno())
                # Only this new filename can be created; never replace an existing file.
                os.link(temp, destination.name, src_dir_fd=root, dst_dir_fd=root, follow_symlinks=False)
                os.fsync(root)
            except FileExistsError:
                raise TransferError("The destination already exists. It was not overwritten.") from None
            finally:
                os.unlink(temp, dir_fd=root)
    finally:
        os.close(root)


def read_hidden(prompt):
    if not sys.stdin.isatty():
        raise TransferError("Credential input requires an interactive terminal.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(prompt)


def main():
    parser = argparse.ArgumentParser(description="Import one explicitly shared passkey into a new local database.")
    sub = parser.add_subparsers(required=True, dest="command")
    for action in ("transfer", "import"):
        cmd = sub.add_parser(action)
        cmd.add_argument("transfer", type=Path)
        cmd.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "transfer":
            if not sys.stdout.isatty() or not sys.stdin.isatty() or os.environ.get("TERM") in (None, "", "dumb"):
                raise TransferError("Only display transfer codes in an interactive terminal.")
            code = secrets.token_hex(32)
            # Leave normal terminal scrollback alone on terminals with an alternate screen.
            # This cannot protect against recording or an untrusted terminal.
            print("\x1b[?1049h\x1b[2J\x1b[H", end="", flush=True)
            try:
                print("Type this once into OmniVault on your iPhone:")
                print(code, flush=True)
                print("Copy the encrypted file to the requested path before pressing Enter.")
                read_hidden(f"Waiting for {args.transfer}: ")
                envelope = read_envelope(args.transfer)
            finally:
                print("\x1b[2J\x1b[?1049l", end="", flush=True)
        else:
            envelope = read_envelope(args.transfer)
            code = read_hidden("Transfer code: ")
        record = unpack(envelope, code)
        del code
        password = read_hidden("New database passphrase: ")
        if password != read_hidden("Repeat database passphrase: "):
            raise TransferError("Passphrases did not match. Nothing was written.")
        publish_database(args.destination, build_database(record, password))
        print("Encrypted passkey database created. Open it with KeePassXC.")
    except TransferError as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, EOFError, getpass.GetPassWarning):
        print("Could not complete the transfer. Check the destination before retrying.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
