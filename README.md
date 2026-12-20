# OmniVault

Original native credential-vault research prototype for Voramnia, by Omnivareth.

**Preview 02 is for synthetic data only. The demo passphrase is public. Do not import or enter real credentials.** This repository contains source and test tooling, not binaries, vault files, or Synapse Wi-Fi work.

- Native UI: unlock, search, highlight passwords reused within the demo, reveal/hide, and lock.
- Encrypted test saves: F6 rotates a selected fictional password and F2 saves. A separate tagged VM disk keeps the last valid generation while writing the next one.
- Recovery: where one copy is invalid, the valid copy opens read-only. An unknown disk, unverified save, or conflicting generation never authorizes overwriting the previous good save.

[Build and reproduce the VM checks](docs/native.md) · [Storage profile and limits](docs/storage.md)

No third-party application or cryptography library is included in the guest. The original OmniVault crypto code implements published specifications and calls the existing Voramnia SHA-256 function. Python cryptographic tools are host-side references for independently generating and checking fictional data; they are not built into Voramnia.

[Offline Apple passkey transfer companion (preview)](passkeys/README.md)
