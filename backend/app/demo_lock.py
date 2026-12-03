"""Single-process lock shared by the demo API and its reset command (SQLite only)."""
import os
from pathlib import Path
from sqlalchemy.engine import make_url


def database_file(database_url: str) -> Path | None:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        return None
    return Path(url.database).expanduser().resolve()


def lock_file_path(database_url: str) -> Path | None:
    path = database_file(database_url)
    return path.with_name(path.name + ".demo.lock") if path else None


def acquire_database_lock(database_url: str):
    """Acquire a non-blocking OS lock; an open handle keeps it held until shutdown."""
    path = lock_file_path(database_url)
    if path is None:
        return None
    import fcntl

    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        handle.close()
        raise RuntimeError(f"InvoiceIQ is already using this SQLite database ({path}). Stop the app before resetting or starting another copy.") from exc
    handle.seek(0)
    handle.truncate()
    handle.write(f"pid={os.getpid()}\n")
    handle.flush()
    return handle


def release_database_lock(handle):
    if handle is None:
        return
    import fcntl
    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    handle.close()
