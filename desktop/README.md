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
  per-vault lock prevents concurrent OmniVault desktop writers. Changes made
  by another program after unlock cause a stale write to stop; this is not
  a lock for other applications. Do not edit the file in another program
  while OmniVault is open.

## Preview setup on Pop!_OS

Needs system Python **3.12 on x86-64**, GTK 4 introspection, Python venv,
Wayland, and bubblewrap. From this directory, using your normal user account:

```bash
bash setup.sh
bash launch.sh --check
bash register-desktop.sh
```

After registering, search for **OmniVault** in your app launcher. The entry uses the cyan square-and-dot mark from OmniVault’s Voramnia interface. Keep the installed folder in place; the shortcut points to it. Remove just the menu entry to hide the shortcut without touching vault data.

Only installation uses the network. Setup uses the version-and-SHA-256 lock
for 13 Python wheels, including transitive dependencies. It refuses source
builds or hash mismatches, and does not update an existing environment.
This pins what was tested; it is not a security audit or a guarantee
against later edits to local files. System packages still come from the OS. The launcher refuses to start without
the sandbox and rejects root. It drops Linux capabilities, prevents nested
user namespaces, and mounts only the application modules, its Python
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
directory yourself before restoring another. No deletion, plaintext export, clipboard copy, or platform passkey provider
in this preview.

## Changing the vault passphrase

Unlock the primary vault and choose **Change master passphrase**. Enter the
current phrase and the new phrase twice, then choose **Change and lock**.
The new phrase may contain spaces. Existing entries stay in the encrypted
vault. Reopen it using the new phrase and make a fresh backup. Previously
created backups still require their original phrase.

## Recovery notes

Use **New**, type a title, then choose **Recovery note** to store multiline
notes or disposable recovery codes. A note-only entry does not need a
password. Click **Save** before switching windows; hiding the note,
switching entries, losing window focus or locking clears the visible
editor and any unsaved note changes. Recovery notes are included in
encrypted backups and remain hidden by default when recovered. The note
editor does not automatically copy anything, but your desktop session can
observe what you see and type.

## NordPass password migration preview

Use only a disposable export while this build is under review. Keep NordPass
signed in and do not delete its original items. [NordPass Desktop can export
a CSV](https://support.nordpass.com/hc/en-us/articles/360007646477-How-to-export-passwords-from-NordPass).
**The CSV is plaintext.** Don't put it in a synced folder, repository, email,
or chat. Choose a private local directory before exporting, then restrict
the file and launch OmniVault with only that file mounted read-only:

```bash
chmod 600 -- "/private/local/path/nordpass.csv"
bash launch.sh --import-csv "/private/local/path/nordpass.csv"
```

Unlock the primary vault and choose **Preview NordPass import**. It shows
new, already saved, conflicting and unsupported counts without displaying
passwords. Choose **Import listed passwords** only if those counts make
sense. Existing entries are never overwritten. Password titles, usernames,
addresses, notes and folder names are preserved in the encrypted vault.
Imported notes are viewable with **Recovery note**. Imported folder names are preserved in the database but are not shown in a folder tree.
Cards, standalone notes, additional fields such as TOTP, and
[passkeys](https://support.nordpass.com/hc/en-us/articles/12984678202641-Passkeys-FAQs)
do not transfer through this importer. A passkey absent from the CSV cannot
be counted. Leave everything in NordPass and do not infer that a zero skip
count means an entire source vault was migrated.

After verifying recovery and entries with disposable data, remove any
staging CSV you no longer need. The app never deletes the CSV for you.

Development check: `.venv/bin/python -B -m unittest -v`. The crash drill kills a temporary Linux writer before and after atomic publication and checks that a complete encrypted vault remains. This is a process-kill test, not a power-loss or drive-failure test.
Release gates: independent code and dependency review, Wayland launch and
real input/lock verification on the target, interrupted writes, and tested
recovery from an encrypted copy. Do not make this the only copy of important
data. No production release is claimed.
