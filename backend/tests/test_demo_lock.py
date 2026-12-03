import pytest

from app.demo_lock import acquire_database_lock, release_database_lock


def test_active_database_lock_prevents_a_second_app_or_reset(tmp_path):
    url = f"sqlite:///{tmp_path / 'demo.db'}"
    first = acquire_database_lock(url)
    try:
        with pytest.raises(RuntimeError, match="already using this SQLite database"):
            acquire_database_lock(url)
    finally:
        release_database_lock(first)
    second = acquire_database_lock(url)
    release_database_lock(second)
