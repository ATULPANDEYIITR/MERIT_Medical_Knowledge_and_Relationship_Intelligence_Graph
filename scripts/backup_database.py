"""Create and verify a consistent online backup of the MERIT SQLite database."""
from __future__ import annotations

import argparse
import os
import sqlite3
import tempfile
import uuid
from contextlib import closing
from pathlib import Path


def create_backup(source_path: str | Path, destination_path: str | Path) -> Path:
    """Back up a live SQLite database without overwriting an existing destination."""
    source = Path(source_path).expanduser().resolve()
    destination = Path(destination_path).expanduser().resolve()

    if source == destination:
        raise ValueError("Source and destination must be different files.")
    if not source.is_file():
        raise FileNotFoundError(f"Source database does not exist: {source}")
    if destination.exists():
        raise FileExistsError(f"Backup destination already exists: {destination}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
    try:
        with closing(sqlite3.connect(str(source))) as source_connection:
            with closing(sqlite3.connect(str(temporary))) as destination_connection:
                source_connection.backup(destination_connection)
                result = destination_connection.execute("PRAGMA integrity_check").fetchone()
                if result is None or result[0] != "ok":
                    raise RuntimeError("SQLite integrity check failed for the backup.")
        # A same-directory hard link publishes atomically without replacing a racing destination.
        try:
            os.link(temporary, destination)
        except FileExistsError as exc:
            raise FileExistsError(f"Backup destination already exists: {destination}") from exc
        temporary.unlink()
        return destination
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a verified online backup of a MERIT SQLite database.")
    parser.add_argument("--source", default=os.getenv("MERIT_DB_PATH", "data/merit.db"),
                        help="Source SQLite database (default: MERIT_DB_PATH or data/merit.db).")
    parser.add_argument("--destination", required=True, help="New backup file path. Existing files are not overwritten.")
    args = parser.parse_args()

    try:
        backup = create_backup(args.source, args.destination)
    except (OSError, sqlite3.Error, RuntimeError, ValueError) as exc:
        parser.exit(1, f"Backup failed: {exc}\n")
    print(f"Created and verified backup: {backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
