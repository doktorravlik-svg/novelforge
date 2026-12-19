"""Verified SQLite backup and restore helpers for standalone NovelForge."""
import os
import sqlite3
import tempfile
from pathlib import Path


class BackupError(RuntimeError):
    pass


def _validate(path):
    connection = sqlite3.connect(str(path))
    try:
        result = connection.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise BackupError("SQLite integrity_check failed: %s" % (result[0] if result else "no result"))
        foreign = connection.execute("PRAGMA foreign_key_check").fetchall()
        if foreign:
            raise BackupError("SQLite foreign_key_check failed with %d violation(s)" % len(foreign))
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "meta" not in tables or "branches" not in tables:
            raise BackupError("file is not a NovelForge database")
        version = connection.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if not version:
            raise BackupError("NovelForge schema version marker is missing")
        return {"schema_version": version[0], "integrity": "ok", "foreign_key_violations": 0}
    except sqlite3.DatabaseError as exc:
        raise BackupError("backup is not a readable SQLite database: %s" % exc) from exc
    finally:
        connection.close()


def _copy_database(source, destination):
    src = sqlite3.connect(str(source))
    dst = sqlite3.connect(str(destination))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def create_backup(database_path, destination_path):
    """Create a consistent online backup using SQLite's backup API."""
    source = Path(database_path).expanduser().resolve()
    destination = Path(destination_path).expanduser().resolve()
    if source == destination:
        raise BackupError("backup destination must differ from the active database")
    if not source.is_file():
        raise BackupError("source database does not exist: %s" % source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=destination.name + ".", suffix=".tmp", dir=str(destination.parent))
    try:
        os.close(fd)
        _copy_database(source, temporary)
        validation = _validate(temporary)
        os.replace(temporary, destination)
        return {"path": str(destination), **validation}
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def restore_backup(database_path, backup_path, keep_current=True):
    """Validate a backup first, then atomically replace the database file."""
    target = Path(database_path).expanduser().resolve()
    source = Path(backup_path).expanduser().resolve()
    if source == target:
        raise BackupError("restore source must differ from the active database")
    if not source.is_file():
        raise BackupError("backup file does not exist: %s" % source)
    validation = _validate(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    if Path(str(target) + "-wal").exists() or Path(str(target) + "-shm").exists():
        raise BackupError("close all NovelForge processes; SQLite sidecars prevent safe restore")
    fd, temporary = tempfile.mkstemp(prefix=target.name + ".restore.", suffix=".tmp", dir=str(target.parent))
    try:
        os.close(fd)
        _copy_database(source, temporary)
        copied_validation = _validate(temporary)
        if copied_validation["schema_version"] != validation["schema_version"]:
            raise BackupError("restored copy schema version changed during copy")
        preserved = None
        if target.exists() and keep_current:
            preserved = target.with_name(target.name + ".pre-restore")
            counter = 1
            while preserved.exists():
                preserved = target.with_name(target.name + ".pre-restore.%d" % counter)
                counter += 1
            os.replace(str(target), str(preserved))
        elif target.exists():
            os.unlink(target)
        try:
            os.replace(temporary, target)
        except Exception:
            if preserved and preserved.exists() and not target.exists():
                os.replace(str(preserved), str(target))
            raise
        return {"path": str(target), "schema_version": copied_validation["schema_version"],
                "integrity": "ok", "foreign_key_violations": 0,
                "preserved_previous_database": str(preserved) if preserved else None}
    finally:
        try:
            os.unlink(temporary)
        except OSError:
            pass
