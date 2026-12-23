import os
import sys
import csv
import io
from typing import List, Dict, Tuple, Optional, Literal
from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core.models import (
    Batch,
    CustomerOrder,
    FleetConstraint,
    ProductSKU,
    BillOfMaterial,
    WorkCenterConstraint,
    WorkOrder,
    OptimizationResult,
    SectorMode,
)
from core.solver import PanetraSolver
from core.fefo_baseline import FEFOBaseline
from core.benchmark import (
    get_realistic_dc_dataset,
    get_manufacturing_erp_dataset,
    run_benchmark,
)
from core.storage_advisor import build_storage_plan, StoragePlanSummary
from db.repository import get_repository

app = FastAPI(
    title="PANETRA Decision Intelligence API",
    description="Hybrid Manufacturing ERP & Perishable Produce Decision Intelligence API",
    version="2.0.0",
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
    boms: Optional[List[BillOfMaterial]] = None
    work_orders: Optional[List[WorkOrder]] = None
    work_centers: Optional[List[WorkCenterConstraint]] = None
    sector_mode: SectorMode = "agro_dc"
    persist: bool = True


class ReOptimizeRequest(OptimizeRequest):
    locked_allocations: Dict[str, int] = Field(default_factory=dict)


class AllocationStatusUpdate(BaseModel):
    status: Literal["Recommended", "Approved", "Modified", "Rejected"]


def _execute_optimization(
    req: OptimizeRequest,
    locked_tuple_dict: Optional[Dict[Tuple[str, str], int]] = None,
) -> OptimizationResult:
    """Jalankan MILP solver, bandingkan dengan baseline FEFO, dan simpan ke database."""
    solver = PanetraSolver(weight_revenue=1.0, weight_food_loss=2.5, weight_unmet_demand=1.0)
    panetra_res = solver.solve(
        batches=req.batches,
        orders=req.orders,
        fleet=req.fleet,
        locked_allocations=locked_tuple_dict,
        boms=req.boms,
        work_orders=req.work_orders,
        work_centers=req.work_centers,
        sector_mode=req.sector_mode,
    )

    if locked_tuple_dict:
        for a in panetra_res.allocations:
            if (a.batch_id, a.customer_id) in locked_tuple_dict:
                a.status = "Modified"

    fefo = FEFOBaseline()
    fefo_res = fefo.allocate(
        req.batches,
        req.orders,
        boms=req.boms,
        work_orders=req.work_orders,
    )

    loss_saved = fefo_res["total_food_loss_cost"] - panetra_res.total_food_loss_cost
    rev_gain = (panetra_res.total_revenue + panetra_res.total_production_value) - (
        fefo_res["total_revenue"] + fefo_res.get("total_production_value", 0.0)
    )
    value_protected = loss_saved + rev_gain

    fefo_loss = fefo_res["total_food_loss_cost"]
    panetra_loss = panetra_res.total_food_loss_cost
    eff_gain = ((fefo_loss - panetra_loss) / fefo_loss * 100.0) if fefo_loss > 0 else 0.0

    panetra_res.fefo_revenue = fefo_res["total_revenue"]
    panetra_res.fefo_production_value = fefo_res.get("total_production_value", 0.0)
    panetra_res.fefo_loss_cost = fefo_loss
    panetra_res.fefo_loss_units = fefo_res["total_food_loss_units"]
    panetra_res.value_protected = round(value_protected, 2)
    panetra_res.efficiency_gain_pct = round(eff_gain, 1)

    if req.persist:
        repo = get_repository()
        panetra_res.session_id = repo.save_optimization_result(panetra_res)

    return panetra_res


@app.get("/api/health")
def health():
    repo = get_repository()
    return {
        "status": "healthy",
        "service": "Panetra Hybrid Manufacturing & Perishable Decision Intelligence",
        "version": "2.0.0",
        "db_backend": repo.backend_name,
    }


@app.get("/api/sample-data")
def get_sample_data(mode: SectorMode = Query(default="agro_dc")):
    if mode == "manufacturing_fnb":
        ds = get_manufacturing_erp_dataset()
        return {
            "sector_mode": "manufacturing_fnb",
            "skus": [s.model_dump() for s in ds["skus"]],
            "boms": [b.model_dump() for b in ds["boms"]],
            "work_centers": [w.model_dump() for w in ds["work_centers"]],
            "work_orders": [wo.model_dump() for wo in ds["work_orders"]],
            "batches": [b.model_dump() for b in ds["batches"]],
            "orders": [o.model_dump() for o in ds["orders"]],
            "fleet": ds["fleet"].model_dump(),
        }
    batches, orders, fleet = get_realistic_dc_dataset()
    return {
        "sector_mode": "agro_dc",
        "batches": [b.model_dump() for b in batches],
        "orders": [c.model_dump() for c in orders],
        "fleet": fleet.model_dump(),
    }


@app.post("/api/optimize", response_model=OptimizationResult)
def optimize(req: OptimizeRequest):
    try:
        return _execute_optimization(req)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/re-optimize", response_model=OptimizationResult)
def re_optimize(req: ReOptimizeRequest):
    try:
        locked_tuple_dict: Dict[Tuple[str, str], int] = {}
        for k, v in req.locked_allocations.items():
            parts = k.split("_", 1)
            if len(parts) == 2:
                locked_tuple_dict[(parts[0], parts[1])] = v
        return _execute_optimization(req, locked_tuple_dict=locked_tuple_dict)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/seed/{mode}")
def seed_database(mode: SectorMode, reset: bool = True):
    repo = get_repository()
    counts = repo.seed_dataset(mode=mode, reset=reset)
    return {"status": "seeded", "mode": mode, "backend": repo.backend_name, "counts": counts}


# ================= CRUD: BATCHES =================
@app.get("/api/batches")
def list_batches(sector_mode: Optional[str] = None):
    return {"batches": get_repository().list_batches(sector_mode=sector_mode)}


@app.get("/api/batches/{batch_id}")
def get_batch(batch_id: str):
    item = get_repository().get_batch(batch_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Batch '{batch_id}' tidak ditemukan")
    return item


@app.post("/api/batches", status_code=201)
def create_batch(batch: Batch):
    return get_repository().upsert_batch(batch)


@app.put("/api/batches/{batch_id}")
def update_batch(batch_id: str, batch: Batch):
    if batch.id != batch_id:
        raise HTTPException(status_code=400, detail="batch.id payload harus cocok dengan parameter URL")
    if not get_repository().get_batch(batch_id):
        raise HTTPException(status_code=404, detail=f"Batch '{batch_id}' tidak ditemukan")
    return get_repository().upsert_batch(batch)


@app.delete("/api/batches/{batch_id}")
def delete_batch(batch_id: str):
    if not get_repository().delete_batch(batch_id):
        raise HTTPException(status_code=404, detail=f"Batch '{batch_id}' tidak ditemukan")
    return {"deleted": True, "batch_id": batch_id}


# ================= CRUD: CUSTOMER ORDERS =================
@app.get("/api/orders")
def list_orders(sector_mode: Optional[str] = None):
    return {"orders": get_repository().list_orders(sector_mode=sector_mode)}


@app.get("/api/orders/{customer_id}")
def get_order(customer_id: str):
    item = get_repository().get_order(customer_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Order '{customer_id}' tidak ditemukan")
    return item


@app.post("/api/orders", status_code=201)
def create_order(order: CustomerOrder):
    return get_repository().upsert_order(order)


@app.put("/api/orders/{customer_id}")
def update_order(customer_id: str, order: CustomerOrder):
    if order.id != customer_id:
        raise HTTPException(status_code=400, detail="order.id payload harus cocok dengan parameter URL")
    if not get_repository().get_order(customer_id):
        raise HTTPException(status_code=404, detail=f"Order '{customer_id}' tidak ditemukan")
    return get_repository().upsert_order(order)


@app.delete("/api/orders/{customer_id}")
def delete_order(customer_id: str):
    if not get_repository().delete_order(customer_id):
        raise HTTPException(status_code=404, detail=f"Order '{customer_id}' tidak ditemukan")
    return {"deleted": True, "customer_id": customer_id}


# ================= CRUD: MANUFACTURING ERP (SKUs, BOMs, WORK CENTERS, WORK ORDERS) =================
@app.get("/api/erp/skus")
def list_skus():
    return {"skus": get_repository().list_skus()}


@app.post("/api/erp/skus", status_code=201)
def create_or_update_sku(sku: ProductSKU):
    return get_repository().upsert_sku(sku)


@app.put("/api/erp/skus/{sku_code}")
def update_sku(sku_code: str, sku: ProductSKU):
    if sku.sku_code != sku_code:
        raise HTTPException(status_code=400, detail="sku_code payload harus cocok dengan parameter URL")
    if not get_repository().get_sku(sku_code):
        raise HTTPException(status_code=404, detail=f"SKU '{sku_code}' tidak ditemukan")
    return get_repository().upsert_sku(sku)


@app.delete("/api/erp/skus/{sku_code}")
def delete_sku(sku_code: str):
    if not get_repository().delete_sku(sku_code):
        raise HTTPException(status_code=404, detail=f"SKU '{sku_code}' tidak ditemukan")
    return {"deleted": True, "sku_code": sku_code}


@app.get("/api/erp/boms")
def list_boms():
    return {"boms": get_repository().list_boms()}


@app.post("/api/erp/boms", status_code=201)
def create_bom(bom: BillOfMaterial):
    return get_repository().upsert_bom(bom)


@app.put("/api/erp/boms/{bom_code}")
def update_bom(bom_code: str, bom: BillOfMaterial):
    if bom.bom_code != bom_code:
        raise HTTPException(status_code=400, detail="bom_code payload harus cocok dengan parameter URL")
    if not get_repository().get_bom(bom_code):
        raise HTTPException(status_code=404, detail=f"BOM '{bom_code}' tidak ditemukan")
    return get_repository().upsert_bom(bom)


@app.delete("/api/erp/boms/{bom_code}")
def delete_bom(bom_code: str):
    if not get_repository().delete_bom(bom_code):
        raise HTTPException(status_code=404, detail=f"BOM '{bom_code}' tidak ditemukan")
    return {"deleted": True, "bom_code": bom_code}


@app.get("/api/erp/work-centers")
def list_work_centers():
    return {"work_centers": get_repository().list_work_centers()}


@app.post("/api/erp/work-centers", status_code=201)
def create_work_center(wc: WorkCenterConstraint):
    return get_repository().upsert_work_center(wc)


@app.delete("/api/erp/work-centers/{code}")
def delete_work_center(code: str):
    if not get_repository().delete_work_center(code):
        raise HTTPException(status_code=404, detail=f"Work center '{code}' tidak ditemukan")
    return {"deleted": True, "code": code}


@app.get("/api/erp/work-orders")
def list_work_orders():
    return {"work_orders": get_repository().list_work_orders()}


@app.get("/api/erp/work-orders/{wo_number}")
def get_work_order(wo_number: str):
    item = get_repository().get_work_order(wo_number)
    if not item:
        raise HTTPException(status_code=404, detail=f"Work Order '{wo_number}' tidak ditemukan")
    return item


@app.post("/api/erp/work-orders", status_code=201)
def create_work_order(wo: WorkOrder):
    return get_repository().upsert_work_order(wo)


@app.put("/api/erp/work-orders/{wo_number}")
def update_work_order(wo_number: str, wo: WorkOrder):
    if wo.wo_number != wo_number:
        raise HTTPException(status_code=400, detail="wo_number payload harus cocok dengan parameter URL")
    if not get_repository().get_work_order(wo_number):
        raise HTTPException(status_code=404, detail=f"Work Order '{wo_number}' tidak ditemukan")
    return get_repository().upsert_work_order(wo)


@app.delete("/api/erp/work-orders/{wo_number}")
def delete_work_order(wo_number: str):
    if not get_repository().delete_work_order(wo_number):
        raise HTTPException(status_code=404, detail=f"Work Order '{wo_number}' tidak ditemukan")
    return {"deleted": True, "wo_number": wo_number}


@app.get("/api/fleet")
def get_fleet(operational_date: Optional[str] = None):
    return get_repository().get_fleet(operational_date=operational_date)


@app.put("/api/fleet")
def update_fleet(fleet: FleetConstraint, operational_date: Optional[str] = None):
    return get_repository().save_fleet(fleet, operational_date=operational_date)


# ================= HISTORY & ALLOCATION APPROVAL =================
@app.get("/api/history")
def list_history(limit: int = Query(default=20, ge=1, le=100)):
    return {"sessions": get_repository().list_optimization_history(limit=limit)}


@app.get("/api/history/{session_id}")
def get_history_detail(session_id: str):
    detail = get_repository().get_session_detail(session_id)
    if not detail:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' tidak ditemukan")
    return detail


@app.patch("/api/history/{session_id}/allocations/{batch_id}/{customer_id}")
def update_allocation_status(session_id: str, batch_id: str, customer_id: str, body: AllocationStatusUpdate):
    updated = get_repository().update_allocation_status(session_id, batch_id, customer_id, body.status)
    if not updated:
        raise HTTPException(status_code=404, detail="Allocation item tidak ditemukan pada sesi tersebut")
    return updated


# ================= CSV UPLOAD & BENCHMARK =================
@app.post("/api/upload-manifest")
async def upload_manifest(
    file: UploadFile = File(...),
    save_to_db: bool = Query(default=True, description="Simpan otomatis hasil CSV ke database aktif (Supabase/SQLite)"),
    replace_existing: bool = Query(default=False, description="Hapus batch lama di mode sektor sama sebelum impor agar bebas data residu"),
):
    try:
        content = await file.read()
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        batches = []
        seen_ids = set()
        seen_lots = set()
        for row in reader:
            raw_id = (row.get("id") or row.get("batch_id") or "").strip()
            if not raw_id:
                raise KeyError("id / batch_id")
            if raw_id in seen_ids:
                raise ValueError(f"Duplikat batch_id di dalam CSV: {raw_id}")
            seen_ids.add(raw_id)
            lot_no = (row.get("lot_number") or "").strip() or None
            if lot_no:
                if lot_no in seen_lots:
                    raise ValueError(f"Duplikat lot_number di dalam CSV: {lot_no}")
                seen_lots.add(lot_no)
            batches.append(
                Batch(
                    id=raw_id,
                    commodity=row["commodity"].strip(),
                    stock=int(row["stock"]),
                    grade=row["grade"].strip().upper(),
                    rsl=int(row["rsl"]),
                    unit_cost=float(row["unit_cost"]),
                    unit_weight_kg=float(row.get("unit_weight_kg") or 1.0),
                    unit_volume_m3=float(row.get("unit_volume_m3") or 0.002),
                    visual_condition=(row.get("visual_condition") or "Fresh").strip(),
                    inbound_date=(row.get("inbound_date") or "").strip() or None,
                    sector_mode=(row.get("sector_mode") or "agro_dc").strip(),
                    sku_code=(row.get("sku_code") or "").strip() or None,
                    lot_number=lot_no,
                    material_type=(row.get("material_type") or "FG").strip(),
                    qc_status=(row.get("qc_status") or "Passed").strip(),
                    plant_code=(row.get("plant_code") or "DC-01").strip(),
                    warehouse_zone=(row.get("warehouse_zone") or "Cold-A").strip(),
                )
            )
        backend_name = None
        if save_to_db:
            repo = get_repository()
            if replace_existing and batches:
                modes = {b.sector_mode for b in batches}
                for m in modes:
                    for old_b in repo.list_batches(m):
                        repo.delete_batch(old_b["id"])
            for b in batches:
                repo.upsert_batch(b)
            backend_name = type(repo).__name__
        return {
            "count": len(batches),
            "saved_to_db": save_to_db,
            "replaced_existing": replace_existing,
            "backend": backend_name,
            "batches": [b.model_dump() for b in batches],
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse CSV manifest: {str(e)}")


@app.post("/api/upload-orders")
async def upload_orders(
    file: UploadFile = File(...),
    save_to_db: bool = Query(default=True, description="Simpan otomatis pesanan CSV ke database aktif (Supabase/SQLite)"),
    replace_existing: bool = Query(default=False, description="Hapus pesanan lama di mode sektor sama sebelum impor agar bebas data residu"),
):
    try:
        content = await file.read()
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        orders = []
        seen_ids = set()
        for row in reader:
            raw_id = (row.get("id") or row.get("customer_id") or "").strip()
            if not raw_id:
                raise KeyError("id / customer_id")
            if raw_id in seen_ids:
                raise ValueError(f"Duplikat customer_id di dalam CSV: {raw_id}")
            seen_ids.add(raw_id)
            orders.append(
                CustomerOrder(
                    id=raw_id,
                    name=row["name"].strip(),
                    commodity=row["commodity"].strip(),
                    channel=(row.get("channel") or "Modern Retail").strip(),
                    demand=int(row["demand"]),
                    min_grade=(row.get("min_grade") or "B").strip().upper(),
                    min_rsl=int(row.get("min_rsl") or 2),
                    price_per_unit=float(row["price_per_unit"]),
                    anti_rejection_threshold=float(row.get("anti_rejection_threshold") or 0.5),
                    penalty_unmet=float(row.get("penalty_unmet") or 2000.0),
                    sector_mode=(row.get("sector_mode") or "agro_dc").strip(),
                    sku_code=(row.get("sku_code") or "").strip() or None,
                    order_type=(row.get("order_type") or "B2B_Sales").strip(),
                )
            )
        backend_name = None
        if save_to_db:
            repo = get_repository()
            if replace_existing and orders:
                modes = {o.sector_mode for o in orders}
                for m in modes:
                    for old_o in repo.list_orders(m):
                        repo.delete_order(old_o["id"])
            for o in orders:
                repo.upsert_order(o)
            backend_name = type(repo).__name__
        return {
            "count": len(orders),
            "saved_to_db": save_to_db,
            "replaced_existing": replace_existing,
            "backend": backend_name,
            "orders": [o.model_dump() for o in orders],
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse CSV orders: {str(e)}")


@app.get("/api/benchmark")
def get_benchmark(mode: SectorMode = Query(default="agro_dc")):
    res = run_benchmark(mode=mode)
    return {
        "mode": res["mode"],
        "panetra": res["panetra"].model_dump(),
        "fefo": {
            "total_revenue": res["fefo"]["total_revenue"],
            "total_production_value": res["fefo"].get("total_production_value", 0.0),
            "total_food_loss_cost": res["fefo"]["total_food_loss_cost"],
            "total_food_loss_units": res["fefo"]["total_food_loss_units"],
            "warehouse_loss_units": res["fefo"].get("warehouse_loss_units", 0),
            "rejection_dock_units": res["fefo"].get("rejection_dock_units", 0),
            "allocations_count": len(res["fefo"]["allocations"]),
        },
        "comparison": res["comparison"],
    }


class StoragePlanRequest(BaseModel):
    batches: List[Batch]
    skus: Optional[List[ProductSKU]] = None


@app.post("/api/storage-plan", response_model=StoragePlanSummary)
def compute_storage_plan(req: StoragePlanRequest):
    """Rekomendasi suhu ideal (°C), kelembapan (RH), zona gudang/rak, dan peringatan konflik etilen."""
    db_skus = get_repository().list_skus()
    merged_by_code = {
        (s.get("sku_code") or "").strip().lower(): s for s in db_skus if s.get("sku_code")
    }
    if req.skus:
        for s in req.skus:
            d = s.model_dump()
            merged_by_code[s.sku_code.strip().lower()] = d
    return build_storage_plan(req.batches, custom_skus=list(merged_by_code.values()))


frontend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))
if os.path.exists(frontend_dir):
    app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
