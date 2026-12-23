import json
import os
import sqlite3
import uuid
from abc import ABC, abstractmethod
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional

from core.models import (
    Batch,
    CustomerOrder,
    FleetConstraint,
    ProductSKU,
    BillOfMaterial,
    BOMLine,
    WorkCenterConstraint,
    WorkOrder,
    OptimizationResult,
    SectorMode,
)
from core.benchmark import get_realistic_dc_dataset, get_manufacturing_erp_dataset
from .client import get_db_settings, create_supabase_client


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class PanetraRepository(ABC):
    """Kontrak abstrak operasi CRUD persisten untuk seluruh entitas PANETRA."""

    backend_name: str = "abstract"

    # --- Batches ---
    @abstractmethod
    def list_batches(self, sector_mode: Optional[str] = None) -> List[Dict[str, Any]]: ...

    @abstractmethod
    def get_batch(self, batch_id: str) -> Optional[Dict[str, Any]]: ...

    @abstractmethod
    def upsert_batch(self, batch: Batch) -> Dict[str, Any]: ...

    @abstractmethod
    def delete_batch(self, batch_id: str) -> bool: ...

    # --- Customer Orders ---
    @abstractmethod
    def list_orders(self, sector_mode: Optional[str] = None) -> List[Dict[str, Any]]: ...

    @abstractmethod
    def get_order(self, customer_id: str) -> Optional[Dict[str, Any]]: ...

    @abstractmethod
    def upsert_order(self, order: CustomerOrder) -> Dict[str, Any]: ...

    @abstractmethod
    def delete_order(self, customer_id: str) -> bool: ...

    # --- Product SKUs (ERP) ---
    @abstractmethod
    def list_skus(self) -> List[Dict[str, Any]]: ...

    @abstractmethod
    def get_sku(self, sku_code: str) -> Optional[Dict[str, Any]]: ...

    @abstractmethod
    def upsert_sku(self, sku: ProductSKU) -> Dict[str, Any]: ...

    @abstractmethod
    def delete_sku(self, sku_code: str) -> bool: ...

    # --- Bill of Materials (ERP) ---
    @abstractmethod
    def list_boms(self) -> List[Dict[str, Any]]: ...

    @abstractmethod
    def get_bom(self, bom_code: str) -> Optional[Dict[str, Any]]: ...

    @abstractmethod
    def upsert_bom(self, bom: BillOfMaterial) -> Dict[str, Any]: ...

    @abstractmethod
    def delete_bom(self, bom_code: str) -> bool: ...

    # --- Work Centers & Fleet ---
    @abstractmethod
    def list_work_centers(self) -> List[Dict[str, Any]]: ...

    @abstractmethod
    def get_work_center(self, code: str) -> Optional[Dict[str, Any]]: ...

    @abstractmethod
    def upsert_work_center(self, wc: WorkCenterConstraint) -> Dict[str, Any]: ...

    @abstractmethod
    def delete_work_center(self, code: str) -> bool: ...

    @abstractmethod
    def get_fleet(self, operational_date: Optional[str] = None) -> Dict[str, Any]: ...

    @abstractmethod
    def save_fleet(self, fleet: FleetConstraint, operational_date: Optional[str] = None) -> Dict[str, Any]: ...

    # --- Work Orders (ERP) ---
    @abstractmethod
    def list_work_orders(self) -> List[Dict[str, Any]]: ...

    @abstractmethod
    def get_work_order(self, wo_number: str) -> Optional[Dict[str, Any]]: ...

    @abstractmethod
    def upsert_work_order(self, wo: WorkOrder) -> Dict[str, Any]: ...

    @abstractmethod
    def delete_work_order(self, wo_number: str) -> bool: ...

    # --- Optimization Sessions & History ---
    @abstractmethod
    def save_optimization_result(self, result: OptimizationResult) -> str: ...

    @abstractmethod
    def list_optimization_history(self, limit: int = 20) -> List[Dict[str, Any]]: ...

    @abstractmethod
    def get_session_detail(self, session_id: str) -> Optional[Dict[str, Any]]: ...

    @abstractmethod
    def update_allocation_status(
        self, session_id: str, batch_id: str, customer_id: str, status: str
    ) -> Optional[Dict[str, Any]]: ...

    # --- Seed Dataset Helper ---
    def seed_dataset(self, mode: SectorMode = "manufacturing_fnb", reset: bool = True) -> Dict[str, int]:
        """Isi database dengan dataset standar (Manufaktur ERP atau DC Agro)."""
        if mode == "manufacturing_fnb":
            ds = get_manufacturing_erp_dataset()
            if reset:
                for b in self.list_batches("manufacturing_fnb"):
                    self.delete_batch(b["id"])
                for o in self.list_orders("manufacturing_fnb"):
                    self.delete_order(o["id"])
                for wo in self.list_work_orders():
                    self.delete_work_order(wo["wo_number"])
            for s in ds["skus"]:
                self.upsert_sku(s)
            for bom in ds["boms"]:
                self.upsert_bom(bom)
            for wc in ds["work_centers"]:
                self.upsert_work_center(wc)
            for wo in ds["work_orders"]:
                self.upsert_work_order(wo)
            for b in ds["batches"]:
                self.upsert_batch(b)
            for o in ds["orders"]:
                self.upsert_order(o)
            self.save_fleet(ds["fleet"])
            return {
                "skus": len(ds["skus"]),
                "boms": len(ds["boms"]),
                "work_centers": len(ds["work_centers"]),
                "work_orders": len(ds["work_orders"]),
                "batches": len(ds["batches"]),
                "orders": len(ds["orders"]),
            }

        batches, orders, fleet = get_realistic_dc_dataset()
        if reset:
            for b in self.list_batches("agro_dc"):
                self.delete_batch(b["id"])
            for o in self.list_orders("agro_dc"):
                self.delete_order(o["id"])
        for b in batches:
            self.upsert_batch(b)
        for o in orders:
            self.upsert_order(o)
        self.save_fleet(fleet)
        return {"batches": len(batches), "orders": len(orders)}


class SQLiteRepository(PanetraRepository):
    """Implementasi repository relasional SQLite untuk eksekusi lokal & pengujian otomatis."""

    backend_name = "sqlite"

    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS batches (
                    uuid_id TEXT PRIMARY KEY,
                    batch_id TEXT NOT NULL UNIQUE,
                    commodity TEXT NOT NULL,
                    stock INTEGER NOT NULL,
                    grade TEXT NOT NULL,
                    rsl INTEGER NOT NULL,
                    unit_cost REAL NOT NULL,
                    unit_weight_kg REAL NOT NULL DEFAULT 1.0,
                    unit_volume_m3 REAL NOT NULL DEFAULT 0.002,
                    visual_condition TEXT NOT NULL DEFAULT 'Fresh',
                    inbound_date TEXT,
                    sector_mode TEXT NOT NULL DEFAULT 'agro_dc',
                    sku_code TEXT,
                    lot_number TEXT,
                    material_type TEXT NOT NULL DEFAULT 'FG',
                    qc_status TEXT NOT NULL DEFAULT 'Passed',
                    plant_code TEXT NOT NULL DEFAULT 'DC-01',
                    warehouse_zone TEXT NOT NULL DEFAULT 'Cold-A',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS customer_orders (
                    uuid_id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    commodity TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    demand INTEGER NOT NULL,
                    min_grade TEXT NOT NULL,
                    min_rsl INTEGER NOT NULL,
                    price_per_unit REAL NOT NULL,
                    anti_rejection_threshold REAL NOT NULL DEFAULT 0.5,
                    penalty_unmet REAL NOT NULL DEFAULT 2000.0,
                    sector_mode TEXT NOT NULL DEFAULT 'agro_dc',
                    sku_code TEXT,
                    order_type TEXT NOT NULL DEFAULT 'B2B_Sales',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS product_skus (
                    uuid_id TEXT PRIMARY KEY,
                    sku_code TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    material_type TEXT NOT NULL,
                    sector TEXT NOT NULL DEFAULT 'manufacturing_fnb',
                    uom TEXT NOT NULL DEFAULT 'kg',
                    standard_cost REAL NOT NULL DEFAULT 0.0,
                    shelf_life_days INTEGER NOT NULL DEFAULT 7,
                    erp_external_id TEXT,
                    ideal_zone TEXT,
                    min_temp_c REAL,
                    max_temp_c REAL,
                    humidity_rh TEXT,
                    ethylene_role TEXT,
                    storage_tip TEXT,
                    shelf_life_note TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS bill_of_materials (
                    uuid_id TEXT PRIMARY KEY,
                    bom_code TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    finished_sku_code TEXT NOT NULL,
                    output_qty REAL NOT NULL DEFAULT 1.0,
                    batch_yield_pct REAL NOT NULL DEFAULT 100.0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS bom_lines (
                    uuid_id TEXT PRIMARY KEY,
                    bom_id TEXT NOT NULL REFERENCES bill_of_materials(uuid_id) ON DELETE CASCADE,
                    component_sku_code TEXT NOT NULL,
                    component_name TEXT NOT NULL,
                    qty_per_unit REAL NOT NULL,
                    scrap_factor REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS work_centers (
                    uuid_id TEXT PRIMARY KEY,
                    code TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    plant_code TEXT NOT NULL DEFAULT 'PLANT-BDG-01',
                    max_hours_per_shift REAL NOT NULL DEFAULT 8.0,
                    max_capacity_kg_per_shift REAL NOT NULL DEFAULT 5000.0,
                    hourly_operating_cost REAL NOT NULL DEFAULT 0.0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS work_orders (
                    uuid_id TEXT PRIMARY KEY,
                    wo_number TEXT NOT NULL UNIQUE,
                    bom_code TEXT NOT NULL,
                    target_sku_code TEXT NOT NULL,
                    target_product_name TEXT NOT NULL,
                    work_center_code TEXT NOT NULL,
                    target_qty INTEGER NOT NULL,
                    min_material_grade TEXT NOT NULL DEFAULT 'B',
                    min_material_rsl INTEGER NOT NULL DEFAULT 1,
                    hours_per_unit REAL NOT NULL DEFAULT 0.01,
                    production_value_per_unit REAL NOT NULL DEFAULT 0.0,
                    penalty_delay_per_unit REAL NOT NULL DEFAULT 1500.0,
                    priority INTEGER NOT NULL DEFAULT 1,
                    scheduled_date TEXT,
                    status TEXT NOT NULL DEFAULT 'Scheduled',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS fleet_constraints (
                    uuid_id TEXT PRIMARY KEY,
                    operational_date TEXT NOT NULL UNIQUE,
                    max_weight_kg REAL NOT NULL DEFAULT 10000.0,
                    max_volume_m3 REAL NOT NULL DEFAULT 25.0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS optimization_sessions (
                    id TEXT PRIMARY KEY,
                    sector_mode TEXT NOT NULL DEFAULT 'agro_dc',
                    solver_status TEXT NOT NULL,
                    solve_time_ms REAL NOT NULL,
                    total_revenue REAL NOT NULL DEFAULT 0.0,
                    total_production_value REAL NOT NULL DEFAULT 0.0,
                    total_food_loss_cost REAL NOT NULL DEFAULT 0.0,
                    total_food_loss_units INTEGER NOT NULL DEFAULT 0,
                    total_unmet_demand_cost REAL NOT NULL DEFAULT 0.0,
                    total_unmet_demand_units INTEGER NOT NULL DEFAULT 0,
                    work_orders_fulfilled_units INTEGER NOT NULL DEFAULT 0,
                    qc_blocked_units INTEGER NOT NULL DEFAULT 0,
                    objective_value REAL NOT NULL,
                    fefo_revenue REAL DEFAULT 0.0,
                    fefo_loss_cost REAL DEFAULT 0.0,
                    fefo_loss_units INTEGER DEFAULT 0,
                    value_protected REAL DEFAULT 0.0,
                    efficiency_gain_pct REAL DEFAULT 0.0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS allocation_items (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES optimization_sessions(id) ON DELETE CASCADE,
                    batch_id TEXT NOT NULL,
                    commodity TEXT NOT NULL,
                    batch_grade TEXT NOT NULL,
                    batch_rsl INTEGER NOT NULL,
                    customer_id TEXT NOT NULL,
                    customer_name TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    customer_min_grade TEXT NOT NULL,
                    customer_min_rsl INTEGER NOT NULL,
                    quantity INTEGER NOT NULL,
                    unit_price REAL NOT NULL,
                    total_price REAL NOT NULL,
                    sku_code TEXT,
                    lot_number TEXT,
                    status TEXT NOT NULL DEFAULT 'Recommended',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS work_order_allocations (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES optimization_sessions(id) ON DELETE CASCADE,
                    wo_number TEXT NOT NULL,
                    target_sku_code TEXT NOT NULL,
                    target_product_name TEXT NOT NULL,
                    work_center_code TEXT NOT NULL,
                    batch_id TEXT NOT NULL,
                    lot_number TEXT,
                    sku_code TEXT,
                    commodity TEXT NOT NULL,
                    allocated_qty INTEGER NOT NULL,
                    planned_output_qty INTEGER NOT NULL,
                    production_value REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Recommended',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS unallocated_batches (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES optimization_sessions(id) ON DELETE CASCADE,
                    batch_id TEXT NOT NULL,
                    commodity TEXT NOT NULL,
                    remaining_stock INTEGER NOT NULL,
                    rsl INTEGER NOT NULL,
                    grade TEXT NOT NULL,
                    loss_cost REAL NOT NULL DEFAULT 0.0,
                    status TEXT NOT NULL,
                    qc_status TEXT NOT NULL DEFAULT 'Passed',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS unmet_demands (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES optimization_sessions(id) ON DELETE CASCADE,
                    customer_id TEXT NOT NULL,
                    customer_name TEXT NOT NULL,
                    ordered INTEGER NOT NULL,
                    fulfilled INTEGER NOT NULL,
                    unmet INTEGER NOT NULL,
                    penalty_cost REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL
                );
                """
            )
            # Auto-migration aman untuk file SQLite lama yang belum memiliki kolom profil suhu SKU
            existing_sku_cols = {row["name"] for row in conn.execute("PRAGMA table_info(product_skus)").fetchall()}
            for col_name, col_type in (
                ("ideal_zone", "TEXT"),
                ("min_temp_c", "REAL"),
                ("max_temp_c", "REAL"),
                ("humidity_rh", "TEXT"),
                ("ethylene_role", "TEXT"),
                ("storage_tip", "TEXT"),
                ("shelf_life_note", "TEXT"),
            ):
                if col_name not in existing_sku_cols:
                    conn.execute(f"ALTER TABLE product_skus ADD COLUMN {col_name} {col_type}")

    @staticmethod
    def _row_to_batch_dict(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": row["batch_id"],
            "uuid_id": row["uuid_id"],
            "commodity": row["commodity"],
            "stock": row["stock"],
            "grade": row["grade"],
            "rsl": row["rsl"],
            "unit_cost": row["unit_cost"],
            "unit_weight_kg": row["unit_weight_kg"],
            "unit_volume_m3": row["unit_volume_m3"],
            "visual_condition": row["visual_condition"],
            "inbound_date": row["inbound_date"],
            "sector_mode": row["sector_mode"],
            "sku_code": row["sku_code"],
            "lot_number": row["lot_number"],
            "material_type": row["material_type"],
            "qc_status": row["qc_status"],
            "plant_code": row["plant_code"],
            "warehouse_zone": row["warehouse_zone"],
        }

    @staticmethod
    def _row_to_order_dict(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": row["customer_id"],
            "uuid_id": row["uuid_id"],
            "name": row["name"],
            "commodity": row["commodity"],
            "channel": row["channel"],
            "demand": row["demand"],
            "min_grade": row["min_grade"],
            "min_rsl": row["min_rsl"],
            "price_per_unit": row["price_per_unit"],
            "anti_rejection_threshold": row["anti_rejection_threshold"],
            "penalty_unmet": row["penalty_unmet"],
            "sector_mode": row["sector_mode"],
            "sku_code": row["sku_code"],
            "order_type": row["order_type"],
        }

    # --- Batches CRUD ---
    def list_batches(self, sector_mode: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            if sector_mode and sector_mode != "hybrid":
                rows = conn.execute("SELECT * FROM batches WHERE sector_mode = ? ORDER BY batch_id", (sector_mode,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM batches ORDER BY batch_id").fetchall()
            return [self._row_to_batch_dict(r) for r in rows]

    def get_batch(self, batch_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM batches WHERE batch_id = ?", (batch_id,)).fetchone()
            return self._row_to_batch_dict(row) if row else None

    def upsert_batch(self, batch: Batch) -> Dict[str, Any]:
        now = _utc_now_iso()
        with self._conn() as conn:
            existing = conn.execute("SELECT uuid_id, created_at FROM batches WHERE batch_id = ?", (batch.id,)).fetchone()
            uid = existing["uuid_id"] if existing else str(uuid.uuid4())
            created = existing["created_at"] if existing else now
            conn.execute(
                """
                INSERT INTO batches (
                    uuid_id, batch_id, commodity, stock, grade, rsl, unit_cost, unit_weight_kg,
                    unit_volume_m3, visual_condition, inbound_date, sector_mode, sku_code,
                    lot_number, material_type, qc_status, plant_code, warehouse_zone, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(batch_id) DO UPDATE SET
                    commodity=excluded.commodity, stock=excluded.stock, grade=excluded.grade,
                    rsl=excluded.rsl, unit_cost=excluded.unit_cost, unit_weight_kg=excluded.unit_weight_kg,
                    unit_volume_m3=excluded.unit_volume_m3, visual_condition=excluded.visual_condition,
                    inbound_date=excluded.inbound_date, sector_mode=excluded.sector_mode,
                    sku_code=excluded.sku_code, lot_number=excluded.lot_number,
                    material_type=excluded.material_type, qc_status=excluded.qc_status,
                    plant_code=excluded.plant_code, warehouse_zone=excluded.warehouse_zone,
                    updated_at=excluded.updated_at
                """,
                (
                    uid, batch.id, batch.commodity, batch.stock, batch.grade, batch.rsl,
                    batch.unit_cost, batch.unit_weight_kg, batch.unit_volume_m3,
                    batch.visual_condition, batch.inbound_date, batch.sector_mode,
                    batch.sku_code, batch.lot_number, batch.material_type,
                    batch.qc_status, batch.plant_code, batch.warehouse_zone, created, now,
                ),
            )
        return self.get_batch(batch.id)  # type: ignore[return-value]

    def delete_batch(self, batch_id: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM batches WHERE batch_id = ?", (batch_id,))
            return cur.rowcount > 0

    # --- Customer Orders CRUD ---
    def list_orders(self, sector_mode: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            if sector_mode and sector_mode != "hybrid":
                rows = conn.execute("SELECT * FROM customer_orders WHERE sector_mode = ? ORDER BY customer_id", (sector_mode,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM customer_orders ORDER BY customer_id").fetchall()
            return [self._row_to_order_dict(r) for r in rows]

    def get_order(self, customer_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM customer_orders WHERE customer_id = ?", (customer_id,)).fetchone()
            return self._row_to_order_dict(row) if row else None

    def upsert_order(self, order: CustomerOrder) -> Dict[str, Any]:
        now = _utc_now_iso()
        with self._conn() as conn:
            existing = conn.execute("SELECT uuid_id, created_at FROM customer_orders WHERE customer_id = ?", (order.id,)).fetchone()
            uid = existing["uuid_id"] if existing else str(uuid.uuid4())
            created = existing["created_at"] if existing else now
            conn.execute(
                """
                INSERT INTO customer_orders (
                    uuid_id, customer_id, name, commodity, channel, demand, min_grade, min_rsl,
                    price_per_unit, anti_rejection_threshold, penalty_unmet, sector_mode,
                    sku_code, order_type, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(customer_id) DO UPDATE SET
                    name=excluded.name, commodity=excluded.commodity, channel=excluded.channel,
                    demand=excluded.demand, min_grade=excluded.min_grade, min_rsl=excluded.min_rsl,
                    price_per_unit=excluded.price_per_unit,
                    anti_rejection_threshold=excluded.anti_rejection_threshold,
                    penalty_unmet=excluded.penalty_unmet, sector_mode=excluded.sector_mode,
                    sku_code=excluded.sku_code, order_type=excluded.order_type,
                    updated_at=excluded.updated_at
                """,
                (
                    uid, order.id, order.name, order.commodity, order.channel, order.demand,
                    order.min_grade, order.min_rsl, order.price_per_unit,
                    order.anti_rejection_threshold, order.penalty_unmet, order.sector_mode,
                    order.sku_code, order.order_type, created, now,
                ),
            )
        return self.get_order(order.id)  # type: ignore[return-value]

    def delete_order(self, customer_id: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM customer_orders WHERE customer_id = ?", (customer_id,))
            return cur.rowcount > 0

    # --- SKUs CRUD ---
    def list_skus(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM product_skus ORDER BY sku_code").fetchall()
            return [dict(r) for r in rows]

    def get_sku(self, sku_code: str) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM product_skus WHERE sku_code = ?", (sku_code,)).fetchone()
            return dict(row) if row else None

    def upsert_sku(self, sku: ProductSKU) -> Dict[str, Any]:
        now = _utc_now_iso()
        with self._conn() as conn:
            existing = conn.execute("SELECT uuid_id, created_at FROM product_skus WHERE sku_code = ?", (sku.sku_code,)).fetchone()
            uid = existing["uuid_id"] if existing else str(uuid.uuid4())
            created = existing["created_at"] if existing else now
            conn.execute(
                """
                INSERT INTO product_skus (
                    uuid_id, sku_code, name, material_type, sector, uom, standard_cost,
                    shelf_life_days, erp_external_id, ideal_zone, min_temp_c, max_temp_c,
                    humidity_rh, ethylene_role, storage_tip, shelf_life_note, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(sku_code) DO UPDATE SET
                    name=excluded.name, material_type=excluded.material_type,
                    sector=excluded.sector, uom=excluded.uom,
                    standard_cost=excluded.standard_cost,
                    shelf_life_days=excluded.shelf_life_days,
                    erp_external_id=excluded.erp_external_id,
                    ideal_zone=excluded.ideal_zone,
                    min_temp_c=excluded.min_temp_c,
                    max_temp_c=excluded.max_temp_c,
                    humidity_rh=excluded.humidity_rh,
                    ethylene_role=excluded.ethylene_role,
                    storage_tip=excluded.storage_tip,
                    shelf_life_note=excluded.shelf_life_note,
                    updated_at=excluded.updated_at
                """,
                (
                    uid, sku.sku_code, sku.name, sku.material_type, sku.sector, sku.uom,
                    sku.standard_cost, sku.shelf_life_days, sku.erp_external_id,
                    sku.ideal_zone, sku.min_temp_c, sku.max_temp_c, sku.humidity_rh,
                    sku.ethylene_role, sku.storage_tip, sku.shelf_life_note, created, now,
                ),
            )
        return self.get_sku(sku.sku_code)  # type: ignore[return-value]

    def delete_sku(self, sku_code: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM product_skus WHERE sku_code = ?", (sku_code,))
            return cur.rowcount > 0

    # --- BOMs CRUD ---
    def list_boms(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM bill_of_materials ORDER BY bom_code").fetchall()
            boms = []
            for r in rows:
                d = dict(r)
                d["is_active"] = bool(d["is_active"])
                line_rows = conn.execute(
                    "SELECT component_sku_code, component_name, qty_per_unit, scrap_factor FROM bom_lines WHERE bom_id = ?",
                    (r["uuid_id"],),
                ).fetchall()
                d["lines"] = [dict(lr) for lr in line_rows]
                boms.append(d)
            return boms

    def get_bom(self, bom_code: str) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            r = conn.execute("SELECT * FROM bill_of_materials WHERE bom_code = ?", (bom_code,)).fetchone()
            if not r:
                return None
            d = dict(r)
            d["is_active"] = bool(d["is_active"])
            line_rows = conn.execute(
                "SELECT component_sku_code, component_name, qty_per_unit, scrap_factor FROM bom_lines WHERE bom_id = ?",
                (r["uuid_id"],),
            ).fetchall()
            d["lines"] = [dict(lr) for lr in line_rows]
            return d

    def upsert_bom(self, bom: BillOfMaterial) -> Dict[str, Any]:
        now = _utc_now_iso()
        with self._conn() as conn:
            existing = conn.execute("SELECT uuid_id, created_at FROM bill_of_materials WHERE bom_code = ?", (bom.bom_code,)).fetchone()
            uid = existing["uuid_id"] if existing else str(uuid.uuid4())
            created = existing["created_at"] if existing else now
            conn.execute(
                """
                INSERT INTO bill_of_materials (
                    uuid_id, bom_code, name, finished_sku_code, output_qty,
                    batch_yield_pct, is_active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(bom_code) DO UPDATE SET
                    name=excluded.name, finished_sku_code=excluded.finished_sku_code,
                    output_qty=excluded.output_qty, batch_yield_pct=excluded.batch_yield_pct,
                    is_active=excluded.is_active, updated_at=excluded.updated_at
                """,
                (
                    uid, bom.bom_code, bom.name, bom.finished_sku_code,
                    bom.output_qty, bom.batch_yield_pct, 1 if bom.is_active else 0,
                    created, now,
                ),
            )
            conn.execute("DELETE FROM bom_lines WHERE bom_id = ?", (uid,))
            for line in bom.lines:
                conn.execute(
                    """
                    INSERT INTO bom_lines (
                        uuid_id, bom_id, component_sku_code, component_name, qty_per_unit, scrap_factor, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()), uid, line.component_sku_code,
                        line.component_name, line.qty_per_unit, line.scrap_factor, now,
                    ),
                )
        return self.get_bom(bom.bom_code)  # type: ignore[return-value]

    def delete_bom(self, bom_code: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM bill_of_materials WHERE bom_code = ?", (bom_code,))
            return cur.rowcount > 0

    # --- Work Centers & Fleet CRUD ---
    def list_work_centers(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM work_centers ORDER BY code").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["is_active"] = bool(d["is_active"])
                out.append(d)
            return out

    def get_work_center(self, code: str) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            r = conn.execute("SELECT * FROM work_centers WHERE code = ?", (code,)).fetchone()
            if not r:
                return None
            d = dict(r)
            d["is_active"] = bool(d["is_active"])
            return d

    def upsert_work_center(self, wc: WorkCenterConstraint) -> Dict[str, Any]:
        now = _utc_now_iso()
        with self._conn() as conn:
            existing = conn.execute("SELECT uuid_id, created_at FROM work_centers WHERE code = ?", (wc.code,)).fetchone()
            uid = existing["uuid_id"] if existing else str(uuid.uuid4())
            created = existing["created_at"] if existing else now
            conn.execute(
                """
                INSERT INTO work_centers (
                    uuid_id, code, name, plant_code, max_hours_per_shift,
                    max_capacity_kg_per_shift, hourly_operating_cost, is_active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(code) DO UPDATE SET
                    name=excluded.name, plant_code=excluded.plant_code,
                    max_hours_per_shift=excluded.max_hours_per_shift,
                    max_capacity_kg_per_shift=excluded.max_capacity_kg_per_shift,
                    hourly_operating_cost=excluded.hourly_operating_cost,
                    is_active=excluded.is_active, updated_at=excluded.updated_at
                """,
                (
                    uid, wc.code, wc.name, wc.plant_code, wc.max_hours_per_shift,
                    wc.max_capacity_kg_per_shift, wc.hourly_operating_cost,
                    1 if wc.is_active else 0, created, now,
                ),
            )
        return self.get_work_center(wc.code)  # type: ignore[return-value]

    def delete_work_center(self, code: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM work_centers WHERE code = ?", (code,))
            return cur.rowcount > 0

    def get_fleet(self, operational_date: Optional[str] = None) -> Dict[str, Any]:
        op_date = operational_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM fleet_constraints WHERE operational_date = ?", (op_date,)).fetchone()
            if not row:
                row = conn.execute("SELECT * FROM fleet_constraints ORDER BY operational_date DESC LIMIT 1").fetchone()
            if row:
                return dict(row)
        default_fleet = FleetConstraint()
        return {
            "operational_date": op_date,
            "max_weight_kg": default_fleet.max_weight_kg,
            "max_volume_m3": default_fleet.max_volume_m3,
        }

    def save_fleet(self, fleet: FleetConstraint, operational_date: Optional[str] = None) -> Dict[str, Any]:
        op_date = operational_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        now = _utc_now_iso()
        with self._conn() as conn:
            existing = conn.execute("SELECT uuid_id, created_at FROM fleet_constraints WHERE operational_date = ?", (op_date,)).fetchone()
            uid = existing["uuid_id"] if existing else str(uuid.uuid4())
            created = existing["created_at"] if existing else now
            conn.execute(
                """
                INSERT INTO fleet_constraints (
                    uuid_id, operational_date, max_weight_kg, max_volume_m3, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(operational_date) DO UPDATE SET
                    max_weight_kg=excluded.max_weight_kg, max_volume_m3=excluded.max_volume_m3,
                    updated_at=excluded.updated_at
                """,
                (uid, op_date, fleet.max_weight_kg, fleet.max_volume_m3, created, now),
            )
        return self.get_fleet(op_date)

    # --- Work Orders CRUD ---
    def list_work_orders(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM work_orders ORDER BY priority, wo_number").fetchall()
            return [dict(r) for r in rows]

    def get_work_order(self, wo_number: str) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            r = conn.execute("SELECT * FROM work_orders WHERE wo_number = ?", (wo_number,)).fetchone()
            return dict(r) if r else None

    def upsert_work_order(self, wo: WorkOrder) -> Dict[str, Any]:
        now = _utc_now_iso()
        sched = wo.scheduled_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._conn() as conn:
            existing = conn.execute("SELECT uuid_id, created_at FROM work_orders WHERE wo_number = ?", (wo.wo_number,)).fetchone()
            uid = existing["uuid_id"] if existing else str(uuid.uuid4())
            created = existing["created_at"] if existing else now
            conn.execute(
                """
                INSERT INTO work_orders (
                    uuid_id, wo_number, bom_code, target_sku_code, target_product_name,
                    work_center_code, target_qty, min_material_grade, min_material_rsl,
                    hours_per_unit, production_value_per_unit, penalty_delay_per_unit,
                    priority, scheduled_date, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(wo_number) DO UPDATE SET
                    bom_code=excluded.bom_code, target_sku_code=excluded.target_sku_code,
                    target_product_name=excluded.target_product_name,
                    work_center_code=excluded.work_center_code, target_qty=excluded.target_qty,
                    min_material_grade=excluded.min_material_grade,
                    min_material_rsl=excluded.min_material_rsl,
                    hours_per_unit=excluded.hours_per_unit,
                    production_value_per_unit=excluded.production_value_per_unit,
                    penalty_delay_per_unit=excluded.penalty_delay_per_unit,
                    priority=excluded.priority, scheduled_date=excluded.scheduled_date,
                    status=excluded.status, updated_at=excluded.updated_at
                """,
                (
                    uid, wo.wo_number, wo.bom_code, wo.target_sku_code, wo.target_product_name,
                    wo.work_center_code, wo.target_qty, wo.min_material_grade, wo.min_material_rsl,
                    wo.hours_per_unit, wo.production_value_per_unit, wo.penalty_delay_per_unit,
                    wo.priority, sched, wo.status, created, now,
                ),
            )
        return self.get_work_order(wo.wo_number)  # type: ignore[return-value]

    def delete_work_order(self, wo_number: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM work_orders WHERE wo_number = ?", (wo_number,))
            return cur.rowcount > 0

    # --- Optimization Sessions ---
    def save_optimization_result(self, result: OptimizationResult) -> str:
        session_id = str(uuid.uuid4())
        now = _utc_now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO optimization_sessions (
                    id, sector_mode, solver_status, solve_time_ms, total_revenue,
                    total_production_value, total_food_loss_cost, total_food_loss_units,
                    total_unmet_demand_cost, total_unmet_demand_units,
                    work_orders_fulfilled_units, qc_blocked_units, objective_value,
                    fefo_revenue, fefo_loss_cost, fefo_loss_units,
                    value_protected, efficiency_gain_pct, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id, result.sector_mode, result.solver_status, result.solve_time_ms,
                    result.total_revenue, result.total_production_value,
                    result.total_food_loss_cost, result.total_food_loss_units,
                    result.total_unmet_demand_cost, result.total_unmet_demand_units,
                    result.work_orders_fulfilled_units, result.qc_blocked_units,
                    result.objective_value, result.fefo_revenue, result.fefo_loss_cost,
                    result.fefo_loss_units, result.value_protected,
                    result.efficiency_gain_pct, now,
                ),
            )
            for a in result.allocations:
                conn.execute(
                    """
                    INSERT INTO allocation_items (
                        id, session_id, batch_id, commodity, batch_grade, batch_rsl,
                        customer_id, customer_name, channel, customer_min_grade, customer_min_rsl,
                        quantity, unit_price, total_price, sku_code, lot_number, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()), session_id, a.batch_id, a.commodity, a.batch_grade,
                        a.batch_rsl, a.customer_id, a.customer_name, a.channel,
                        a.customer_min_grade, a.customer_min_rsl, a.quantity,
                        a.unit_price, a.total_price, a.sku_code, a.lot_number, a.status, now, now,
                    ),
                )
            for wa in result.work_order_allocations:
                conn.execute(
                    """
                    INSERT INTO work_order_allocations (
                        id, session_id, wo_number, target_sku_code, target_product_name,
                        work_center_code, batch_id, lot_number, sku_code, commodity,
                        allocated_qty, planned_output_qty, production_value, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()), session_id, wa.wo_number, wa.target_sku_code,
                        wa.target_product_name, wa.work_center_code, wa.batch_id,
                        wa.lot_number, wa.sku_code, wa.commodity, wa.allocated_qty,
                        wa.planned_output_qty, wa.production_value, wa.status, now,
                    ),
                )
            for ub in result.unallocated_batches:
                conn.execute(
                    """
                    INSERT INTO unallocated_batches (
                        id, session_id, batch_id, commodity, remaining_stock, rsl,
                        grade, loss_cost, status, qc_status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()), session_id, ub.batch_id, ub.commodity,
                        ub.remaining_stock, ub.rsl, ub.grade, ub.loss_cost,
                        ub.status, ub.qc_status, now,
                    ),
                )
            for ud in result.unmet_demands:
                conn.execute(
                    """
                    INSERT INTO unmet_demands (
                        id, session_id, customer_id, customer_name, ordered,
                        fulfilled, unmet, penalty_cost, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()), session_id, ud.customer_id, ud.customer_name,
                        ud.ordered, ud.fulfilled, ud.unmet, ud.penalty_cost, now,
                    ),
                )
        return session_id

    def list_optimization_history(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM optimization_sessions ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def get_session_detail(self, session_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            s = conn.execute("SELECT * FROM optimization_sessions WHERE id = ?", (session_id,)).fetchone()
            if not s:
                return None
            out = dict(s)
            out["allocations"] = [
                dict(r) for r in conn.execute("SELECT * FROM allocation_items WHERE session_id = ?", (session_id,)).fetchall()
            ]
            out["work_order_allocations"] = [
                dict(r) for r in conn.execute("SELECT * FROM work_order_allocations WHERE session_id = ?", (session_id,)).fetchall()
            ]
            out["unallocated_batches"] = [
                dict(r) for r in conn.execute("SELECT * FROM unallocated_batches WHERE session_id = ?", (session_id,)).fetchall()
            ]
            out["unmet_demands"] = [
                dict(r) for r in conn.execute("SELECT * FROM unmet_demands WHERE session_id = ?", (session_id,)).fetchall()
            ]
            return out

    def update_allocation_status(
        self, session_id: str, batch_id: str, customer_id: str, status: str
    ) -> Optional[Dict[str, Any]]:
        now = _utc_now_iso()
        with self._conn() as conn:
            cur = conn.execute(
                """
                UPDATE allocation_items SET status = ?, updated_at = ?
                WHERE session_id = ? AND batch_id = ? AND customer_id = ?
                """,
                (status, now, session_id, batch_id, customer_id),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM allocation_items WHERE session_id = ? AND batch_id = ? AND customer_id = ?",
                (session_id, batch_id, customer_id),
            ).fetchone()
            return dict(row) if row else None


class SupabaseRepository(PanetraRepository):
    """Implementasi repository persisten Supabase PostgreSQL via PostgREST."""

    backend_name = "supabase"

    def __init__(self, client: Optional[Any] = None):
        self.client = client or create_supabase_client()

    @staticmethod
    def _from_batch_row(r: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": r["batch_id"],
            "uuid_id": r.get("id"),
            "commodity": r["commodity"],
            "stock": r["stock"],
            "grade": r["grade"],
            "rsl": r["rsl"],
            "unit_cost": float(r["unit_cost"]),
            "unit_weight_kg": float(r.get("unit_weight_kg", 1.0)),
            "unit_volume_m3": float(r.get("unit_volume_m3", 0.002)),
            "visual_condition": r.get("visual_condition", "Fresh"),
            "inbound_date": r.get("inbound_date"),
            "sector_mode": r.get("sector_mode", "agro_dc"),
            "sku_code": r.get("sku_code"),
            "lot_number": r.get("lot_number"),
            "material_type": r.get("material_type", "FG"),
            "qc_status": r.get("qc_status", "Passed"),
            "plant_code": r.get("plant_code", "DC-01"),
            "warehouse_zone": r.get("warehouse_zone", "Cold-A"),
        }

    @staticmethod
    def _from_order_row(r: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": r["customer_id"],
            "uuid_id": r.get("id"),
            "name": r["name"],
            "commodity": r["commodity"],
            "channel": r["channel"],
            "demand": r["demand"],
            "min_grade": r["min_grade"],
            "min_rsl": r["min_rsl"],
            "price_per_unit": float(r["price_per_unit"]),
            "anti_rejection_threshold": float(r.get("anti_rejection_threshold", 0.5)),
            "penalty_unmet": float(r.get("penalty_unmet", 2000.0)),
            "sector_mode": r.get("sector_mode", "agro_dc"),
            "sku_code": r.get("sku_code"),
            "order_type": r.get("order_type", "B2B_Sales"),
        }

    # --- Batches ---
    def list_batches(self, sector_mode: Optional[str] = None) -> List[Dict[str, Any]]:
        q = self.client.table("batches").select("*")
        if sector_mode and sector_mode != "hybrid":
            q = q.eq("sector_mode", sector_mode)
        res = q.order("batch_id").execute()
        return [self._from_batch_row(r) for r in (res.data or [])]

    def get_batch(self, batch_id: str) -> Optional[Dict[str, Any]]:
        res = self.client.table("batches").select("*").eq("batch_id", batch_id).execute()
        return self._from_batch_row(res.data[0]) if res.data else None

    def upsert_batch(self, batch: Batch) -> Dict[str, Any]:
        payload = {
            "batch_id": batch.id,
            "commodity": batch.commodity,
            "stock": batch.stock,
            "grade": batch.grade,
            "rsl": batch.rsl,
            "unit_cost": float(batch.unit_cost),
            "unit_weight_kg": float(batch.unit_weight_kg),
            "unit_volume_m3": float(batch.unit_volume_m3),
            "visual_condition": batch.visual_condition,
            "inbound_date": batch.inbound_date,
            "sector_mode": batch.sector_mode,
            "sku_code": batch.sku_code,
            "lot_number": batch.lot_number,
            "material_type": batch.material_type,
            "qc_status": batch.qc_status,
            "plant_code": batch.plant_code,
            "warehouse_zone": batch.warehouse_zone,
        }
        res = self.client.table("batches").upsert(payload, on_conflict="batch_id").execute()
        return self._from_batch_row(res.data[0])

    def delete_batch(self, batch_id: str) -> bool:
        res = self.client.table("batches").delete().eq("batch_id", batch_id).execute()
        return bool(res.data)

    # --- Orders ---
    def list_orders(self, sector_mode: Optional[str] = None) -> List[Dict[str, Any]]:
        q = self.client.table("customer_orders").select("*")
        if sector_mode and sector_mode != "hybrid":
            q = q.eq("sector_mode", sector_mode)
        res = q.order("customer_id").execute()
        return [self._from_order_row(r) for r in (res.data or [])]

    def get_order(self, customer_id: str) -> Optional[Dict[str, Any]]:
        res = self.client.table("customer_orders").select("*").eq("customer_id", customer_id).execute()
        return self._from_order_row(res.data[0]) if res.data else None

    def upsert_order(self, order: CustomerOrder) -> Dict[str, Any]:
        payload = {
            "customer_id": order.id,
            "name": order.name,
            "commodity": order.commodity,
            "channel": order.channel,
            "demand": order.demand,
            "min_grade": order.min_grade,
            "min_rsl": order.min_rsl,
            "price_per_unit": float(order.price_per_unit),
            "anti_rejection_threshold": float(order.anti_rejection_threshold),
            "penalty_unmet": float(order.penalty_unmet),
            "sector_mode": order.sector_mode,
            "sku_code": order.sku_code,
            "order_type": order.order_type,
        }
        res = self.client.table("customer_orders").upsert(payload, on_conflict="customer_id").execute()
        return self._from_order_row(res.data[0])

    def delete_order(self, customer_id: str) -> bool:
        res = self.client.table("customer_orders").delete().eq("customer_id", customer_id).execute()
        return bool(res.data)

    # --- SKUs ---
    def list_skus(self) -> List[Dict[str, Any]]:
        res = self.client.table("product_skus").select("*").order("sku_code").execute()
        return res.data or []

    def get_sku(self, sku_code: str) -> Optional[Dict[str, Any]]:
        res = self.client.table("product_skus").select("*").eq("sku_code", sku_code).execute()
        return res.data[0] if res.data else None

    def upsert_sku(self, sku: ProductSKU) -> Dict[str, Any]:
        res = self.client.table("product_skus").upsert(sku.model_dump(), on_conflict="sku_code").execute()
        return res.data[0]

    def delete_sku(self, sku_code: str) -> bool:
        res = self.client.table("product_skus").delete().eq("sku_code", sku_code).execute()
        return bool(res.data)

    # --- BOMs ---
    def list_boms(self) -> List[Dict[str, Any]]:
        boms = self.client.table("bill_of_materials").select("*").order("bom_code").execute().data or []
        lines = self.client.table("bom_lines").select("*").execute().data or []
        for bom in boms:
            bom["lines"] = [ln for ln in lines if ln["bom_id"] == bom["id"]]
        return boms

    def get_bom(self, bom_code: str) -> Optional[Dict[str, Any]]:
        res = self.client.table("bill_of_materials").select("*").eq("bom_code", bom_code).execute()
        if not res.data:
            return None
        bom = res.data[0]
        lines = self.client.table("bom_lines").select("*").eq("bom_id", bom["id"]).execute().data or []
        bom["lines"] = lines
        return bom

    def upsert_bom(self, bom: BillOfMaterial) -> Dict[str, Any]:
        sku_map = {s["sku_code"]: s["id"] for s in self.list_skus() if s.get("id")}
        header = {
            "bom_code": bom.bom_code,
            "name": bom.name,
            "finished_sku_id": sku_map.get(bom.finished_sku_code),
            "finished_sku_code": bom.finished_sku_code,
            "output_qty": float(bom.output_qty),
            "batch_yield_pct": float(bom.batch_yield_pct),
            "is_active": bom.is_active,
        }
        res = self.client.table("bill_of_materials").upsert(header, on_conflict="bom_code").execute()
        bom_id = res.data[0]["id"]
        self.client.table("bom_lines").delete().eq("bom_id", bom_id).execute()
        if bom.lines:
            line_rows = [
                {
                    "bom_id": bom_id,
                    "component_sku_id": sku_map.get(ln.component_sku_code),
                    "component_sku_code": ln.component_sku_code,
                    "component_name": ln.component_name,
                    "qty_per_unit": float(ln.qty_per_unit),
                    "scrap_factor": float(ln.scrap_factor),
                }
                for ln in bom.lines
            ]
            self.client.table("bom_lines").insert(line_rows).execute()
        return self.get_bom(bom.bom_code)  # type: ignore[return-value]

    def delete_bom(self, bom_code: str) -> bool:
        res = self.client.table("bill_of_materials").delete().eq("bom_code", bom_code).execute()
        return bool(res.data)

    # --- Work Centers & Fleet ---
    def list_work_centers(self) -> List[Dict[str, Any]]:
        res = self.client.table("work_centers").select("*").order("code").execute()
        return res.data or []

    def get_work_center(self, code: str) -> Optional[Dict[str, Any]]:
        res = self.client.table("work_centers").select("*").eq("code", code).execute()
        return res.data[0] if res.data else None

    def upsert_work_center(self, wc: WorkCenterConstraint) -> Dict[str, Any]:
        res = self.client.table("work_centers").upsert(wc.model_dump(), on_conflict="code").execute()
        return res.data[0]

    def delete_work_center(self, code: str) -> bool:
        res = self.client.table("work_centers").delete().eq("code", code).execute()
        return bool(res.data)

    def get_fleet(self, operational_date: Optional[str] = None) -> Dict[str, Any]:
        op_date = operational_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        res = self.client.table("fleet_constraints").select("*").eq("operational_date", op_date).execute()
        if res.data:
            return res.data[0]
        latest = self.client.table("fleet_constraints").select("*").order("operational_date", desc=True).limit(1).execute()
        if latest.data:
            return latest.data[0]
        d = FleetConstraint()
        return {"operational_date": op_date, "max_weight_kg": d.max_weight_kg, "max_volume_m3": d.max_volume_m3}

    def save_fleet(self, fleet: FleetConstraint, operational_date: Optional[str] = None) -> Dict[str, Any]:
        op_date = operational_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        payload = {
            "operational_date": op_date,
            "max_weight_kg": float(fleet.max_weight_kg),
            "max_volume_m3": float(fleet.max_volume_m3),
        }
        res = self.client.table("fleet_constraints").upsert(payload, on_conflict="operational_date").execute()
        return res.data[0]

    # --- Work Orders ---
    def list_work_orders(self) -> List[Dict[str, Any]]:
        res = self.client.table("work_orders").select("*").order("priority").execute()
        return res.data or []

    def get_work_order(self, wo_number: str) -> Optional[Dict[str, Any]]:
        res = self.client.table("work_orders").select("*").eq("wo_number", wo_number).execute()
        return res.data[0] if res.data else None

    def upsert_work_order(self, wo: WorkOrder) -> Dict[str, Any]:
        payload = wo.model_dump()
        if not payload.get("scheduled_date"):
            payload["scheduled_date"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        bom_row = self.get_bom(wo.bom_code)
        wc_row = self.get_work_center(wo.work_center_code)
        payload["bom_id"] = bom_row.get("id") if bom_row else None
        payload["work_center_id"] = wc_row.get("id") if wc_row else None
        res = self.client.table("work_orders").upsert(payload, on_conflict="wo_number").execute()
        return res.data[0]

    def delete_work_order(self, wo_number: str) -> bool:
        res = self.client.table("work_orders").delete().eq("wo_number", wo_number).execute()
        return bool(res.data)

    # --- Optimization Sessions ---
    def save_optimization_result(self, result: OptimizationResult) -> str:
        batch_uuid_map = {b["id"]: b.get("uuid_id") for b in self.list_batches() if b.get("uuid_id")}
        order_uuid_map = {o["id"]: o.get("uuid_id") for o in self.list_orders() if o.get("uuid_id")}
        wo_uuid_map = {w["wo_number"]: w.get("id") for w in self.list_work_orders() if w.get("id")}

        session_payload = {
            "sector_mode": result.sector_mode,
            "solver_status": result.solver_status,
            "solve_time_ms": float(result.solve_time_ms),
            "total_revenue": float(result.total_revenue),
            "total_production_value": float(result.total_production_value),
            "total_food_loss_cost": float(result.total_food_loss_cost),
            "total_food_loss_units": result.total_food_loss_units,
            "total_unmet_demand_cost": float(result.total_unmet_demand_cost),
            "total_unmet_demand_units": result.total_unmet_demand_units,
            "work_orders_fulfilled_units": result.work_orders_fulfilled_units,
            "qc_blocked_units": result.qc_blocked_units,
            "objective_value": float(result.objective_value),
            "fefo_revenue": float(result.fefo_revenue),
            "fefo_loss_cost": float(result.fefo_loss_cost),
            "fefo_loss_units": result.fefo_loss_units,
            "value_protected": float(result.value_protected),
            "efficiency_gain_pct": float(result.efficiency_gain_pct),
        }
        session_res = self.client.table("optimization_sessions").insert(session_payload).execute()
        session_id = session_res.data[0]["id"]

        if result.allocations:
            self.client.table("allocation_items").insert(
                [
                    {
                        "session_id": session_id,
                        "batch_ref_id": batch_uuid_map.get(a.batch_id),
                        "batch_id": a.batch_id,
                        "commodity": a.commodity,
                        "batch_grade": a.batch_grade,
                        "batch_rsl": a.batch_rsl,
                        "customer_ref_id": order_uuid_map.get(a.customer_id),
                        "customer_id": a.customer_id,
                        "customer_name": a.customer_name,
                        "channel": a.channel,
                        "customer_min_grade": a.customer_min_grade,
                        "customer_min_rsl": a.customer_min_rsl,
                        "quantity": a.quantity,
                        "unit_price": float(a.unit_price),
                        "total_price": float(a.total_price),
                        "sku_code": a.sku_code,
                        "lot_number": a.lot_number,
                        "status": a.status,
                    }
                    for a in result.allocations
                ]
            ).execute()

        if result.work_order_allocations:
            self.client.table("work_order_allocations").insert(
                [
                    {
                        "session_id": session_id,
                        "work_order_ref_id": wo_uuid_map.get(wa.wo_number),
                        "wo_number": wa.wo_number,
                        "target_sku_code": wa.target_sku_code,
                        "target_product_name": wa.target_product_name,
                        "work_center_code": wa.work_center_code,
                        "batch_ref_id": batch_uuid_map.get(wa.batch_id),
                        "batch_id": wa.batch_id,
                        "lot_number": wa.lot_number,
                        "sku_code": wa.sku_code,
                        "commodity": wa.commodity,
                        "allocated_qty": wa.allocated_qty,
                        "planned_output_qty": wa.planned_output_qty,
                        "production_value": float(wa.production_value),
                        "status": wa.status,
                    }
                    for wa in result.work_order_allocations
                ]
            ).execute()

        if result.unallocated_batches:
            valid_unalloc = [
                {
                    "session_id": session_id,
                    "batch_ref_id": batch_uuid_map.get(u.batch_id),
                    "batch_id": u.batch_id,
                    "commodity": u.commodity,
                    "remaining_stock": u.remaining_stock,
                    "rsl": u.rsl,
                    "grade": u.grade,
                    "loss_cost": float(u.loss_cost),
                    "status": u.status,
                    "qc_status": u.qc_status,
                }
                for u in result.unallocated_batches
            ]
            self.client.table("unallocated_batches").insert(valid_unalloc).execute()

        if result.unmet_demands:
            self.client.table("unmet_demands").insert(
                [
                    {
                        "session_id": session_id,
                        "customer_ref_id": order_uuid_map.get(ud.customer_id),
                        "customer_id": ud.customer_id,
                        "customer_name": ud.customer_name,
                        "ordered": ud.ordered,
                        "fulfilled": ud.fulfilled,
                        "unmet": ud.unmet,
                        "penalty_cost": float(ud.penalty_cost),
                    }
                    for ud in result.unmet_demands
                ]
            ).execute()

        return session_id

    def list_optimization_history(self, limit: int = 20) -> List[Dict[str, Any]]:
        res = self.client.table("optimization_sessions").select("*").order("created_at", desc=True).limit(limit).execute()
        return res.data or []

    def get_session_detail(self, session_id: str) -> Optional[Dict[str, Any]]:
        res = self.client.table("optimization_sessions").select("*").eq("id", session_id).execute()
        if not res.data:
            return None
        out = res.data[0]
        out["allocations"] = self.client.table("allocation_items").select("*").eq("session_id", session_id).execute().data or []
        out["work_order_allocations"] = self.client.table("work_order_allocations").select("*").eq("session_id", session_id).execute().data or []
        out["unallocated_batches"] = self.client.table("unallocated_batches").select("*").eq("session_id", session_id).execute().data or []
        out["unmet_demands"] = self.client.table("unmet_demands").select("*").eq("session_id", session_id).execute().data or []
        return out

    def update_allocation_status(
        self, session_id: str, batch_id: str, customer_id: str, status: str
    ) -> Optional[Dict[str, Any]]:
        res = (
            self.client.table("allocation_items")
            .update({"status": status})
            .eq("session_id", session_id)
            .eq("batch_id", batch_id)
            .eq("customer_id", customer_id)
            .execute()
        )
        return res.data[0] if res.data else None


_REPO_CACHE: Optional[PanetraRepository] = None


def reset_repository_cache() -> None:
    global _REPO_CACHE
    _REPO_CACHE = None


def get_repository() -> PanetraRepository:
    """Factory repository aktif (Supabase jika dikonfigurasi lengkap, selain itu SQLite lokal)."""
    global _REPO_CACHE
    if _REPO_CACHE is not None:
        return _REPO_CACHE

    settings = get_db_settings()
    backend = settings["backend"]
    has_supabase_creds = bool(settings["supabase_url"] and settings["supabase_service_role_key"])

    if backend == "supabase" or (backend == "auto" and has_supabase_creds):
        _REPO_CACHE = SupabaseRepository()
    else:
        _REPO_CACHE = SQLiteRepository(settings["sqlite_path"])
    return _REPO_CACHE
