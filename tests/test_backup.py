from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.backup_database import create_backup


class DatabaseBackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.source = self.root / "merit.db"
        with sqlite3.connect(self.source) as connection:
            connection.execute("CREATE TABLE concepts (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
            connection.execute("INSERT INTO concepts(name) VALUES (?)", ("Example concept",))

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_backup_copies_database_and_passes_integrity_check(self) -> None:
        destination = self.root / "backups" / "merit-backup.db"
        created = create_backup(self.source, destination)
        self.assertEqual(created, destination.resolve())
        with sqlite3.connect(created) as connection:
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(
                connection.execute("SELECT name FROM concepts").fetchone()[0],
                "Example concept",
            )

    def test_backup_refuses_to_overwrite_existing_destination(self) -> None:
        destination = self.root / "existing.db"
        destination.write_text("keep this file", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            create_backup(self.source, destination)
        self.assertEqual(destination.read_text(encoding="utf-8"), "keep this file")

    def test_backup_rejects_same_source_and_destination(self) -> None:
        with self.assertRaises(ValueError):
            create_backup(self.source, self.source)

    def test_backup_rejects_missing_source(self) -> None:
        with self.assertRaises(FileNotFoundError):
            create_backup(self.root / "missing.db", self.root / "copy.db")


if __name__ == "__main__":
    unittest.main()
