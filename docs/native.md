# Build and test inside Voramnia

The overlay targets the **source/** directory from Voramnia Runtime Trial 12.
That archive had SHA-256
`98534905abbf30a63486992c3792c17cb65d2ee2d082f625a50f510788275a77`.
Use a separate copy; do not apply this to Synapse or a physical USB build.
The repository is not a full distribution of Voramnia.

From this repository, run:

```bash
bash integration/apply-to-trial12.sh /path/to/fresh/Trial-12/source
cd /path/to/fresh/Trial-12/source
make OMNIVAULT_PREVIEW=1 OMNIVAULT_SAVE_PREVIEW=1 VM_STORAGE=1
cp build/voramnia.img /tmp/omnivault-preview-normal.img
make OMNIVAULT_PREVIEW=1 OMNIVAULT_SAVE_PREVIEW=1 VM_STORAGE=1 OMNIVAULT_POWER_CUT=1
cp build/voramnia.img /tmp/omnivault-preview-cut.img
python3 tools/omnivault_save_gate.py \
  --image /tmp/omnivault-preview-normal.img \
  --cut-image /tmp/omnivault-preview-cut.img \
  --code /usr/share/OVMF/OVMF_CODE_4M.fd \
  --vars /usr/share/OVMF/OVMF_VARS_4M.fd \
  --evidence /tmp/omnivault-run-evidence
```

Requires Clang, lld-link, QEMU x86-64, matching OVMF, Python, and Python's
cryptography package for host fixtures and comparison tests. The special
cut build is test-only; it deliberately stops before publishing the next
save and must not be run with persistent user data. The release uses no
stop hook. Leave the three vault/VM build options unset to recover the
unmodified default build profile.

Run host tests from the integrated source folder:

```bash
bash tools/check_omnivault_host.sh
```

The VM gate exercises six isolated boots: a foreign disk (unchanged),
first save, a real QEMU process cut after the inactive tail was flushed,
read-only recovery, second clean save, and clean restart. An independent
host tool authenticates and decrypts test records and checks that cleartext
record titles do not appear in the disk image. All media are synthetic.
