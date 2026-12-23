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
    GRADE_RANK,
)
from core.solver import PanetraSolver
from core.fefo_baseline import FEFOBaseline
from core.benchmark import get_manufacturing_erp_dataset, run_benchmark


def test_manufacturing_erp_optimal_and_bom_stoichiometry():
    """TC-ERP-01: Solver mengalokasikan lot bahan baku ke Work Order sesuai rasio BOM & tanpa melanggar stok."""
    ds = get_manufacturing_erp_dataset()
    solver = PanetraSolver(weight_revenue=1.0, weight_food_loss=2.5, weight_unmet_demand=1.0)
    res = solver.solve(
        batches=ds["batches"],
        orders=ds["orders"],
        fleet=ds["fleet"],
        boms=ds["boms"],
        work_orders=ds["work_orders"],
        work_centers=ds["work_centers"],
        sector_mode="manufacturing_fnb",
    )

    assert res.solver_status == "Optimal"
    assert res.sector_mode == "manufacturing_fnb"
    assert res.work_orders_fulfilled_units > 0
    assert res.total_production_value > 0
    assert len(res.work_order_allocations) > 0

    # Validasi rasio BOM per Work Order
    bom_map = {b.bom_code: b for b in ds["boms"]}
    wo_map = {w.wo_number: w for w in ds["work_orders"]}
    batch_map = {b.id: b for b in ds["batches"]}

    for wo in ds["work_orders"]:
        wo_items = [w for w in res.work_order_allocations if w.wo_number == wo.wo_number]
        if not wo_items:
            continue
        planned_qty = wo_items[0].planned_output_qty
        bom = bom_map[wo.bom_code]
        for line in bom.lines:
            eff_qty = line.effective_qty_per_output(bom.batch_yield_pct, bom.output_qty)
            used_for_comp = sum(
                item.allocated_qty
                for item in wo_items
                if batch_map[item.batch_id].effective_sku == line.component_sku_code
            )
            assert used_for_comp >= eff_qty * planned_qty - 1e-6


def test_qc_quarantine_and_hold_guardrail():
    """TC-ERP-02: Batch dengan qc_status Hold atau Quarantine wajib diblokir total dari alokasi."""
    ds = get_manufacturing_erp_dataset()
    solver = PanetraSolver()
    res = solver.solve(
        batches=ds["batches"],
        orders=ds["orders"],
        fleet=ds["fleet"],
        boms=ds["boms"],
        work_orders=ds["work_orders"],
        work_centers=ds["work_centers"],
        sector_mode="manufacturing_fnb",
    )

    blocked_ids = {b.id for b in ds["batches"] if b.qc_status != "Passed"}
    assert blocked_ids == {"M08", "M12"}
    assert res.qc_blocked_units == 300  # 120 + 180 kg

    for a in res.allocations:
        assert a.batch_id not in blocked_ids
    for wa in res.work_order_allocations:
        assert wa.batch_id not in blocked_ids

    unalloc_blocked = [u for u in res.unallocated_batches if u.batch_id in blocked_ids]
    assert len(unalloc_blocked) == 2
    assert all("QC " in u.status for u in unalloc_blocked)

    # FEFO baseline juga wajib memblokir QC Hold/Quarantine
    fefo = FEFOBaseline().allocate(ds["batches"], ds["orders"], boms=ds["boms"], work_orders=ds["work_orders"])
    for fa in fefo["allocations"]:
        assert fa.batch_id not in blocked_ids


def test_work_center_line_capacity_and_scrap_factor():
    """TC-ERP-03: Kapasitas jam shift Work Center dan scrap factor BOM membatasi output produksi."""
    sku = ProductSKU(sku_code="SKU-RM-A", name="Bahan A", material_type="RAW", standard_cost=5000, shelf_life_days=5)
    assert sku.sku_code == "SKU-RM-A"

    bom = BillOfMaterial(
        bom_code="BOM-SCRAP",
        name="Resep dengan Scrap 20%",
        finished_sku_code="SKU-FG-A",
        output_qty=1.0,
        batch_yield_pct=100.0,
        lines=[BOMLine(component_sku_code="SKU-RM-A", component_name="Bahan A", qty_per_unit=1.0, scrap_factor=0.2)],
    )
    # 1.0 / (1 - 0.2) = 1.25 kg per unit
    assert bom.lines[0].effective_qty_per_output() == pytest.approx(1.25)

    wc = WorkCenterConstraint(code="LINE-1", name="Line 1", max_hours_per_shift=2.0, max_capacity_kg_per_shift=500.0)
    wo = WorkOrder(
        wo_number="WO-CAP",
        bom_code="BOM-SCRAP",
        target_sku_code="SKU-FG-A",
        target_product_name="Produk A",
        work_center_code="LINE-1",
        target_qty=200,
        hours_per_unit=0.05,  # 200 * 0.05 = 10 jam > 2 jam max -> max output = 40 unit
        production_value_per_unit=20000,
        penalty_delay_per_unit=1000,
    )
    batches = [
        Batch(id="L01", commodity="Bahan A", sku_code="SKU-RM-A", material_type="RAW", stock=500, grade="A", rsl=4, unit_cost=5000)
    ]

    res = PanetraSolver().solve(
        batches=batches,
        orders=[],
        boms=[bom],
        work_orders=[wo],
        work_centers=[wc],
        sector_mode="manufacturing_fnb",
    )
    assert res.solver_status == "Optimal"
    assert res.work_orders_fulfilled_units == 40
    assert len(res.unfulfilled_work_orders) == 1
    assert res.unfulfilled_work_orders[0].shortfall_qty == 160


def test_work_order_missing_bom_or_missing_material():
    """TC-ERP-04: Work Order tanpa BOM aktif atau kekurangan komponen tidak memproduksi unit fiktif."""
    batches = [Batch(id="L02", commodity="X", sku_code="SKU-X", stock=100, grade="A", rsl=5, unit_cost=1000)]
    bom_missing_comp = BillOfMaterial(
        bom_code="BOM-MISS",
        name="Missing Component",
        finished_sku_code="SKU-FG-M",
        lines=[BOMLine(component_sku_code="SKU-NOT-EXIST", component_name="Ghost", qty_per_unit=1.0)],
    )
    wos = [
        WorkOrder(wo_number="WO-NOBOM", bom_code="UNKNOWN", target_sku_code="SKU-Y", target_product_name="Y", work_center_code="L1", target_qty=50, production_value_per_unit=5000),
        WorkOrder(wo_number="WO-NOCOMP", bom_code="BOM-MISS", target_sku_code="SKU-FG-M", target_product_name="M", work_center_code="L1", target_qty=50, production_value_per_unit=5000),
    ]
    res = PanetraSolver().solve(batches=batches, orders=[], boms=[bom_missing_comp], work_orders=wos)
    assert res.work_orders_fulfilled_units == 0
    assert len(res.unfulfilled_work_orders) == 2


def test_manufacturing_benchmark_beats_fefo():
    """TC-ERP-05: Benchmark Manufaktur F&B membuktikan Panetra MILP menyelamatkan nilai positif vs FEFO."""
    out = run_benchmark(mode="manufacturing_fnb")
    assert out["mode"] == "manufacturing_fnb"
    assert out["panetra"].solver_status == "Optimal"
    assert out["comparison"]["value_protected_rp"] > 0
    assert out["panetra"].total_food_loss_units == 0
