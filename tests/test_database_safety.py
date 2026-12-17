import os
import sqlite3
import stat
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
from sqlite_test_utils import managed_sqlite  # noqa: E402

from database_safety import (  # noqa: E402


    REQUIRED_COLUMNS, backup_database_before_migration, verify_database_integrity,
)


class DatabaseSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "legacy.sqlite3"

    def tearDown(self):
        self.temp.cleanup()

    def test_backup_before_schema_change_preserves_rows_and_is_private(self):
        with managed_sqlite(self.db) as con:
            con.execute("CREATE TABLE trades(id TEXT PRIMARY KEY, status TEXT)")
            con.execute("INSERT INTO trades VALUES('trade-1','OPEN')")
        backup = backup_database_before_migration(self.db)
        self.assertIsNotNone(backup)
        self.assertTrue(backup.exists())
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        with managed_sqlite(backup) as con:
            self.assertEqual(con.execute("SELECT id,status FROM trades").fetchone(), ("trade-1", "OPEN"))
            self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_no_backup_after_all_required_schema_is_present(self):
        with managed_sqlite(self.db) as con:
            for table, columns in REQUIRED_COLUMNS.items():
                column_sql = ", ".join(f'"{name}" TEXT' for name in sorted(columns))
                con.execute(f'CREATE TABLE "{table}" ({column_sql})')
            con.execute("INSERT INTO trades(id,status) VALUES('t1','OPEN')")
        self.assertIsNone(backup_database_before_migration(self.db))
        verify_database_integrity(self.db)

    def test_corrupt_database_refuses_backup(self):
        self.db.write_bytes(b"not a sqlite database")
        with self.assertRaises(sqlite3.DatabaseError):
            backup_database_before_migration(self.db)

    def test_missing_database_does_not_create_backup(self):
        self.assertIsNone(backup_database_before_migration(self.db))
        self.assertFalse(self.db.exists())


if __name__ == "__main__":
    unittest.main()
