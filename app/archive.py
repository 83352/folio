"""Backup helper runs under the service uid with both volumes mounted."""

import os
import sqlite3
import sys
import tarfile
from pathlib import Path


def pack(data, session, stream):
    with tarfile.open(fileobj=stream, mode="w|gz") as tar:
        for root, prefix in ((data, "academic"), (session, "device")):
            for file in sorted(root.rglob("*")):
                if file.is_file() and not file.is_symlink():
                    tar.add(
                        file,
                        arcname=str(Path(prefix) / file.relative_to(root)),
                        recursive=False,
                    )


def restore(data, session, stream):
    if any(data.iterdir()) or any(session.iterdir()):
        raise ValueError("Restore requires two empty volumes")
    roots = {"academic": data, "device": session}
    with tarfile.open(fileobj=stream, mode="r|gz") as tar:
        for member in tar:
            parts = Path(member.name).parts
            if (
                not member.isfile()
                or len(parts) < 2
                or parts[0] not in roots
                or ".." in parts
            ):
                raise ValueError("Invalid backup member")
            file = roots[parts[0]].joinpath(*parts[1:])
            file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with file.open("xb") as output:
                import shutil

                shutil.copyfileobj(tar.extractfile(member), output)
    if not (data / "academic.sqlite").exists():
        raise ValueError("Missing database")
    for path in [data / "academic.sqlite", *session.glob("*.sqlite")]:
        with sqlite3.connect(path) as conn:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Database integrity check failed")


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1] == "pack":
        pack(Path("/data"), Path("/session"), sys.stdout.buffer)
    elif sys.argv[1] == "restore":
        restore(Path("/data"), Path("/session"), sys.stdin.buffer)
    else:
        raise ValueError("Unknown action")
