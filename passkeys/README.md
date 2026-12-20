# OmniVault passkey transfer preview

**For a disposable account only. No production migration or release.** This is a host-side
companion, not a change to the Voramnia boot preview and not an extension that intercepts
logins. The Python importer has no network or updater. The iPhone app only participates
in the Apple-authorized Credential Exchange handoff; it does not read Keychain directly.
On Linux the resulting encrypted KDBX uses **KeePassXC and its official browser extension**
as the sign-in provider. There is no native OmniVault provider for arbitrary browsers yet.

## Workflow

1. Build and sign the iPhone app **and** bundled extension in Xcode for a physical iOS 26.4+
   device. In `ios/`, run `xcodegen generate`. Choose a development team and unique,
   matching bundle IDs if needed, then enable the AutoFill Credential Provider capability
   for both targets. The provisioning profiles must actually include that capability.
   An unsigned simulator compile proves neither provisioning nor on-device Credential Exchange.
2. On the ThinkPad, from the repository root, set up a private directory and an isolated
   Python environment. Package installation is a one-time build step, not part of vault use.

   ```bash
   python3 -m venv .venv-ovpass
   .venv-ovpass/bin/pip install -r passkeys/requirements.txt
   umask 077
   mkdir -p "$HOME/OmniVault-transfer"
   .venv-ovpass/bin/python passkeys/receive.py transfer \
     "$HOME/OmniVault-transfer/OmniVault-transfer.ovpass" \
     "$HOME/OmniVault-transfer/disposable.kdbx"
   ```

3. In Apple Passwords, choose **Export Data to Another App**, select **one disposable
   passkey**, choose OmniVault Transfer, and check the displayed site. Type the new code
   directly into the app. Do not send that code in chat, email, clipboard sync, or alongside
   the encrypted file. Save the encrypted file to local Files or removable media. Do not
   choose iCloud Drive if the transfer must remain offline. The app does not request
   deletion of the original.
4. Move the encrypted file separately to the path printed on the ThinkPad and
   press Enter. The waiting process still has the code in memory. Choose a new
   independent database passphrase when prompted. This always creates a **new**
   owner-only database; it never modifies an existing vault. Wait to delete the
   encrypted transfer until sign-in is verified. Do not reuse the transfer code.

5. Open the KDBX with KeePassXC 2.8 and pair its official browser extension in a disposable
   profile. Enable passkey support in the extension. Use a fresh site session so an existing
   cookie can’t produce a false pass. Disconnect the iPhone, remove any other credential
   provider for that test account, and prove the website accepts the transferred passkey.
   Then separately verify the original still signs in on the iPhone.
   KeePassXC itself and the browser have independent update settings; this importer
   neither installs them nor changes those settings.

## Limits and safeguards

- The app accepts one passkey only, rejects other credential types and extra FIDO2
  extension data, and sends an AES-256-GCM authenticated file. No plaintext key file
  or credential output is part of the workflow. Keys are necessarily in process memory
  during authorized copying; this does not promise protection against a compromised OS.
- The desktop supports ES256/P-256 only. It preserves credential ID, user handle and key
  identity, uses KDBX 4/Argon2 through PyKeePass, and verifies a read-back before publishing.
  It refuses a wrong transfer code, damaged data, incompatible key, unsafe destination or
  existing output filename. No automatic sync, network listener or updater is added.
- Envelope v1 is `OVPASS01 || nonce[12] || ciphertext || tag[16]`. The marker is
  authenticated as associated data; both sides use system crypto libraries. Binary
  record fields are standard padded Base64. Transport codes are random 32-byte keys,
  not user-chosen passwords. The account and secrets are not logged.
- Apple’s transfer capability/entitlement and exact Apple export have to be proven on a
  physical phone. A browser run with a virtual authenticator is only an interoperability
  test, not the release criterion above.

## Evidence commands

```bash
PYTHONPATH=passkeys:passkeys/tests .venv-ovpass/bin/python -m unittest discover -s passkeys/tests -v
# Optional disposable-browser integration fixture, not real-device acceptance:
.venv-ovpass/bin/pip install -r passkeys/requirements-test.txt
.venv-ovpass/bin/playwright install chromium --only-shell
PYTHONPATH=passkeys:passkeys/tests .venv-ovpass/bin/python passkeys/tests/browser_interop.py
```

References: [Apple's official Credential Exchange API](https://developer.apple.com/documentation/authenticationservices/ascredentialimportmanager),
[Apple’s passkey encoding](https://developer.apple.com/documentation/authenticationservices/asimportablecredential/passkey/key),
[KeePassXC passkey support](https://keepassxc.org/docs/KeePassXC_UserGuide#_passkeys) and
[its entry field implementation](https://github.com/keepassxreboot/keepassxc/blob/860e51d8e9a5a67e73de79b173ae9bd5bdb5ebda/src/browser/BrowserService.cpp#L865-L872).
