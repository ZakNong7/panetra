import os
from typing import Dict, Optional
from dotenv import load_dotenv

# Muat variabel lingkungan dari .env di direktori root panetra/ jika tersedia
_BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
load_dotenv(os.path.join(_BASE_DIR, ".env"))


def get_db_settings() -> Dict[str, str]:
    """Ambil konfigurasi koneksi database dari environment variables secara aman."""
    sqlite_rel = os.environ.get("PANETRA_SQLITE_PATH", "data/panetra_local.db")
    sqlite_abs = sqlite_rel if os.path.isabs(sqlite_rel) else os.path.join(_BASE_DIR, sqlite_rel)
    return {
        "backend": os.environ.get("PANETRA_DB_BACKEND", "supabase").strip().lower(),
        "supabase_url": os.environ.get("SUPABASE_URL", "").strip(),
        "supabase_key": os.environ.get("SUPABASE_KEY", "").strip(),
        "supabase_service_role_key": os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
        "sqlite_path": sqlite_abs,
    }


def create_supabase_client(url: Optional[str] = None, key: Optional[str] = None):
    """Inisialisasi Supabase Python client menggunakan URL & key server-side."""
    from supabase import create_client

    settings = get_db_settings()
    target_url = (url or settings["supabase_url"]).strip()
    target_key = (key or settings["supabase_service_role_key"] or settings["supabase_key"]).strip()
    if not target_url or not target_key:
        raise ValueError("SUPABASE_URL dan SUPABASE_KEY/SERVICE_ROLE_KEY wajib diisi.")
    return create_client(target_url, target_key)
