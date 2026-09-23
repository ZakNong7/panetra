import os
import sys
import csv
import io
from typing import List, Dict, Tuple, Optional
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

# Add parent dir to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core.models import (
    Batch,
    CustomerOrder,
    FleetConstraint,
    OptimizationResult
)
from core.solver import PanetraSolver
from core.fefo_baseline import FEFOBaseline
from core.benchmark import get_realistic_dc_dataset, run_benchmark

app = FastAPI(
    title="PANETRA Decision Intelligence API",
    description="Vertical SaaS API for Perishable Produce Allocation in Distribution Centers",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class OptimizeRequest(BaseModel):
    batches: List[Batch]
    orders: List[CustomerOrder]
    fleet: Optional[FleetConstraint] = None

class ReOptimizeRequest(BaseModel):
    batches: List[Batch]
    orders: List[CustomerOrder]
    fleet: Optional[FleetConstraint] = None
    # Key: "batchId_customerId", Value: quantity
    locked_allocations: Dict[str, int] = {}

@app.get("/api/health")
def health():
    return {
        "status": "healthy",
        "service": "Panetra Decision Intelligence Engine",
        "version": "1.0.0"
    }

@app.get("/api/sample-data")
def get_sample_data():
    batches, orders, fleet = get_realistic_dc_dataset()
    return {
        "batches": [b.model_dump() for b in batches],
        "orders": [c.model_dump() for c in orders],
        "fleet": fleet.model_dump()
    }

@app.post("/api/optimize", response_model=OptimizationResult)
def optimize(req: OptimizeRequest):
    try:
        solver = PanetraSolver(weight_revenue=1.0, weight_food_loss=2.5, weight_unmet_demand=1.0)
        panetra_res = solver.solve(req.batches, req.orders, req.fleet)

        # Baseline FEFO comparison
        fefo = FEFOBaseline()
        fefo_res = fefo.allocate(req.batches, req.orders)

        loss_saved = fefo_res["total_food_loss_cost"] - panetra_res.total_food_loss_cost
        rev_gain = panetra_res.total_revenue - fefo_res["total_revenue"]
        value_protected = loss_saved + rev_gain

        fefo_loss = fefo_res["total_food_loss_cost"]
        panetra_loss = panetra_res.total_food_loss_cost
        eff_gain = ((fefo_loss - panetra_loss) / fefo_loss * 100.0) if fefo_loss > 0 else 0.0

        panetra_res.fefo_revenue = fefo_res["total_revenue"]
        panetra_res.fefo_loss_cost = fefo_loss
        panetra_res.fefo_loss_units = fefo_res["total_food_loss_units"]
        panetra_res.value_protected = round(value_protected, 2)
        panetra_res.efficiency_gain_pct = round(eff_gain, 1)

        return panetra_res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/re-optimize", response_model=OptimizationResult)
def re_optimize(req: ReOptimizeRequest):
    try:
        # Convert "batchId_customerId" string keys into (batch_id, customer_id) tuples
        locked_tuple_dict: Dict[Tuple[str, str], int] = {}
        for k, v in req.locked_allocations.items():
            parts = k.split("_", 1)
            if len(parts) == 2:
                locked_tuple_dict[(parts[0], parts[1])] = v

        solver = PanetraSolver(weight_revenue=1.0, weight_food_loss=2.5, weight_unmet_demand=1.0)
        panetra_res = solver.solve(req.batches, req.orders, req.fleet, locked_allocations=locked_tuple_dict)

        # Set status to Modified for locked items
        for a in panetra_res.allocations:
            if (a.batch_id, a.customer_id) in locked_tuple_dict:
                a.status = "Modified"

        # Baseline FEFO comparison
        fefo = FEFOBaseline()
        fefo_res = fefo.allocate(req.batches, req.orders)

        loss_saved = fefo_res["total_food_loss_cost"] - panetra_res.total_food_loss_cost
        rev_gain = panetra_res.total_revenue - fefo_res["total_revenue"]
        value_protected = loss_saved + rev_gain

        fefo_loss = fefo_res["total_food_loss_cost"]
        panetra_loss = panetra_res.total_food_loss_cost
        eff_gain = ((fefo_loss - panetra_loss) / fefo_loss * 100.0) if fefo_loss > 0 else 0.0

        panetra_res.fefo_revenue = fefo_res["total_revenue"]
        panetra_res.fefo_loss_cost = fefo_loss
        panetra_res.fefo_loss_units = fefo_res["total_food_loss_units"]
        panetra_res.value_protected = round(value_protected, 2)
        panetra_res.efficiency_gain_pct = round(eff_gain, 1)

        return panetra_res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/upload-manifest")
async def upload_manifest(file: UploadFile = File(...)):
    try:
        content = await file.read()
        text = content.decode("utf-8")
        reader = csv.DictReader(io.StringIO(text))
        batches = []
        for row in reader:
            batches.append(
                Batch(
                    id=row["id"].strip(),
                    commodity=row["commodity"].strip(),
                    stock=int(row["stock"]),
                    grade=row["grade"].strip().upper(),
                    rsl=int(row["rsl"]),
                    unit_cost=float(row["unit_cost"]),
                    unit_weight_kg=float(row.get("unit_weight_kg", 1.0)),
                    unit_volume_m3=float(row.get("unit_volume_m3", 0.002)),
                    visual_condition=row.get("visual_condition", "Fresh")
                )
            )
        return {"count": len(batches), "batches": [b.model_dump() for b in batches]}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse CSV manifest: {str(e)}")

@app.post("/api/upload-orders")
async def upload_orders(file: UploadFile = File(...)):
    try:
        content = await file.read()
        text = content.decode("utf-8")
        reader = csv.DictReader(io.StringIO(text))
        orders = []
        for row in reader:
            orders.append(
                CustomerOrder(
                    id=row["id"].strip(),
                    name=row["name"].strip(),
                    commodity=row["commodity"].strip(),
                    channel=row.get("channel", "Modern Retail").strip(),
                    demand=int(row["demand"]),
                    min_grade=row.get("min_grade", "B").strip().upper(),
                    min_rsl=int(row.get("min_rsl", 2)),
                    price_per_unit=float(row["price_per_unit"]),
                    anti_rejection_threshold=float(row.get("anti_rejection_threshold", 0.5)),
                    penalty_unmet=float(row.get("penalty_unmet", 2000.0))
                )
            )
        return {"count": len(orders), "orders": [o.model_dump() for o in orders]}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse CSV orders: {str(e)}")

@app.get("/api/benchmark")
def get_benchmark():
    res = run_benchmark()
    return {
        "panetra": res["panetra"].model_dump(),
        "fefo": {
            "total_revenue": res["fefo"]["total_revenue"],
            "total_food_loss_cost": res["fefo"]["total_food_loss_cost"],
            "total_food_loss_units": res["fefo"]["total_food_loss_units"],
            "warehouse_loss_units": res["fefo"].get("warehouse_loss_units", 0),
            "rejection_dock_units": res["fefo"].get("rejection_dock_units", 0),
            "allocations_count": len(res["fefo"]["allocations"])
        },
        "comparison": res["comparison"]
    }

# Mount static files for web dashboard (served from Code/frontend)
frontend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))
if os.path.exists(frontend_dir):
    app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
