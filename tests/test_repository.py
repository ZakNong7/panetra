from types import SimpleNamespace
import pytest

from core.models import (
    Batch,
    CustomerOrder,
    FleetConstraint,
    ProductSKU,
    BillOfMaterial,
    BOMLine,
    WorkCenterConstraint,
    WorkOrder,
)
from core.solver import PanetraSolver
from db.client import get_db_settings, create_supabase_client
from db.repository import (
    SQLiteRepository,
    SupabaseRepository,
    get_repository,
    reset_repository_cache,
)


def test_sqlite_full_crud_all_modules(tmp_path):
    """TC-DB-01: Menguji siklus Create, Read, Update, Delete penuh pada semua modul di SQLiteRepository."""
    repo = SQLiteRepository(str(tmp_path / "crud.db"))

    # 1. Batches CRUD
    b = Batch(id="B-TEST", commodity="Tomat Test", sku_code="SKU-T", lot_number="LOT-T1", stock=100, grade="A", rsl=5, unit_cost=8000, sector_mode="manufacturing_fnb")
    created_b = repo.upsert_batch(b)
    assert created_b["id"] == "B-TEST"
    assert repo.get_batch("B-TEST")["stock"] == 100
    b.stock = 150
    b.qc_status = "Hold"
    assert repo.upsert_batch(b)["qc_status"] == "Hold"
    assert len(repo.list_batches("manufacturing_fnb")) == 1
    assert repo.delete_batch("B-TEST") is True
    assert repo.delete_batch("B-TEST") is False
    assert repo.get_batch("B-TEST") is None

    # 2. Customer Orders CRUD
    o = CustomerOrder(id="O-TEST", name="PT Test", commodity="Tomat Test", channel="OEM Manufacturing", demand=200, min_grade="B", min_rsl=2, price_per_unit=15000, sector_mode="manufacturing_fnb")
    assert repo.upsert_order(o)["id"] == "O-TEST"
    o.demand = 250
    assert repo.upsert_order(o)["demand"] == 250
    assert len(repo.list_orders("manufacturing_fnb")) == 1
    assert repo.delete_order("O-TEST") is True
    assert repo.get_order("O-TEST") is None

    # 3. SKUs CRUD
    sku = ProductSKU(sku_code="SKU-TEST", name="Material Test", material_type="RAW", standard_cost=9000, shelf_life_days=6)
    assert repo.upsert_sku(sku)["sku_code"] == "SKU-TEST"
    assert repo.get_sku("SKU-TEST")["name"] == "Material Test"
    assert len(repo.list_skus()) == 1
    assert repo.delete_sku("SKU-TEST") is True
    assert repo.get_sku("SKU-TEST") is None

    # 4. BOMs CRUD
    bom = BillOfMaterial(
        bom_code="BOM-T",
        name="BOM Test",
        finished_sku_code="SKU-FG-T",
        lines=[BOMLine(component_sku_code="SKU-RM-T", component_name="RM", qty_per_unit=0.5)],
    )
    saved_bom = repo.upsert_bom(bom)
    assert saved_bom["bom_code"] == "BOM-T"
    assert len(saved_bom["lines"]) == 1
    assert len(repo.list_boms()) == 1
    assert repo.delete_bom("BOM-T") is True
    assert repo.get_bom("BOM-T") is None

    # 5. Work Centers & Fleet CRUD
    wc = WorkCenterConstraint(code="WC-T", name="Line Test", max_hours_per_shift=10.0)
    assert repo.upsert_work_center(wc)["code"] == "WC-T"
    assert repo.get_work_center("WC-T")["max_hours_per_shift"] == 10.0
    assert len(repo.list_work_centers()) == 1
    assert repo.delete_work_center("WC-T") is True

    default_fleet = repo.get_fleet("2026-12-12")
    assert default_fleet["max_weight_kg"] == 10000.0
    saved_fleet = repo.save_fleet(FleetConstraint(max_weight_kg=7500.0, max_volume_m3=20.0), "2026-12-12")
    assert saved_fleet["max_weight_kg"] == 7500.0

    # 6. Work Orders CRUD
    wo = WorkOrder(wo_number="WO-T", bom_code="BOM-T", target_sku_code="SKU-FG", target_product_name="FG", work_center_code="WC-T", target_qty=100, production_value_per_unit=20000)
    assert repo.upsert_work_order(wo)["wo_number"] == "WO-T"
    assert repo.get_work_order("WO-T")["target_qty"] == 100
    assert len(repo.list_work_orders()) == 1
    assert repo.delete_work_order("WO-T") is True
    assert repo.get_work_order("WO-T") is None


def test_sqlite_seed_and_session_persistence(tmp_path):
    """TC-DB-02: Menguji seed dataset Manufaktur ERP & Agro serta penyimpanan sesi optimasi dan update status."""
    repo = SQLiteRepository(str(tmp_path / "sessions.db"))
    counts_mfg = repo.seed_dataset("manufacturing_fnb", reset=True)
    assert counts_mfg["batches"] == 12
    assert counts_mfg["work_orders"] == 3

    counts_agro = repo.seed_dataset("agro_dc", reset=True)
    assert counts_agro["batches"] == 18
    assert counts_agro["orders"] == 12

    # Jalankan optimasi dari data manufaktur & simpan sesi
    repo.seed_dataset("manufacturing_fnb", reset=True)
    batches = [Batch(**b) for b in repo.list_batches("manufacturing_fnb")]
    orders = [CustomerOrder(**o) for o in repo.list_orders("manufacturing_fnb")]
    boms = [BillOfMaterial(**bm) for bm in repo.list_boms()]
    wos = [WorkOrder(**w) for w in repo.list_work_orders()]
    wcs = [WorkCenterConstraint(**wc) for wc in repo.list_work_centers()]

    res = PanetraSolver().solve(batches, orders, boms=boms, work_orders=wos, work_centers=wcs, sector_mode="manufacturing_fnb")
    sid = repo.save_optimization_result(res)

    history = repo.list_optimization_history(limit=5)
    assert len(history) == 1
    assert history[0]["id"] == sid

    detail = repo.get_session_detail(sid)
    assert detail is not None
    assert len(detail["allocations"]) > 0
    assert len(detail["work_order_allocations"]) > 0

    first_alloc = detail["allocations"][0]
    updated = repo.update_allocation_status(sid, first_alloc["batch_id"], first_alloc["customer_id"], "Approved")
    assert updated is not None
    assert updated["status"] == "Approved"
    assert repo.update_allocation_status(sid, "NONE", "NONE", "Approved") is None
    assert repo.get_session_detail("non-existent") is None


class _FakeTableQuery:
    def __init__(self, store, table_name):
        self.store = store
        self.table_name = table_name
        self._op = "select"
        self._payload = None
        self._filters = []
        self._limit = None

    def select(self, *_):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def upsert(self, payload, **_):
        self._op = "upsert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, n):
        self._limit = n
        return self

    def execute(self):
        rows = self.store.setdefault(self.table_name, [])

        def _matches(r):
            return all(r.get(k) == v for k, v in self._filters)

        if self._op == "select":
            matched = [dict(r) for r in rows if _matches(r)]
            if self._limit is not None:
                matched = matched[: self._limit]
            return SimpleNamespace(data=matched)
        if self._op in ("insert", "upsert"):
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            out = []
            for item in items:
                rec = dict(item)
                rec.setdefault("id", f"uuid-{len(rows) + 1}")
                rows.append(rec)
                out.append(rec)
            return SimpleNamespace(data=out)
        if self._op == "update":
            updated = []
            for r in rows:
                if _matches(r):
                    r.update(self._payload)
                    updated.append(dict(r))
            return SimpleNamespace(data=updated)
        if self._op == "delete":
            deleted = [r for r in rows if _matches(r)]
            self.store[self.table_name] = [r for r in rows if not _matches(r)]
            return SimpleNamespace(data=deleted)
        return SimpleNamespace(data=[])


class _FakeSupabaseClient:
    def __init__(self):
        self.store = {}

    def table(self, name):
        return _FakeTableQuery(self.store, name)


def test_supabase_repository_with_mock_client():
    """TC-DB-03: Menguji seluruh metode CRUD SupabaseRepository menggunakan fake PostgREST client."""
    fake = _FakeSupabaseClient()
    repo = SupabaseRepository(client=fake)

    b = Batch(id="SB01", commodity="Puree", sku_code="SKU-P", stock=50, grade="A", rsl=4, unit_cost=5000)
    assert repo.upsert_batch(b)["id"] == "SB01"
    assert repo.get_batch("SB01")["commodity"] == "Puree"
    assert len(repo.list_batches()) == 1
    assert repo.delete_batch("SB01") is True

    o = CustomerOrder(id="SO01", name="PT Maju", commodity="Puree", channel="Modern Retail", demand=40, min_grade="B", min_rsl=2, price_per_unit=9000)
    assert repo.upsert_order(o)["id"] == "SO01"
    assert repo.get_order("SO01")["name"] == "PT Maju"
    assert len(repo.list_orders()) == 1
    assert repo.delete_order("SO01") is True

    sku = ProductSKU(sku_code="SKU-1", name="Test SKU")
    assert repo.upsert_sku(sku)["sku_code"] == "SKU-1"
    assert len(repo.list_skus()) == 1
    assert repo.delete_sku("SKU-1") is True

    bom = BillOfMaterial(bom_code="B-1", name="B1", finished_sku_code="FG1", lines=[BOMLine(component_sku_code="RM1", component_name="RM1", qty_per_unit=1.0)])
    assert repo.upsert_bom(bom)["bom_code"] == "B-1"
    assert len(repo.list_boms()) == 1
    assert repo.delete_bom("B-1") is True

    wc = WorkCenterConstraint(code="WC1", name="Line 1")
    assert repo.upsert_work_center(wc)["code"] == "WC1"
    assert len(repo.list_work_centers()) == 1
    assert repo.delete_work_center("WC1") is True

    assert repo.get_fleet("2026-12-12")["max_weight_kg"] == 10000.0
    assert repo.save_fleet(FleetConstraint(max_weight_kg=6000.0), "2026-12-12")["max_weight_kg"] == 6000.0

    wo = WorkOrder(wo_number="WO-1", bom_code="B-1", target_sku_code="FG1", target_product_name="FG1", work_center_code="WC1", target_qty=20)
    assert repo.upsert_work_order(wo)["wo_number"] == "WO-1"
    assert len(repo.list_work_orders()) == 1
    assert repo.delete_work_order("WO-1") is True

    res = PanetraSolver().solve([b], [o])
    sid = repo.save_optimization_result(res)
    assert len(repo.list_optimization_history()) == 1
    assert repo.get_session_detail(sid) is not None
    assert repo.update_allocation_status(sid, "SB01", "SO01", "Approved")["status"] == "Approved"


def test_db_client_validation_and_factory(monkeypatch):
    """TC-DB-04: Validasi error saat kredensial Supabase kosong dan factory cache repository."""
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_KEY", "")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    with pytest.raises(ValueError):
        create_supabase_client()

    settings = get_db_settings()
    assert settings["backend"] in ("sqlite", "auto", "supabase")
    monkeypatch.delenv("PANETRA_DB_BACKEND", raising=False)
    assert get_db_settings()["backend"] == "supabase"
    monkeypatch.setenv("PANETRA_DB_BACKEND", "sqlite")
    reset_repository_cache()
    r1 = get_repository()
    r2 = get_repository()
    assert r1 is r2
