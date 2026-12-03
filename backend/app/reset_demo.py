"""Safely replace the demo SQLite database with the original seed dataset."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import sys

from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from . import database, seed
from .config import settings
from .demo_lock import acquire_database_lock, database_file, release_database_lock

CONFIRMATION = "RESET INVOICEIQ DEMO"


def _remove_sidecars(path: Path):
    # Call only after every connection to this database has been closed.
    for suffix in ("-wal", "-shm"):
        sidecar = Path(str(path) + suffix)
        if sidecar.exists():
            sidecar.unlink()


def _consistent_backup(source_path: Path, backup_path: Path):
    source = sqlite3.connect(source_path, timeout=0)
    destination = None
    try:
        source.execute("PRAGMA busy_timeout=0")
        checkpoint = source.execute("PRAGMA wal_checkpoint(FULL)").fetchone()
        if checkpoint and checkpoint[0] != 0:
            raise RuntimeError("SQLite could not checkpoint its WAL. Close other database clients and retry.")
        destination = sqlite3.connect(backup_path)
        source.backup(destination)
        result = destination.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise RuntimeError(f"Backup integrity check failed: {result[0] if result else 'no result'}")
    finally:
        if destination is not None:
            destination.close()
        source.close()


def reset_demo_database():
    database_path = database_file(settings.database_url)
    if database_path is None:
        raise RuntimeError("Demo reset supports file-backed SQLite only. DATABASE_URL must point to a SQLite file.")
    database_path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f")
    temp_path = database_path.with_name(f".{database_path.stem}.reset-{timestamp}.db")
    backup_dir = database_path.parent / "backups"
    backup_path = backup_dir / f"{database_path.stem}-{timestamp}.db"

    lock = acquire_database_lock(settings.database_url)
    original_engine = database.engine
    original_seed_engine = seed.engine
    original_url = settings.database_url
    fresh_engine = None
    try:
        # A snapshot of the live database, including committed WAL pages, is made first.
        if database_path.exists():
            backup_dir.mkdir(parents=True, exist_ok=True)
            _consistent_backup(database_path, backup_path)

        # Prepare and seed a separate database so a failure leaves the original intact.
        temp_url = URL.create("sqlite", database=str(temp_path))
        fresh_engine = create_engine(temp_url, connect_args={"check_same_thread": False})
        settings.database_url = str(temp_url)
        database.SessionLocal.configure(bind=fresh_engine, autoflush=False, expire_on_commit=False)
        database.engine = fresh_engine
        seed.engine = fresh_engine
        seed.seed_database()
        fresh_engine.dispose()
        fresh_engine = None

        # No ORM or sqlite connection is open now; checkpoint and remove only stale sidecars.
        original_engine.dispose()
        if database_path.exists():
            connection = sqlite3.connect(database_path, timeout=0)
            try:
                checkpoint = connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                if checkpoint and checkpoint[0] != 0:
                    raise RuntimeError("Could not close/checkpoint the existing SQLite WAL; the database was not replaced.")
            finally:
                connection.close()
        _remove_sidecars(database_path)
        _remove_sidecars(temp_path)
        os.replace(temp_path, database_path)
        return backup_path if backup_path.exists() else None
    finally:
        if fresh_engine is not None:
            fresh_engine.dispose()
        database.engine = original_engine
        seed.engine = original_seed_engine
        settings.database_url = original_url
        database.SessionLocal.configure(bind=original_engine, autoflush=False, expire_on_commit=False)
        if temp_path.exists():
            temp_path.unlink()
        _remove_sidecars(temp_path)
        release_database_lock(lock)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Back up and reset InvoiceIQ's SQLite demo data.")
    parser.add_argument("--confirm", action="store_true", help="Required; also type the confirmation phrase when prompted.")
    args = parser.parse_args(argv)
    if not args.confirm:
        parser.error("reset requires --confirm and typing: " + CONFIRMATION)
    path = database_file(settings.database_url)
    if path is None:
        parser.error("DATABASE_URL must be a file-backed SQLite URL")
    print("InvoiceIQ demo reset will:")
    print(f"  • Create a timestamped backup beside {path} (if the database exists).")
    print("  • Replace the SQLite database with the original seeded vendors and purchase orders.")
    print("  • Keep uploaded PDF files; they will no longer have invoice rows after reset.")
    print("  • Refuse to continue while an InvoiceIQ process holds the database lock.")
    try:
        answer = input(f"Type {CONFIRMATION} to continue: ").strip()
    except EOFError:
        print("No interactive confirmation received; nothing changed.", file=sys.stderr)
        return 2
    if answer != CONFIRMATION:
        print("Confirmation did not match; nothing changed.", file=sys.stderr)
        return 2
    try:
        backup = reset_demo_database()
    except Exception as exc:
        print(f"Reset aborted: {exc}", file=sys.stderr)
        return 1
    print("Demo database reset and reseeded.")
    print(f"Database: {path}")
    print(f"Backup: {backup if backup else 'not needed; no database existed'}")
    print("Sample PDFs remain available in the configured storage directory.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
