# Preview 02 storage profile

The demo disk is 1 MiB with a dedicated all-bytes-checked marker at LBA 0.
Only LBAs 8–11 are writable by the vault VM profile. Ordinary Voramnia state
media and firmware/USB build options are not accepted for vault saves.
The marker prevents accidental use; it is not disk authentication.

Slots A and B contain 1,024 bytes each. A frame contains the 8-byte magic
`OVSAVE02`, a little-endian nonzero 64-bit generation, a 16-byte salt,
a 12-byte nonce, a 16-byte tag, 480 ciphertext bytes and zero padding.
The 44-byte header is authenticated as associated data. The authenticated
payload is five fixed-size synthetic records containing three 32-byte
NUL-terminated, canonically zero-padded printable fields. Invalid lengths,
field contents, padding or authentication tags cannot be adopted. Two
authenticated frames with equal generations are treated as conflicting.

Each save derives a key with PBKDF2-HMAC-SHA-256 (600,000 iterations in this
fixed demo format) and seals data with AES-256-GCM. The inactive slot is
flushed in two stages and read back before success is reported. The active
slot is not written. A torn write may leave the old inactive slot usable,
leave it invalid, or complete a valid commit; reopen authenticates both
slots and chooses the highest valid generation. A failure reported during
write does not prove that the write never reached disk. The session refuses
further writes after uncertain I/O. A valid copy recovered alongside an
invalid copy is opened read-only. The in-session hash also prevents writing
over unexpected changes detected since unlock, but does not provide
cross-process locking or detect whole-disk rollback.

The public demo passphrase and synthetic records are not confidential.
The native preview uses bounded RDRAND requests with no fallback when
unavailable; this is not a production entropy design. The original
implementation follows [FIPS 197](https://csrc.nist.gov/pubs/fips/197/final),
[SP 800-38D](https://csrc.nist.gov/pubs/sp/800/38/d/final), and
[RFC 8018](https://www.rfc-editor.org/rfc/rfc8018.html).
Cross-checks do not replace review. Real credentials require a separately
reviewed crypto implementation, protected process and key handling, a
production entropy and file API, and recovery/backup and anti-rollback design.
