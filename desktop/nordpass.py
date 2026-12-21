"""Read a supported NordPass password CSV without logging any row data."""
import csv
from dataclasses import dataclass
import hashlib
import io
import os
import stat

LIMIT = 4 * 1024 * 1024
ROW_LIMIT = 5000
REQUIRED = {"name", "username", "password"}
FIELDS = REQUIRED | {"url", "note", "folder", "type"}


@dataclass(frozen=True, repr=False)
class Row:
    title: str
    username: str
    password: str
    url: str
    note: str
    folder: str


class InvalidImport(ValueError):
    pass


def read_import(path):
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK |
                              os.O_CLOEXEC), "rb") as source:
            s = os.fstat(source.fileno())
            if (not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid() or
                    s.st_mode & 0o077 or s.st_nlink != 1 or not 0 < s.st_size <= LIMIT):
                raise InvalidImport("Use a private owner-only CSV under 4 MiB.")
            raw = source.read(LIMIT + 1)
            if len(raw) != s.st_size:
                raise InvalidImport("CSV changed or exceeded its size limit.")
        text = raw.decode("utf-8-sig")
        rows = csv.reader(io.StringIO(text, newline=""), strict=True)
        names = [n.strip().lower() for n in next(rows, [])]
        if not REQUIRED <= set(names) or len(names) != len(set(names)) or "" in names:
            raise InvalidImport("The CSV needs unique name, username and password columns.")
        logins, skipped = [], 0
        for number, values in enumerate(rows, 1):
            if number > ROW_LIMIT:
                raise InvalidImport("CSV exceeds the limit of 5,000 records.")
            if not values or not any(values):
                continue
            if len(names) != len(values):
                raise InvalidImport(f"CSV row {number} has the wrong number of fields.")
            d = dict(zip(names, values))
            if (not d["password"] or d.get("type", "").strip().lower() not in {"", "password", "login"}
                    or any(value for field, value in d.items() if field not in FIELDS)):
                skipped += 1
                continue
            values = [d.get(key, "") for key in ("name", "username", "password", "url", "note", "folder")]
            if (not values[0].strip() or
                    any(len(v) > cap or any(ord(c) < 32 and c not in "\t\r\n" for c in v)
                        for v, cap in zip(values, (256, 1024, 4096, 2048, 16384, 256)))):
                raise InvalidImport(f"CSV row {number} has an empty title or invalid field.")
            logins.append(Row(*values))
        return hashlib.sha256(raw).digest(), logins, skipped
    except (OSError, UnicodeError, csv.Error):
        raise InvalidImport("Couldn’t read the selected UTF-8 NordPass CSV.") from None


def plan(existing, incoming):
    def key(row):
        return row.folder.casefold(), row.title.casefold(), row.username, row.url

    seen = {}
    for row in existing:
        seen.setdefault(key(row), []).append(row)
    additions, repeats, conflicts = [], 0, 0
    for row in incoming:
        current = seen.get(key(row), [])
        if row in current:
            repeats += 1
        elif current:
            conflicts += 1
        else:
            additions.append(row)
            seen[key(row)] = [row]
    return additions, repeats, conflicts
