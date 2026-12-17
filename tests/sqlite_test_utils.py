"""Test-only SQLite context manager: commits/rolls back and always closes."""
from contextlib import contextmanager
import sqlite3

@contextmanager
def managed_sqlite(path):
    connection = sqlite3.connect(path)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
