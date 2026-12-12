#!/usr/bin/env python3
"""Create a new, dedicated 1 MiB OmniVault demo disk. Never opens a device."""
from pathlib import Path
import argparse
import os
import struct

SECTOR = 512
SECTORS = 2048
MARKER = b"OVDEMO02" + struct.pack("<Q", SECTORS) + bytes(SECTOR - 16)

def create(path):
    # Exclusive create: an existing file or symlink is never overwritten.
    with Path(path).open("xb") as disk:
        disk.write(MARKER)
        disk.truncate(SECTOR * SECTORS)
        disk.flush()
        os.fsync(disk.fileno())

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    args = parser.parse_args()
    create(args.path)
