"""Regression: SQLiteStore must recover after a failed COMMIT.

A COMMIT that raises (e.g. SQLITE_BUSY) leaves the SQLite transaction open on
the shared connection. The store must roll it back and release its lock so the
next begin() succeeds instead of failing with
"cannot start a transaction within a transaction".
"""
import sqlite3

from novelforge_adapter.common import SQLiteStore


def test_failed_commit_rolls_back_and_keeps_store_usable(tmp_path):
    store = SQLiteStore(str(tmp_path / "recovery.db"))
    store.script("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    store.script("INSERT INTO t (v) VALUES ('seed')")

    store.begin()
    store.exec("INSERT INTO t (v) VALUES ('pending')")

    real_conn = store.conn

    class _FailCommitProxy:
        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def commit(self):
            raise sqlite3.OperationalError("simulated commit failure")

    store.conn = _FailCommitProxy(real_conn)
    try:
        store.commit()
    except sqlite3.OperationalError:
        pass
    else:
        raise AssertionError("commit() should propagate the OperationalError")
    finally:
        store.conn = real_conn

    # The failed transaction must have been rolled back: 'pending' is gone.
    rows = [r["v"] for r in store.query("SELECT v FROM t ORDER BY id")]
    assert rows == ["seed"], rows

    # And the store must be usable again (no lingering open transaction/lock).
    store.begin()
    store.exec("INSERT INTO t (v) VALUES ('after')")
    store.commit()
    rows = [r["v"] for r in store.query("SELECT v FROM t ORDER BY id")]
    assert rows == ["seed", "after"], rows

    store.close()


def test_failed_commit_and_rollback_never_deadlocks(tmp_path):
    """Even if both COMMIT and ROLLBACK raise, the lock must be released.

    The release lives in a finally block, so a failing rollback cannot leave
    the store locked forever.
    """
    store = SQLiteStore(str(tmp_path / "deadlock.db"))
    store.script("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    store.begin()
    store.exec("INSERT INTO t (v) VALUES ('pending')")

    real_conn = store.conn

    class _FailAllProxy:
        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def commit(self):
            raise sqlite3.OperationalError("simulated commit failure")

        def rollback(self):
            raise sqlite3.OperationalError("simulated rollback failure")

    store.conn = _FailAllProxy(real_conn)
    try:
        store.commit()
    except sqlite3.OperationalError:
        pass
    else:
        raise AssertionError("commit() should propagate the OperationalError")
    finally:
        store.conn = real_conn

    # The lock must have been released even though rollback also failed.
    # (The connection itself is left with a dangling transaction, which is an
    # unrecoverable DB-level failure, but the store must not deadlock.)
    assert store.lock.acquire(timeout=1), "lock leaked after failed commit+rollback"
    store.lock.release()

    store.close()