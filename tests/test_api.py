import pytest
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

def test_api_sample_data():
    res = client.get("/api/sample-data")
    assert res.status_code == 200
    data = res.json()
    assert "batches" in data
    assert "orders" in data
    assert len(data["batches"]) == 18
    assert len(data["orders"]) == 12

def test_api_optimize():
    sample_res = client.get("/api/sample-data")
    payload = sample_res.json()

    res = client.post("/api/optimize", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["solver_status"] == "Optimal"
    assert data["total_revenue"] > 0
    assert len(data["allocations"]) > 0
    assert "value_protected" in data
    assert data["value_protected"] > 0

def test_api_re_optimize():
    sample_res = client.get("/api/sample-data")
    payload = sample_res.json()
    payload["locked_allocations"] = {"B01_C01": 200}

    res = client.post("/api/re-optimize", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["solver_status"] == "Optimal"
    
    # Check that locked allocation is marked Modified
    modified_items = [a for a in data["allocations"] if a["batch_id"] == "B01" and a["customer_id"] == "C01"]
    assert len(modified_items) == 1
    assert modified_items[0]["quantity"] == 200
    assert modified_items[0]["status"] == "Modified"

def test_api_upload_manifest():
    csv_content = """id,commodity,stock,grade,rsl,unit_cost,unit_weight_kg,unit_volume_m3,visual_condition
B99,Tomat Cherry,500,A,5,12000,1.0,0.002,Fresh
"""
    files = {"file": ("test_inventory.csv", csv_content, "text/csv")}
    res = client.post("/api/upload-manifest", files=files)
    assert res.status_code == 200
    data = res.json()
    assert data["count"] == 1
    assert data["batches"][0]["id"] == "B99"

def test_api_upload_orders():
    csv_content = """id,name,commodity,channel,demand,min_grade,min_rsl,price_per_unit,anti_rejection_threshold,penalty_unmet
C99,Resto Rasa Nusantara,Tomat Cherry,Horeca,250,B,2,16000,0.5,2000
"""
    files = {"file": ("test_orders.csv", csv_content, "text/csv")}
    res = client.post("/api/upload-orders", files=files)
    assert res.status_code == 200
    data = res.json()
    assert data["count"] == 1
    assert data["orders"][0]["id"] == "C99"
    assert data["orders"][0]["demand"] == 250

def test_api_benchmark():
    res = client.get("/api/benchmark")
    assert res.status_code == 200
    data = res.json()
    assert "panetra" in data
    assert "fefo" in data
    assert "comparison" in data
    assert data["comparison"]["value_protected_rp"] > 0
