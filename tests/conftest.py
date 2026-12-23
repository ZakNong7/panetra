import os
import sys
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from db.repository import reset_repository_cache


@pytest.fixture(autouse=True)
def isolated_test_db(tmp_path, monkeypatch):
    """Gunakan database SQLite sementara per-test agar terisolasi dan aman."""
    db_file = tmp_path / "test_panetra.db"
    monkeypatch.setenv("PANETRA_DB_BACKEND", "sqlite")
    monkeypatch.setenv("PANETRA_SQLITE_PATH", str(db_file))
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    reset_repository_cache()
    yield db_file
    reset_repository_cache()
