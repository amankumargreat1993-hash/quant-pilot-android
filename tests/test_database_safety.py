import os
import sqlite3
import stat
import sys
import tempfile
import unittest
from subprocess import CompletedProcess
from unittest.mock import patch
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
from sqlite_test_utils import managed_sqlite  # noqa: E402

from database_safety import (  # noqa: E402


    REQUIRED_COLUMNS, backup_database_before_migration, verify_database_integrity,
    verify_private_backup_permissions, _apply_private_backup_permissions,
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
        self.assertTrue(verify_private_backup_permissions(backup))
        if os.name != "nt":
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


    def test_windows_private_acl_disables_inheritance_and_grants_only_trusted_principals(self):
        sample = self.db.with_name("backup.bak")
        sample.write_bytes(b"test")
        identity = "DELL\\Aman"
        mocked = [
            CompletedProcess(["icacls", str(sample)], 0, "Successfully processed 1 files;", ""),
            CompletedProcess(["icacls", str(sample)], 0,
                identity + ":(F)\nS-1-5-18:(F)\nS-1-5-32-544:(F)\n", ""),
        ]
        with patch("database_safety._is_windows", return_value=True), \
             patch("database_safety._windows_identity", return_value=identity), \
             patch("database_safety.subprocess.run", side_effect=mocked) as run:
            _apply_private_backup_permissions(sample)
        self.assertEqual(run.call_count, 2)
        acl_command = run.call_args_list[0].args[0]
        self.assertIn("/inheritance:r", acl_command)
        self.assertIn("/grant:r", acl_command)
        self.assertIn(f"{identity}:(F)", acl_command)
        self.assertIn("*S-1-5-18:(F)", acl_command)
        self.assertIn("*S-1-5-32-544:(F)", acl_command)



if __name__ == "__main__":
    unittest.main()
