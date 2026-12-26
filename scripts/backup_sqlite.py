"""Create and rotate consistent SQLite snapshots while CineSniper is running."""

import argparse
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


BACKUP_NAME = re.compile(r"cinesniper-\d{8}T\d{6}\.\d{6}Z\.sqlite3")


def backup(database: Path, directory: Path, keep: int) -> Path:
    database = database.resolve(strict=True)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    destination = directory / f"cinesniper-{stamp}.sqlite3"

    # Write the snapshot to a private temporary file on the destination volume.
    with tempfile.NamedTemporaryFile(dir=directory, prefix=".cinesniper-", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with (
            closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as source,
            closing(sqlite3.connect(temporary)) as target,
        ):
            source.backup(target)
            if target.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise sqlite3.DatabaseError("Backup failed SQLite integrity check")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)

    snapshots = sorted(
        (
            path
            for path in directory.iterdir()
            if BACKUP_NAME.fullmatch(path.name) and path.is_file() and not path.is_symlink()
        ),
        reverse=True,
    )
    for expired in snapshots[keep:]:
        expired.unlink(missing_ok=True)
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--keep", type=int, default=7, help="Number of snapshots to retain (default: 7)")
    args = parser.parse_args()
    if args.keep < 1:
        parser.error("--keep must be at least 1")
    print(backup(args.database, args.directory, args.keep))


if __name__ == "__main__":
    main()
