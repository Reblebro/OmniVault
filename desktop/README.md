# OmniVault Desktop Preview

OmniVault’s own GTK 4 application for Linux x86-64 and Wayland. It is not a
rebrand of another UI. This is a review build for disposable entries, separate
from the Voramnia preview and the iPhone import prototype.

- Create or unlock a KDBX 4 vault with a master passphrase. No account,
  fingerprint, sync, extensions, or automatic updater.
- Store and search titles, usernames/emails, passwords, and website addresses.
  Generate a 32-character password, including optional symbols, with OS
  randomness. Save changes only when you click Save.
- Secrets are masked by default. Explicit reveal ends after 12 seconds or when
  the window loses focus. The app never prints passwords or copies them to
  the clipboard. It locks after three minutes without app input or after
  Linux reports a suspend gap of at least two seconds.
- PyKeePass handles encrypted storage. Writes use a private temporary file,
  reopen verification, an atomic replacement, and file/directory sync. A
  per-vault lock prevents concurrent OmniVault desktop writers. Do not edit
  the same file in another program while OmniVault is open.

## Preview setup on Pop!_OS

Needs system Python with GTK 4 introspection and Python venv, Wayland, and
bubblewrap. From this directory, using your normal user account:

```bash
/usr/bin/python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
bash launch.sh --check
bash launch.sh
```

Only installation uses the network. The launcher refuses to start without
the sandbox and rejects root. It drops Linux capabilities, prevents nested
user namespaces, and mounts only the two application modules, its Python
environment, the read-only system runtime, the Wayland display socket, and
one writable private data directory. It does not mount your home directory. It does not expose the browser profile, clipboard
tools, or session D-Bus. Use a trusted graphical session: the compositor and
operating system can observe display/input. App masking cannot defeat a
keylogger or screen recorder, and Python objects aren't independently wiped
on lock.

The preview has its own directory, `~/.local/share/omnivault-desktop-preview`.
It neither consumes the Lab vault nor opens any existing provider automatically.
With the primary vault unlocked, choose **Make encrypted backup**. OmniVault
reopens and authenticates the encrypted copy before publishing it. Copy that
file to a separate drive: a same-disk backup doesn't survive drive failure.
For a recovery drill, put a backup back in the private OmniVault directory
with mode 600, lock the app, select it, and enter the backup’s passphrase.
**Restore to a separate copy** creates `OmniVault-Recovered.kdbx`, never
overwrites it or the primary, and allows read-only verification via **Open
recovered copy**. If a prior recovered file exists, move it outside the vault
directory yourself before restoring another. No deletion, plaintext import/export, clipboard copy, or platform passkey
provider in this preview.

Development check: `.venv/bin/python -B -m unittest -v`.
Release gates: independent code and dependency review, Wayland launch and
real input/lock verification on the target, interrupted writes, and tested
recovery from an encrypted copy. Do not make this the only copy of important
data. No production release is claimed.
