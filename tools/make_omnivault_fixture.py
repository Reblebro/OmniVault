#!/usr/bin/env python3
"""Build one public demo fixture using an independent host AES-GCM tool.
Never use the fixed fixture salt, nonce or phrase for personal data.
The host's cryptography package is not linked or shipped in Voramnia.
"""
from hashlib import pbkdf2_hmac
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

records = (
    ("AETHER LAB", "PILOT", "DEMO-ONLY-72"),
    ("FOUNDRY CONSOLE", "OPERATOR", "SIMULATION-44"),
    ("NAROTH WORKSHOP", "BUILDER", "SYNTHETIC-93"),
    ("OMNIWORKS TEST", "PLAYER", "DEMO-ONLY-72"),
    ("STARDOCK ARCHIVE", "ARCHIVIST", "PLACEHOLDER-61"),
)
salt = bytes.fromhex("e49f5bd3422f365acf37146fbb4504d1")
nonce = bytes.fromhex("ecb49b2cd487065a760b93f8")
header = b"OVAULTP\x02" + salt + nonce
assert len(header)==36
plain = b"".join(field.encode("ascii").ljust(32,b"\0") for record in records for field in record)
key = pbkdf2_hmac("sha256",b"DEMO",salt,600_000)
sealed = AESGCM(key).encrypt(nonce,plain,header)
blob = header + sealed[-16:] + sealed[:-16]
print("/* Generated via the independent host fixture tool. Public dummy data only. */")
print("static const uint8_t ov_demo_blob[OV_BLOB_BYTES] = {")
for i in range(0,len(blob),12):
    print("    "+"".join(f"0x{v:02x}," for v in blob[i:i+12]))
print("};")
