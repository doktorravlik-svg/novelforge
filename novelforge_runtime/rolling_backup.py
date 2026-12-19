"""Rolling Backups (Phase 6 slice 7, Plan.md p. 299).

Keeps the last ``KEEP`` verified database snapshots in ``data/backups/``
next to the live database. Two triggers:

* ``first_run_of_day`` — at server startup in ``cli.py serve`` (background,
  fail-soft: a failure is recorded in diagnostics and never blocks launch);
* ``destructive`` — before cherry-pick (p. 307, not yet implemented) and
  the future Find & Replace mass replace: ``ensure_rolling_backup_for``
  raises :class:`RollingBackupUnavailable`, which callers must surface as
  an explicit warning with a cancel option.

Rotation only ever touches files matching this module's own naming scheme
inside the backups directory; the live database, its ``-wal``/``-shm``
sidecars and any ``.pre-restore`` file (written by ``restore_backup``) are
never touched. This directory is local noise and stays out of git
(``.gitignore`` covers ``data/backups/``).
"""

import re
import threading
from datetime import datetime
from pathlib import Path

from .backup import BackupError, create_backup

KEEP = 5
_PREFIX = "novelforge-"
_SUFFIX = ".db"
_SNAPSHOT_RE = re.compile(
    r"^novelforge-(\d{8})-(\d{6})-([a-z0-9_]+)(?:-([a-z0-9_.-]+))?\.db$")

_LOCK = threading.Lock()


class RollingBackupUnavailable(RuntimeError):
    """A required pre-destructive snapshot could not be created."""


def backups_dir(database_path):
    """``data/backups/`` next to the live database file."""
    return Path(database_path).expanduser().resolve().parent / "backups"


def _safe_token(value):
    token = re.sub(r"[^a-z0-9_.-]+", "-", str(value or "").strip().lower())
    return token.strip("-.")[:64]


def snapshot_name(trigger, branch_uid=None, when=None):
    when = when or datetime.now()
    parts = [_PREFIX + when.strftime("%Y%m%d-%H%M%S") + "-" + _safe_token(trigger)]
    branch = _safe_token(branch_uid)
    if branch:
        parts.append("-" + branch)
    return "".join(parts) + _SUFFIX


def list_snapshots(directory):
    """Snapshot paths in ``directory``, oldest first (by embedded timestamp)."""
    directory = Path(directory)
    if not directory.is_dir():
        return []
    found = []
    for entry in directory.iterdir():
        match = _SNAPSHOT_RE.match(entry.name)
        if entry.is_file() and match:
            found.append((match.group(1) + match.group(2), entry))
    found.sort(key=lambda item: item[0])
    return [entry for _stamp, entry in found]


def _parse_day(name):
    match = _SNAPSHOT_RE.match(name)
    return match.group(1) if match else None


def _rotate(directory, keep=KEEP):
    """Delete oldest snapshots beyond ``keep``; only our own naming scheme."""
    snapshots = list_snapshots(directory)
    excess = len(snapshots) - max(0, int(keep))
    removed = []
    for entry in snapshots[:excess] if excess > 0 else []:
        try:
            entry.unlink()
            removed.append(str(entry))
        except OSError:
            pass
    return removed


def create_rolling_snapshot(database_path, trigger, branch_uid=None,
                            keep=KEEP, when=None):
    """Create one verified snapshot and rotate; returns the snapshot dict."""
    directory = backups_dir(database_path)
    destination = directory / snapshot_name(trigger, branch_uid, when=when)
    with _LOCK:
        result = create_backup(database_path, destination)
        removed = _rotate(directory, keep=keep)
    result["trigger"] = _safe_token(trigger)
    result["removed"] = removed
    return result


def ensure_daily_snapshot(database_path, diagnostics=None, when=None):
    """First-run-of-the-day snapshot; fail-soft, returns a status dict.

    Creates a ``first_run_of_day`` snapshot only when no snapshot dated
    today exists yet. Any failure is recorded in diagnostics (when given)
    and reported as ``{"created": False, "error": ...}`` — never raised,
    so server startup is never blocked.
    """
    today = (when or datetime.now()).strftime("%Y%m%d")
    try:
        if not Path(database_path).expanduser().resolve().is_file():
            raise BackupError("source database does not exist")
        directory = backups_dir(database_path)
        for entry in list_snapshots(directory):
            if _parse_day(entry.name) == today:
                return {"created": False, "reason": "daily_snapshot_exists",
                        "path": str(entry)}
        result = create_rolling_snapshot(
            database_path, "first_run_of_day", when=when)
        if diagnostics is not None:
            diagnostics.record("rolling_backup_created", result_kind="daily")
        return {"created": True, "path": result["path"],
                "removed": result.get("removed", [])}
    except Exception as exc:  # fail-soft by contract
        if diagnostics is not None:
            try:
                diagnostics.record("rolling_backup_failed", result_kind="daily")
            except Exception:
                pass
        return {"created": False, "reason": "snapshot_failed",
                "error": type(exc).__name__}


def ensure_rolling_backup_for(database_path, trigger, branch_uid=None,
                              diagnostics=None):
    """Pre-destructive gate: snapshot now or raise RollingBackupUnavailable.

    Callers must treat the exception as a hard stop: warn the author
    explicitly and offer to cancel the destructive operation.
    """
    try:
        return create_rolling_snapshot(database_path, trigger,
                                       branch_uid=branch_uid)
    except (BackupError, OSError) as exc:
        if diagnostics is not None:
            try:
                diagnostics.record("rolling_backup_failed", result_kind="destructive")
            except Exception:
                pass
        raise RollingBackupUnavailable(
            "rolling backup before %s failed (%s); refusing the destructive "
            "operation without a snapshot" % (trigger, type(exc).__name__)) from exc


def start_daily_snapshot_thread(database_path, diagnostics=None):
    """Run :func:`ensure_daily_snapshot` in a daemon thread; returns it."""
    thread = threading.Thread(
        target=ensure_daily_snapshot,
        kwargs={"database_path": database_path, "diagnostics": diagnostics},
        name="rolling-backup-daily", daemon=True)
    thread.start()
    return thread
