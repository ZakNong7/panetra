import sys
import os
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from api.main import app

client = TestClient(app)


def test_api_health():
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "healthy"
    assert data["db_backend"] == "sqlite"


def test_api_sample_data():
    res = client.get("/api/sample-data")
    assert res.status_code == 200
    data = res.json()
    assert "batches" in data
    assert "orders" in data
    assert len(data["batches"]) == 18
    assert len(data["orders"]) == 12

    mfg_res = client.get("/api/sample-data?mode=manufacturing_fnb")
    assert mfg_res.status_code == 200
    mfg = mfg_res.json()
    assert mfg["sector_mode"] == "manufacturing_fnb"
    assert len(mfg["boms"]) == 3
    assert len(mfg["work_orders"]) == 3


def test_api_optimize():
    sample_res = client.get("/api/sample-data")
    payload = sample_res.json()

    res = client.post("/api/optimize", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["solver_status"] == "Optimal"
    assert data["total_revenue"] > 0
    assert len(data["allocations"]) > 0
    assert data["value_protected"] > 0
    assert data["session_id"] is not None


def test_api_re_optimize():
    sample_res = client.get("/api/sample-data")
    payload = sample_res.json()
    payload["locked_allocations"] = {"B01_C01": 200}

    res = client.post("/api/re-optimize", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["solver_status"] == "Optimal"

    modified_items = [a for a in data["allocations"] if a["batch_id"] == "B01" and a["customer_id"] == "C01"]
    assert len(modified_items) == 1
    assert modified_items[0]["quantity"] == 200
    assert modified_items[0]["status"] == "Modified"


def test_api_upload_manifest():
    csv_content = """batch_id,commodity,stock,grade,rsl,unit_cost,unit_weight_kg,unit_volume_m3,visual_condition,sector_mode,sku_code,lot_number,qc_status
B99,Tomat Cherry,500,A,5,12000,1.0,0.002,Fresh,manufacturing_fnb,SKU-RM-TOM,LOT-99,Passed
"""
    files = {"file": ("test_inventory.csv", csv_content, "text/csv")}
    res = client.post("/api/upload-manifest", files=files)
    assert res.status_code == 200
    data = res.json()
    assert data["count"] == 1
    assert data["saved_to_db"] is True
    assert data["batches"][0]["id"] == "B99"
    # Upload ulang file yang sama tidak boleh menggandakan baris (upsert idempoten)
    assert client.post("/api/upload-manifest", files={"file": ("test_inventory.csv", csv_content, "text/csv")}).status_code == 200
    assert len(client.get("/api/batches").json()["batches"]) == 1

    # replace_existing=True mengganti batch lama di sektor yang sama tanpa sisa data lama
    csv_replace = """batch_id,commodity,stock,grade,rsl,unit_cost,sector_mode,lot_number
B100,Cabai Hijau,200,A,6,15000,manufacturing_fnb,LOT-100
"""
    res_rep = client.post("/api/upload-manifest?replace_existing=true", files={"file": ("rep.csv", csv_replace, "text/csv")})
    assert res_rep.status_code == 200
    all_batches = client.get("/api/batches").json()["batches"]
    assert len(all_batches) == 1 and all_batches[0]["id"] == "B100"

    # Uji negatif: duplikat batch_id / lot_number dalam CSV ditolak HTTP 400
    dup_id = "id,commodity,stock,grade,rsl,unit_cost\nB1,A,10,A,5,1000\nB1,B,20,A,5,1000\n"
    assert client.post("/api/upload-manifest", files={"file": ("dup.csv", dup_id, "text/csv")}).status_code == 400
    dup_lot = "id,commodity,stock,grade,rsl,unit_cost,lot_number\nB1,A,10,A,5,1000,L1\nB2,B,20,A,5,1000,L1\n"
    assert client.post("/api/upload-manifest", files={"file": ("duplot.csv", dup_lot, "text/csv")}).status_code == 400
    bad_files = {"file": ("bad.csv", "wrong_col\n123\n", "text/csv")}
    assert client.post("/api/upload-manifest", files=bad_files).status_code == 400
    empty_id = {"file": ("empty.csv", "id,commodity,stock,grade,rsl,unit_cost\n,Tomat,10,A,5,1000\n", "text/csv")}
    assert client.post("/api/upload-manifest", files=empty_id).status_code == 400


def test_api_upload_orders():
    csv_content = """customer_id,name,commodity,channel,demand,min_grade,min_rsl,price_per_unit,anti_rejection_threshold,penalty_unmet
C99,Resto Rasa Nusantara,Tomat Cherry,Horeca,250,B,2,16000,0.5,2000
"""
    files = {"file": ("test_orders.csv", csv_content, "text/csv")}
    res = client.post("/api/upload-orders", files=files)
    assert res.status_code == 200
    data = res.json()
    assert data["count"] == 1
    assert data["saved_to_db"] is True
    assert data["orders"][0]["id"] == "C99"
    assert data["orders"][0]["demand"] == 250

    # Replace existing & anti-duplicate checks
    csv_rep = "customer_id,name,commodity,demand,price_per_unit\nC100,Toko Baru,Tomat,120,18000\n"
    assert client.post("/api/upload-orders?replace_existing=true", files={"file": ("rep_o.csv", csv_rep, "text/csv")}).status_code == 200
    all_orders = client.get("/api/orders").json()["orders"]
    assert len(all_orders) == 1 and all_orders[0]["id"] == "C100"

    dup_order = "id,name,commodity,demand,price_per_unit\nC1,A,Tomat,10,1000\nC1,B,Tomat,20,1000\n"
    assert client.post("/api/upload-orders", files={"file": ("dup_o.csv", dup_order, "text/csv")}).status_code == 400
    bad_files = {"file": ("bad.csv", "bad\n0\n", "text/csv")}
    assert client.post("/api/upload-orders", files=bad_files).status_code == 400
    empty_id = {"file": ("empty.csv", "id,name,commodity,demand,price_per_unit\n,Toko,Tomat,10,1000\n", "text/csv")}
    assert client.post("/api/upload-orders", files=empty_id).status_code == 400


def test_api_benchmark():
    res = client.get("/api/benchmark")
    assert res.status_code == 200
    data = res.json()
    assert data["comparison"]["value_protected_rp"] > 0

    res_mfg = client.get("/api/benchmark?mode=manufacturing_fnb")
    assert res_mfg.status_code == 200
    mfg = res_mfg.json()
    assert mfg["mode"] == "manufacturing_fnb"
    assert mfg["comparison"]["value_protected_rp"] > 0


def test_api_crud_batches_and_orders_lifecycle():
    """TC-API-08: Uji lengkap CRUD Create, Read, Update, Delete untuk /api/batches dan /api/orders termasuk 404/400/422."""
    # Create Batch
    b_payload = {
        "id": "LOT-API-1",
        "commodity": "Puree Apel",
        "sku_code": "SKU-APEL",
        "lot_number": "LOT-001",
        "material_type": "RAW",
        "sector_mode": "manufacturing_fnb",
        "stock": 300,
        "grade": "A",
        "rsl": 4,
        "unit_cost": 14000,
        "qc_status": "Passed",
    }
    assert client.post("/api/batches", json=b_payload).status_code == 201
    assert client.get("/api/batches").json()["batches"][0]["id"] == "LOT-API-1"
    assert client.get("/api/batches/LOT-API-1").json()["stock"] == 300

    # Update Batch
    b_payload["stock"] = 220
    assert client.put("/api/batches/LOT-API-1", json=b_payload).status_code == 200
    assert client.get("/api/batches/LOT-API-1").json()["stock"] == 220
    assert client.put("/api/batches/WRONG-ID", json=b_payload).status_code == 400
    b_missing = dict(b_payload, id="MISSING")
    assert client.put("/api/batches/MISSING", json=b_missing).status_code == 404

    # Delete Batch
    assert client.delete("/api/batches/LOT-API-1").status_code == 200
    assert client.get("/api/batches/LOT-API-1").status_code == 404
    assert client.delete("/api/batches/LOT-API-1").status_code == 404

    # Create/Update/Delete Order + Negative Pydantic Validation (422)
    invalid_order = {"id": "BAD", "name": "X", "commodity": "Y", "channel": "Horeca", "demand": -5, "min_grade": "A", "min_rsl": 1, "price_per_unit": 1000}
    assert client.post("/api/orders", json=invalid_order).status_code == 422

    o_payload = {"id": "ORD-API-1", "name": "PT Sinar", "commodity": "Puree Apel", "channel": "OEM Manufacturing", "demand": 150, "min_grade": "B", "min_rsl": 2, "price_per_unit": 22000}
    assert client.post("/api/orders", json=o_payload).status_code == 201
    assert len(client.get("/api/orders").json()["orders"]) == 1
    o_payload["demand"] = 180
    assert client.put("/api/orders/ORD-API-1", json=o_payload).json()["demand"] == 180
    assert client.put("/api/orders/MISMATCH", json=o_payload).status_code == 400
    assert client.put("/api/orders/NOPE", json=dict(o_payload, id="NOPE")).status_code == 404
    assert client.delete("/api/orders/ORD-API-1").status_code == 200
    assert client.get("/api/orders/ORD-API-1").status_code == 404
    assert client.delete("/api/orders/ORD-API-1").status_code == 404


def test_api_crud_manufacturing_erp_endpoints():
    """TC-API-09: Uji lengkap endpoint CRUD Manufaktur ERP (SKUs, BOMs, Work Centers, Work Orders, Fleet)."""
    sku = {"sku_code": "SKU-TEST-1", "name": "Ekstrak Stroberi", "material_type": "RAW", "standard_cost": 19000, "shelf_life_days": 5}
    assert client.post("/api/erp/skus", json=sku).status_code == 201
    assert len(client.get("/api/erp/skus").json()["skus"]) == 1
    sku["name"] = "Ekstrak Stroberi Grade A"
    assert client.put("/api/erp/skus/SKU-TEST-1", json=sku).status_code == 200
    assert client.put("/api/erp/skus/BAD", json=sku).status_code == 400
    assert client.put("/api/erp/skus/NONE", json=dict(sku, sku_code="NONE")).status_code == 404

    bom = {
        "bom_code": "BOM-STR-1",
        "name": "Selai Stroberi",
        "finished_sku_code": "SKU-FG-STR",
        "lines": [{"component_sku_code": "SKU-TEST-1", "component_name": "Ekstrak Stroberi", "qty_per_unit": 0.5}],
    }
    assert client.post("/api/erp/boms", json=bom).status_code == 201
    assert len(client.get("/api/erp/boms").json()["boms"]) == 1
    assert client.put("/api/erp/boms/BOM-STR-1", json=bom).status_code == 200
    assert client.put("/api/erp/boms/BAD", json=bom).status_code == 400
    assert client.put("/api/erp/boms/NONE", json=dict(bom, bom_code="NONE")).status_code == 404

    wc = {"code": "LINE-STR", "name": "Line Selai", "max_hours_per_shift": 8.0, "max_capacity_kg_per_shift": 3000.0}
    assert client.post("/api/erp/work-centers", json=wc).status_code == 201
    assert len(client.get("/api/erp/work-centers").json()["work_centers"]) == 1

    wo = {"wo_number": "WO-STR-1", "bom_code": "BOM-STR-1", "target_sku_code": "SKU-FG-STR", "target_product_name": "Selai Stroberi", "work_center_code": "LINE-STR", "target_qty": 100, "production_value_per_unit": 25000}
    assert client.post("/api/erp/work-orders", json=wo).status_code == 201
    assert client.get("/api/erp/work-orders/WO-STR-1").json()["target_qty"] == 100
    wo["target_qty"] = 150
    assert client.put("/api/erp/work-orders/WO-STR-1", json=wo).json()["target_qty"] == 150
    assert client.put("/api/erp/work-orders/BAD", json=wo).status_code == 400
    assert client.put("/api/erp/work-orders/NONE", json=dict(wo, wo_number="NONE")).status_code == 404
    assert len(client.get("/api/erp/work-orders").json()["work_orders"]) == 1

    assert client.put("/api/fleet", json={"max_weight_kg": 4500.0, "max_volume_m3": 14.0}).json()["max_weight_kg"] == 4500.0
    assert client.get("/api/fleet").json()["max_weight_kg"] == 4500.0

    assert client.delete("/api/erp/work-orders/WO-STR-1").status_code == 200
    assert client.delete("/api/erp/work-orders/WO-STR-1").status_code == 404
    assert client.delete("/api/erp/work-centers/LINE-STR").status_code == 200
    assert client.delete("/api/erp/work-centers/LINE-STR").status_code == 404
    assert client.delete("/api/erp/boms/BOM-STR-1").status_code == 200
    assert client.delete("/api/erp/boms/BOM-STR-1").status_code == 404
    assert client.delete("/api/erp/skus/SKU-TEST-1").status_code == 200
    assert client.delete("/api/erp/skus/SKU-TEST-1").status_code == 404


def test_api_seed_optimize_manufacturing_and_history():
    """TC-API-10: Seed dataset Manufaktur ERP ke DB, eksekusi /api/optimize, cek /api/history, dan approval status."""
    seed_res = client.post("/api/seed/manufacturing_fnb")
    assert seed_res.status_code == 200
    assert seed_res.json()["counts"]["work_orders"] == 3

    sample_mfg = client.get("/api/sample-data?mode=manufacturing_fnb").json()
    opt_res = client.post("/api/optimize", json=sample_mfg)
    assert opt_res.status_code == 200
    opt_data = opt_res.json()
    assert opt_data["sector_mode"] == "manufacturing_fnb"
    assert opt_data["work_orders_fulfilled_units"] == 1700
    assert opt_data["qc_blocked_units"] == 300

    sid = opt_data["session_id"]
    hist = client.get("/api/history").json()
    assert len(hist["sessions"]) >= 1

    detail = client.get(f"/api/history/{sid}").json()
    assert detail["id"] == sid
    assert client.get("/api/history/not-found").status_code == 404

    first_alloc = detail["allocations"][0]
    patch_res = client.patch(
        f"/api/history/{sid}/allocations/{first_alloc['batch_id']}/{first_alloc['customer_id']}",
        json={"status": "Approved"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "Approved"
    assert client.patch(f"/api/history/{sid}/allocations/NONE/NONE", json={"status": "Approved"}).status_code == 404
