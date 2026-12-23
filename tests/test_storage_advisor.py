"""Pengujian unit & API untuk modul Cold-Chain Storage & Shelf-Life Zoning 5 Sayuran Inti."""
import sqlite3
from fastapi.testclient import TestClient

from api.main import app
from core.models import Batch, ProductSKU
from core.storage_advisor import build_storage_plan, load_postharvest_catalog
from db.repository import SQLiteRepository, reset_repository_cache


def test_storage_plan_five_core_vegetables_and_ethylene_slotting():
    """Validasi parameter pascapanen 5 sayuran inti (Kubis, Wortel, Tomat, Cabai, Kentang) dari JSON resmi."""
    catalog = load_postharvest_catalog()
    assert len(catalog["komoditas"]) == 5

    batches = [
        Batch(id="T1", commodity="Tomat Roma", stock=100, grade="A", rsl=2, unit_cost=9000, warehouse_zone="Zona-3 Sedang", qc_status="Passed"),
        Batch(id="W1", commodity="Wortel Brastagi", stock=120, grade="A", rsl=6, unit_cost=8000, warehouse_zone="Zona-3 Sedang", qc_status="Passed"),
        Batch(id="KB1", commodity="Kubis Hijau", stock=150, grade="A", rsl=4, unit_cost=5000, warehouse_zone="Zona-1 Dingin", qc_status="Passed"),
        Batch(id="CB1", commodity="Cabai Merah", stock=90, grade="A", rsl=3, unit_cost=26000, warehouse_zone="Zona-2 Sejuk", qc_status="Passed"),
        Batch(id="KT1", commodity="Kentang Granola", stock=200, grade="A", rsl=10, unit_cost=11000, warehouse_zone="General", qc_status="Passed"),
        Batch(id="Q1", commodity="Kubis Hijau", stock=50, grade="C", rsl=1, unit_cost=4000, warehouse_zone="Zona-1 Dingin", qc_status="Quarantine"),
        Batch(id="FG1", commodity="Saus Sambal Tomat-Cabai 1kg", stock=300, grade="A", rsl=25, unit_cost=24000, material_type="FG", warehouse_zone="FG-Ambient", qc_status="Passed"),
        Batch(id="FG2", commodity="Paket Sayur Sop Fresh-Cut 1kg", stock=150, grade="A", rsl=6, unit_cost=16500, material_type="FG", warehouse_zone="Zona-1 Dingin", qc_status="Passed"),
        Batch(id="X1", commodity="Sayuran Baru Uji", stock=40, grade="B", rsl=5, unit_cost=9000, warehouse_zone="Ambient-1", qc_status="Passed"),
    ]
    plan = build_storage_plan(batches)
    by_id = {r.batch_id: r for r in plan.recommendations}

    assert plan.total_batches == 9
    assert plan.quarantine_count == 1
    assert plan.mismatch_count == 3  # W1 (di Zona-3), KT1 (General), X1 (Ambient vs Zona Sejuk)

    # Tomat segar (USDA HB 66 / UC Davis / Balitsa): 10-15°C, RH 90-95%, Producer, Zona 3, Critical -> Rak Depan
    assert by_id["T1"].temp_range_c == "10–15°C"
    assert by_id["T1"].humidity_rh == "90–95%"
    assert by_id["T1"].zona_id == "ZONA_3_SEDANG_PENGHASIL_ETILEN"
    assert by_id["T1"].ethylene_role == "Producer"
    assert by_id["T1"].scientific_name == "Solanum lycopersicum"
    assert "Rak Depan" in by_id["T1"].rack_position
    assert by_id["T1"].zone_status == "Sesuai"

    # Wortel (USDA HB 66): 0-1°C, RH 98-100%, Sensitive (isocoumarin), Zona 1, Safe -> Rak Belakang
    assert by_id["W1"].temp_range_c == "0–1°C"
    assert by_id["W1"].humidity_rh == "98–100%"
    assert by_id["W1"].zona_id == "ZONA_1_DINGIN_BEBAS_ETILEN"
    assert by_id["W1"].ethylene_role == "Sensitive"
    assert "isocoumarin" in by_id["W1"].shelf_life_note.lower()
    assert "Rak Belakang" in by_id["W1"].rack_position
    assert by_id["W1"].zone_status == "Pindah Zona"

    # Kubis Hijau: 0-1°C, RH 98-100%, Sensitive, Zona 1 -> Sesuai
    assert by_id["KB1"].temp_range_c == "0–1°C"
    assert by_id["KB1"].humidity_rh == "98–100%"
    assert by_id["KB1"].zone_status == "Sesuai"
    assert "Rak Tengah" in by_id["KB1"].rack_position

    # Cabai Merah: 7-10°C, Zona 2 -> Sesuai; Kentang Granola: 4-10°C, Zona 2
    assert by_id["CB1"].temp_range_c == "7–10°C"
    assert by_id["CB1"].zone_status == "Sesuai"
    assert by_id["KT1"].temp_range_c == "4–10°C"
    assert by_id["KT1"].zona_id == "ZONA_2_SEJUK"

    # Konflik etilen terdeteksi di Zona-3 Sedang (Tomat + Wortel)
    assert len(plan.ethylene_warnings) == 1
    assert "Tomat Roma" in plan.ethylene_warnings[0]
    assert "Wortel Brastagi" in plan.ethylene_warnings[0]

    # Produk olahan & kemasan sayur (Saus FG ambient & Fresh-Cut Zona 1) sesuai
    assert by_id["FG1"].temp_range_c == "18–25°C"
    assert by_id["FG1"].zone_status == "Sesuai"
    assert by_id["FG2"].temp_range_c == "0–2°C"
    assert by_id["FG2"].zone_status == "Sesuai"

    # Karantina QC wajib dipisahkan
    assert by_id["Q1"].zone_status == "Karantina QC"
    assert "Quarantine" in by_id["Q1"].ideal_zone
    assert "Karantina" in by_id["Q1"].rack_position


def test_api_storage_plan_endpoint():
    client = TestClient(app)
    payload = {
        "batches": [
            {"id": "B1", "commodity": "Tomat Roma", "stock": 100, "grade": "A", "rsl": 2, "unit_cost": 9000, "warehouse_zone": "Zona-1 Dingin"},
            {"id": "B2", "commodity": "Cabai Merah", "stock": 90, "grade": "A", "rsl": 3, "unit_cost": 26000, "warehouse_zone": "Zona-2 Sejuk"},
            {"id": "B3", "commodity": "Kubis Hijau", "stock": 110, "grade": "A", "rsl": 5, "unit_cost": 5000, "warehouse_zone": "Zona-1 Dingin"},
        ]
    }
    resp = client.post("/api/storage-plan", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_batches"] == 3
    assert len(data["ethylene_warnings"]) == 1
    assert data["recommendations"][0]["temp_range_c"] == "10–15°C"


def test_custom_sku_storage_profile_unit_matching():
    """Sayuran baru di Master SKU (DB) otomatis meng-override profil default."""
    custom_skus = [
        {
            "sku_code": "SKU-SAYUR-PAPRIKA",
            "name": "Paprika Kuning",
            "min_temp_c": 7.0,
            "max_temp_c": 10.0,
            "humidity_rh": "90–95%",
            "ideal_zone": "Zona 2: Sejuk Paprika (7–10°C)",
            "ethylene_role": "Sensitive",
            "storage_tip": "Simpan di krat berventilasi; jangan di bawah 7°C.",
            "shelf_life_note": "Menjaga tekstur renyah hingga 10 hari.",
        },
        {
            "sku_code": "SKU-SAYUR-BROKOLI",
            "name": "Brokoli Hijau",
            "min_temp_c": 1.5,
            "max_temp_c": 0.0,  # sengaja terbalik untuk uji normalisasi otomatis
            "ideal_zone": "",
            "humidity_rh": "",
            "ethylene_role": "InvalidRole",
            "storage_tip": "",
            "shelf_life_note": "",
        },
        {
            "sku_code": "SKU-NO-TEMP",
            "name": "Tanpa Profil Suhu",
            "min_temp_c": None,
            "max_temp_c": None,
        },
    ]
    batches = [
        Batch(id="P1", commodity="Paprika Kuning Segar", sku_code="SKU-SAYUR-PAPRIKA", stock=80, grade="A", rsl=5, unit_cost=28000, warehouse_zone="Zona 2: Sejuk Paprika"),
        Batch(id="P2", commodity="Paprika Kuning", stock=60, grade="A", rsl=3, unit_cost=28000, warehouse_zone="Zona-2 Sejuk"),
        Batch(id="P3", commodity="Paprika Kuning Grade B", stock=40, grade="B", rsl=2, unit_cost=22000, warehouse_zone="General"),
        Batch(id="N1", commodity="Brokoli Hijau", stock=50, grade="A", rsl=6, unit_cost=18000, warehouse_zone="General"),
    ]
    plan = build_storage_plan(batches, custom_skus=custom_skus)
    by_id = {r.batch_id: r for r in plan.recommendations}

    assert by_id["P1"].profile_source == "Master SKU (DB)"
    assert by_id["P1"].temp_range_c == "7–10°C"
    assert by_id["P1"].ideal_zone == "Zona 2: Sejuk Paprika (7–10°C)"
    assert by_id["P1"].ethylene_role == "Sensitive"
    assert by_id["P1"].zone_status == "Sesuai"

    assert by_id["P2"].profile_source == "Master SKU (DB)"
    assert by_id["P3"].profile_source == "Master SKU (DB)"
    assert by_id["P3"].zone_status == "Pindah Zona"

    assert by_id["N1"].profile_source == "Master SKU (DB)"
    assert by_id["N1"].temp_range_c == "0–1.5°C"
    assert by_id["N1"].ethylene_role == "Neutral"
    assert by_id["N1"].humidity_rh == "90–95%"


def test_api_custom_sku_crud_and_storage_plan_integration(tmp_path, monkeypatch):
    """Alur lengkap admin gudang: tambah sayur baru via /api/erp/skus -> langsung terbaca di /api/storage-plan."""
    monkeypatch.setenv("PANETRA_DB_BACKEND", "sqlite")
    monkeypatch.setenv("PANETRA_SQLITE_PATH", str(tmp_path / "custom_sku.db"))
    reset_repository_cache()

    client = TestClient(app)
    sku_payload = {
        "sku_code": "SKU-SAYUR-PAKCOY",
        "name": "Pakcoy Organik",
        "material_type": "RAW",
        "sector": "agro_dc",
        "uom": "kg",
        "standard_cost": 14000,
        "shelf_life_days": 6,
        "ideal_zone": "Zona 1: Dingin Daun (0–2°C)",
        "min_temp_c": 0.0,
        "max_temp_c": 2.0,
        "humidity_rh": "95–98%",
        "ethylene_role": "Sensitive",
        "storage_tip": "Bungkus plastik berlubang di Zona 1 (0–2°C), jauhkan dari tomat.",
        "shelf_life_note": "Menahan kelayuan daun hingga 6 hari.",
    }
    res_create = client.post("/api/erp/skus", json=sku_payload)
    assert res_create.status_code == 201
    assert res_create.json()["min_temp_c"] == 0.0
    assert res_create.json()["ethylene_role"] == "Sensitive"

    plan_res = client.post(
        "/api/storage-plan",
        json={
            "batches": [
                {"id": "PK1", "commodity": "Pakcoy Organik", "sku_code": "SKU-SAYUR-PAKCOY", "stock": 100, "grade": "A", "rsl": 4, "unit_cost": 14000, "warehouse_zone": "Zona-3 Sedang"},
                {"id": "TM1", "commodity": "Tomat Roma", "stock": 100, "grade": "A", "rsl": 3, "unit_cost": 9000, "warehouse_zone": "Zona-3 Sedang"},
            ]
        },
    )
    assert plan_res.status_code == 200
    plan = plan_res.json()
    pk = next(r for r in plan["recommendations"] if r["batch_id"] == "PK1")
    assert pk["profile_source"] == "Master SKU (DB)"
    assert pk["temp_range_c"] == "0–2°C"
    assert pk["ideal_zone"] == "Zona 1: Dingin Daun (0–2°C)"
    assert pk["ethylene_role"] == "Sensitive"
    assert len(plan["ethylene_warnings"]) == 1
    assert "Pakcoy Organik" in plan["ethylene_warnings"][0]

    inline_res = client.post(
        "/api/storage-plan",
        json={
            "batches": [{"id": "PK1", "commodity": "Pakcoy Organik", "sku_code": "SKU-SAYUR-PAKCOY", "stock": 100, "grade": "A", "rsl": 4, "unit_cost": 14000, "warehouse_zone": "Zona-1 Dingin"}],
            "skus": [{"sku_code": "SKU-SAYUR-PAKCOY", "name": "Pakcoy Organik", "min_temp_c": 1.0, "max_temp_c": 3.0, "ideal_zone": "Zona 1: Dingin (1–3°C)"}],
        },
    )
    assert inline_res.status_code == 200
    assert inline_res.json()["recommendations"][0]["temp_range_c"] == "1–3°C"

    del_res = client.delete("/api/erp/skus/SKU-SAYUR-PAKCOY")
    assert del_res.status_code == 200
    reset_repository_cache()


def test_sqlite_legacy_product_skus_auto_migration(tmp_path):
    """Database SQLite lama tanpa 7 kolom profil suhu otomatis dimigrasi aman saat startup."""
    db_file = tmp_path / "legacy_panetra.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        """
        CREATE TABLE product_skus (
            uuid_id TEXT PRIMARY KEY,
            sku_code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            material_type TEXT NOT NULL,
            sector TEXT NOT NULL DEFAULT 'manufacturing_fnb',
            uom TEXT NOT NULL DEFAULT 'kg',
            standard_cost REAL NOT NULL DEFAULT 0.0,
            shelf_life_days INTEGER NOT NULL DEFAULT 7,
            erp_external_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()

    repo = SQLiteRepository(str(db_file))
    saved = repo.upsert_sku(
        ProductSKU(
            sku_code="SKU-MIG-01",
            name="Buncis Baby",
            min_temp_c=4.0,
            max_temp_c=7.0,
            humidity_rh="95%",
            ideal_zone="Zona 2: Sejuk Buncis (4–7°C)",
            ethylene_role="Sensitive",
            storage_tip="Simpan 4–7°C agar tidak chilling injury.",
        )
    )
    assert saved["min_temp_c"] == 4.0
    assert saved["max_temp_c"] == 7.0
    assert saved["ideal_zone"] == "Zona 2: Sejuk Buncis (4–7°C)"
    assert saved["ethylene_role"] == "Sensitive"
