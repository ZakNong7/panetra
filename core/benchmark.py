import sys
import os
from typing import List, Dict, Tuple

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

try:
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
    from core.solver import PanetraSolver
    from core.fefo_baseline import FEFOBaseline
except ImportError:
    from .models import (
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
    from .solver import PanetraSolver
    from .fefo_baseline import FEFOBaseline


def get_realistic_dc_dataset() -> Tuple[List[Batch], List[CustomerOrder], FleetConstraint]:
    """
    Dataset simulasi harian Distribution Center 5 Sayuran Inti PANETRA
    (18 batch lintas Tomat Roma, Cabai Merah, Wortel Brastagi, Kubis Hijau, Kentang Granola; 12 pesanan B2B).
    """
    batches = [
        Batch(id="B01", commodity="Tomat Roma", sku_code="SKU-RM-TOM", stock=350, grade="A", rsl=7, unit_cost=9000, visual_condition="Fresh", warehouse_zone="Zona-3 Sedang"),
        Batch(id="B02", commodity="Tomat Roma", sku_code="SKU-RM-TOM", stock=300, grade="A", rsl=5, unit_cost=9000, visual_condition="Fresh", warehouse_zone="Zona-3 Sedang"),
        Batch(id="B03", commodity="Tomat Roma", sku_code="SKU-RM-TOM", stock=250, grade="A", rsl=2, unit_cost=9000, visual_condition="Mature", warehouse_zone="Zona-1 Dingin"),
        Batch(id="B04", commodity="Tomat Roma", sku_code="SKU-RM-TOM", stock=400, grade="B", rsl=4, unit_cost=7500, visual_condition="Medium", warehouse_zone="Zona-3 Sedang"),
        Batch(id="B05", commodity="Tomat Roma", sku_code="SKU-RM-TOM", stock=200, grade="B", rsl=2, unit_cost=7500, visual_condition="Mature", warehouse_zone="General"),
        Batch(id="B06", commodity="Tomat Roma", sku_code="SKU-RM-TOM", stock=300, grade="C", rsl=2, unit_cost=5500, visual_condition="Mature", warehouse_zone="Zona-3 Sedang"),
        Batch(id="B07", commodity="Cabai Merah", sku_code="SKU-RM-CAB", stock=200, grade="A", rsl=6, unit_cost=28000, visual_condition="Fresh", warehouse_zone="Zona-2 Sejuk"),
        Batch(id="B08", commodity="Cabai Merah", sku_code="SKU-RM-CAB", stock=180, grade="A", rsl=3, unit_cost=28000, visual_condition="Medium", warehouse_zone="Zona-2 Sejuk"),
        Batch(id="B09", commodity="Cabai Merah", sku_code="SKU-RM-CAB", stock=220, grade="B", rsl=4, unit_cost=23000, visual_condition="Medium", warehouse_zone="General"),
        Batch(id="B10", commodity="Cabai Merah", sku_code="SKU-RM-CAB", stock=150, grade="B", rsl=2, unit_cost=23000, visual_condition="Mature", warehouse_zone="Zona-2 Sejuk"),
        Batch(id="B11", commodity="Wortel Brastagi", sku_code="SKU-RM-WOR", stock=450, grade="A", rsl=8, unit_cost=8000, visual_condition="Fresh", warehouse_zone="Zona-1 Dingin"),
        Batch(id="B12", commodity="Wortel Brastagi", sku_code="SKU-RM-WOR", stock=300, grade="B", rsl=4, unit_cost=6500, visual_condition="Medium", warehouse_zone="Zona-1 Dingin"),
        Batch(id="B13", commodity="Wortel Brastagi", sku_code="SKU-RM-WOR", stock=250, grade="B", rsl=2, unit_cost=6500, visual_condition="Mature", warehouse_zone="Zona-1 Dingin"),
        Batch(id="B14", commodity="Kubis Hijau", sku_code="SKU-RM-KUB", stock=500, grade="A", rsl=6, unit_cost=5000, visual_condition="Fresh", warehouse_zone="Zona-1 Dingin"),
        Batch(id="B15", commodity="Kubis Hijau", sku_code="SKU-RM-KUB", stock=350, grade="B", rsl=3, unit_cost=4000, visual_condition="Medium", warehouse_zone="Zona-1 Dingin"),
        Batch(id="B16", commodity="Kubis Hijau", sku_code="SKU-RM-KUB", stock=200, grade="C", rsl=1, unit_cost=3000, visual_condition="Mature", warehouse_zone="General"),
        Batch(id="B17", commodity="Kentang Granola", sku_code="SKU-RM-KEN", stock=600, grade="A", rsl=12, unit_cost=11000, visual_condition="Fresh", warehouse_zone="Zona-2 Sejuk"),
        Batch(id="B18", commodity="Kentang Granola", sku_code="SKU-RM-KEN", stock=400, grade="B", rsl=7, unit_cost=9500, visual_condition="Medium", warehouse_zone="Zona-2 Sejuk"),
    ]

    orders = [
        CustomerOrder(id="C01", name="Supermarket Segar Grand", commodity="Tomat Roma", channel="Modern Retail", demand=650, min_grade="A", min_rsl=5, price_per_unit=17500, anti_rejection_threshold=0.7, penalty_unmet=3000),
        CustomerOrder(id="C02", name="Supermarket Segar Grand", commodity="Cabai Merah", channel="Modern Retail", demand=350, min_grade="A", min_rsl=4, price_per_unit=38000, anti_rejection_threshold=0.6, penalty_unmet=5000),
        CustomerOrder(id="C03", name="Hypermarket Lottemart", commodity="Tomat Roma", channel="Modern Retail", demand=500, min_grade="B", min_rsl=4, price_per_unit=14500, anti_rejection_threshold=0.6, penalty_unmet=2500),
        CustomerOrder(id="C04", name="Hypermarket Lottemart", commodity="Kentang Granola", channel="Modern Retail", demand=700, min_grade="A", min_rsl=6, price_per_unit=16500, anti_rejection_threshold=0.5, penalty_unmet=2500),
        CustomerOrder(id="C05", name="Hotel Grand Papandayan", commodity="Wortel Brastagi", channel="Horeca", demand=450, min_grade="A", min_rsl=4, price_per_unit=13500, anti_rejection_threshold=0.5, penalty_unmet=2500),
        CustomerOrder(id="C06", name="Restoran Dapur Sunda", commodity="Tomat Roma", channel="Horeca", demand=300, min_grade="B", min_rsl=2, price_per_unit=12000, anti_rejection_threshold=0.5, penalty_unmet=1500),
        CustomerOrder(id="C07", name="Restoran Dapur Sunda", commodity="Cabai Merah", channel="Horeca", demand=250, min_grade="B", min_rsl=2, price_per_unit=30000, anti_rejection_threshold=0.5, penalty_unmet=3000),
        CustomerOrder(id="C08", name="Pabrik Saus Indosambal (Salvage)", commodity="Tomat Roma", channel="Food Processing", demand=350, min_grade="C", min_rsl=1, price_per_unit=9500, anti_rejection_threshold=0.5, penalty_unmet=1000),
        CustomerOrder(id="C09", name="Pabrik Saus Indosambal (Salvage)", commodity="Cabai Merah", channel="Food Processing", demand=150, min_grade="C", min_rsl=1, price_per_unit=24000, anti_rejection_threshold=0.6, penalty_unmet=1500),
        CustomerOrder(id="C10", name="Koperasi Pasar Caringin", commodity="Kubis Hijau", channel="Wholesale Market", demand=700, min_grade="B", min_rsl=2, price_per_unit=6500, anti_rejection_threshold=0.5, penalty_unmet=1000),
        CustomerOrder(id="C11", name="Koperasi Pasar Caringin", commodity="Wortel Brastagi", channel="Wholesale Market", demand=500, min_grade="B", min_rsl=2, price_per_unit=9500, anti_rejection_threshold=0.5, penalty_unmet=1200),
        CustomerOrder(id="C12", name="Katering Dapur Sehat (Salvage)", commodity="Kubis Hijau", channel="Food Processing", demand=200, min_grade="C", min_rsl=1, price_per_unit=4500, anti_rejection_threshold=0.4, penalty_unmet=800),
    ]

    fleet = FleetConstraint(max_weight_kg=8500.0, max_volume_m3=22.0)
    return batches, orders, fleet


def get_manufacturing_erp_dataset() -> Dict:
    """
    Dataset operasional Pengolahan & Pengemasan 5 Sayuran Inti (Standar ERP Odoo/SAP).
    100% berbasis 5 komoditas sayuran PANETRA (Kubis, Wortel, Tomat, Cabai, Kentang):
    Master SKU (dengan parameter pascapanen USDA/UC Davis/FAO/Balitsa), BOM, Work Centers,
    Work Orders (Fresh-Cut & Olahan Sayur), Lot Bahan Baku & FG (termasuk QC Hold/Quarantine).
    """
    skus = [
        ProductSKU(
            sku_code="SKU-RM-TOM", name="Tomat Roma", material_type="RAW", sector="manufacturing_fnb",
            uom="kg", standard_cost=9000, shelf_life_days=14, erp_external_id="MATNR-1001",
            ideal_zone="Zona 3: Sedang Penghasil Etilen (10–15°C)", min_temp_c=10.0, max_temp_c=15.0,
            humidity_rh="90–95%", ethylene_role="Producer",
            storage_tip="Simpan 10–15°C (hindari <10°C agar tidak chilling injury); wajib dipisah dari kubis & wortel.",
            shelf_life_note="Suhu ruang 4–7h → Cold storage lokal 11–16h (optimal 4–21h).",
        ),
        ProductSKU(
            sku_code="SKU-RM-CAB", name="Cabai Merah", material_type="RAW", sector="manufacturing_fnb",
            uom="kg", standard_cost=26000, shelf_life_days=21, erp_external_id="MATNR-1002",
            ideal_zone="Zona 2: Sejuk Berventilasi (7–10°C)", min_temp_c=7.0, max_temp_c=10.0,
            humidity_rh="90–95%", ethylene_role="Sensitive",
            storage_tip="Gunakan kemasan berventilasi/perforasi pada 7–10°C; hindari <7°C (pitting & biji menghitam).",
            shelf_life_note="Suhu ruang 3–6h → Cold storage lokal 14–29h (optimal 14–35h).",
        ),
        ProductSKU(
            sku_code="SKU-RM-WOR", name="Wortel Brastagi", material_type="RAW", sector="manufacturing_fnb",
            uom="kg", standard_cost=8000, shelf_life_days=30, erp_external_id="MATNR-1003",
            ideal_zone="Zona 1: Dingin Bebas Etilen (0–1°C)", min_temp_c=0.0, max_temp_c=1.0,
            humidity_rh="98–100%", ethylene_role="Sensitive",
            storage_tip="Potong pangkal daun (topping), pre-cooling cepat ke 0–1°C; wajib bebas etilen (hindari isocoumarin/pahit).",
            shelf_life_note="Suhu ruang 3–7h → Cold storage lokal 14–30h (optimal 120–270h).",
        ),
        ProductSKU(
            sku_code="SKU-RM-KUB", name="Kubis Hijau", material_type="RAW", sector="manufacturing_fnb",
            uom="kg", standard_cost=5000, shelf_life_days=30, erp_external_id="MATNR-1004",
            ideal_zone="Zona 1: Dingin Bebas Etilen (0–1°C)", min_temp_c=0.0, max_temp_c=1.0,
            humidity_rh="98–100%", ethylene_role="Sensitive",
            storage_tip="Pre-cooling segera ke 0–1°C (titik beku -0,8°C); jauhkan dari tomat agar daun tidak menguning/rontok.",
            shelf_life_note="Suhu ruang 3–5h → Cold storage lokal 21–30h (optimal 21–180h).",
        ),
        ProductSKU(
            sku_code="SKU-RM-KEN", name="Kentang Granola", material_type="RAW", sector="manufacturing_fnb",
            uom="kg", standard_cost=11000, shelf_life_days=60, erp_external_id="MATNR-1005",
            ideal_zone="Zona 2: Sejuk Gelap (4–10°C)", min_temp_c=4.0, max_temp_c=10.0,
            humidity_rh="90–95%", ethylene_role="Neutral",
            storage_tip="Wajib curing 15–20°C (5–10h), simpan gelap total (cegah solanin/hijau), hindari <4°C (pati jadi gula).",
            shelf_life_note="Suhu ruang 14–30h → Cold storage lokal 60–150h (optimal 150–300h).",
        ),
        ProductSKU(sku_code="SKU-FG-SAUS", name="Saus Sambal Tomat-Cabai 1kg", material_type="FG", sector="manufacturing_fnb", uom="kg", standard_cost=24000, shelf_life_days=30, erp_external_id="MATNR-2001"),
        ProductSKU(sku_code="SKU-FG-SOP", name="Paket Sayur Sop Fresh-Cut 1kg", material_type="FG", sector="manufacturing_fnb", uom="kg", standard_cost=16500, shelf_life_days=7, erp_external_id="MATNR-2002"),
        ProductSKU(sku_code="SKU-FG-PASTA", name="Pasta Tomat B2B", material_type="FG", sector="manufacturing_fnb", uom="kg", standard_cost=15500, shelf_life_days=21, erp_external_id="MATNR-2003"),
    ]

    boms = [
        BillOfMaterial(
            bom_code="BOM-SAUS-01",
            name="Resep Saus Sambal Tomat-Cabai",
            finished_sku_code="SKU-FG-SAUS",
            output_qty=1.0,
            batch_yield_pct=100.0,
            lines=[
                BOMLine(component_sku_code="SKU-RM-TOM", component_name="Tomat Roma", qty_per_unit=0.6, scrap_factor=0.0),
                BOMLine(component_sku_code="SKU-RM-CAB", component_name="Cabai Merah", qty_per_unit=0.4, scrap_factor=0.0),
            ],
        ),
        BillOfMaterial(
            bom_code="BOM-SOP-01",
            name="Resep Paket Sayur Sop Fresh-Cut (Wortel-Kubis-Kentang)",
            finished_sku_code="SKU-FG-SOP",
            output_qty=1.0,
            batch_yield_pct=100.0,
            lines=[
                BOMLine(component_sku_code="SKU-RM-WOR", component_name="Wortel Brastagi", qty_per_unit=0.4, scrap_factor=0.0),
                BOMLine(component_sku_code="SKU-RM-KUB", component_name="Kubis Hijau", qty_per_unit=0.35, scrap_factor=0.0),
                BOMLine(component_sku_code="SKU-RM-KEN", component_name="Kentang Granola", qty_per_unit=0.25, scrap_factor=0.0),
            ],
        ),
        BillOfMaterial(
            bom_code="BOM-PASTA-01",
            name="Resep Pasta Tomat Salvage Grade",
            finished_sku_code="SKU-FG-PASTA",
            output_qty=1.0,
            batch_yield_pct=100.0,
            lines=[
                BOMLine(component_sku_code="SKU-RM-TOM", component_name="Tomat Roma", qty_per_unit=1.0, scrap_factor=0.0),
            ],
        ),
    ]

    work_centers = [
        WorkCenterConstraint(code="LINE-OLAH-01", name="Lini Pengolahan & Sterilisasi Sayur", plant_code="PLANT-BDG-01", max_hours_per_shift=8.0, max_capacity_kg_per_shift=2500.0, hourly_operating_cost=350000),
        WorkCenterConstraint(code="LINE-FRESH-02", name="Lini Sortasi, Cuci & Kemas Fresh-Cut", plant_code="PLANT-BDG-01", max_hours_per_shift=8.0, max_capacity_kg_per_shift=2200.0, hourly_operating_cost=280000),
    ]

    work_orders = [
        WorkOrder(wo_number="WO-2026-101", bom_code="BOM-SAUS-01", target_sku_code="SKU-FG-SAUS", target_product_name="Saus Sambal Tomat-Cabai 1kg", work_center_code="LINE-OLAH-01", target_qty=700, min_material_grade="B", min_material_rsl=1, hours_per_unit=0.008, production_value_per_unit=34000, penalty_delay_per_unit=3500, priority=1, status="Scheduled"),
        WorkOrder(wo_number="WO-2026-102", bom_code="BOM-SOP-01", target_sku_code="SKU-FG-SOP", target_product_name="Paket Sayur Sop Fresh-Cut 1kg", work_center_code="LINE-FRESH-02", target_qty=600, min_material_grade="B", min_material_rsl=1, hours_per_unit=0.01, production_value_per_unit=26500, penalty_delay_per_unit=3000, priority=1, status="Scheduled"),
        WorkOrder(wo_number="WO-2026-103", bom_code="BOM-PASTA-01", target_sku_code="SKU-FG-PASTA", target_product_name="Pasta Tomat B2B", work_center_code="LINE-OLAH-01", target_qty=400, min_material_grade="C", min_material_rsl=1, hours_per_unit=0.005, production_value_per_unit=21000, penalty_delay_per_unit=1500, priority=2, status="Scheduled"),
    ]

    batches = [
        Batch(id="M01", commodity="Tomat Roma", sku_code="SKU-RM-TOM", lot_number="LOT-TOM-01", material_type="RAW", sector_mode="manufacturing_fnb", plant_code="PLANT-BDG-01", warehouse_zone="Zona-3 Sedang", stock=450, grade="A", rsl=6, unit_cost=9000, visual_condition="Fresh", qc_status="Passed"),
        Batch(id="M02", commodity="Tomat Roma", sku_code="SKU-RM-TOM", lot_number="LOT-TOM-02", material_type="RAW", sector_mode="manufacturing_fnb", plant_code="PLANT-BDG-01", warehouse_zone="Zona-3 Sedang", stock=380, grade="B", rsl=2, unit_cost=7500, visual_condition="Mature", qc_status="Passed"),
        Batch(id="M03", commodity="Cabai Merah", sku_code="SKU-RM-CAB", lot_number="LOT-CAB-01", material_type="RAW", sector_mode="manufacturing_fnb", plant_code="PLANT-BDG-01", warehouse_zone="Zona-2 Sejuk", stock=320, grade="A", rsl=5, unit_cost=26000, visual_condition="Fresh", qc_status="Passed"),
        Batch(id="M04", commodity="Cabai Merah", sku_code="SKU-RM-CAB", lot_number="LOT-CAB-02", material_type="RAW", sector_mode="manufacturing_fnb", plant_code="PLANT-BDG-01", warehouse_zone="Zona-2 Sejuk", stock=140, grade="B", rsl=2, unit_cost=23000, visual_condition="Mature", qc_status="Passed"),
        Batch(id="M05", commodity="Wortel Brastagi", sku_code="SKU-RM-WOR", lot_number="LOT-WOR-01", material_type="RAW", sector_mode="manufacturing_fnb", plant_code="PLANT-BDG-01", warehouse_zone="Zona-1 Dingin", stock=340, grade="A", rsl=6, unit_cost=8000, visual_condition="Fresh", qc_status="Passed"),
        Batch(id="M06", commodity="Kubis Hijau", sku_code="SKU-RM-KUB", lot_number="LOT-KUB-01", material_type="RAW", sector_mode="manufacturing_fnb", plant_code="PLANT-BDG-01", warehouse_zone="Zona-1 Dingin", stock=300, grade="B", rsl=2, unit_cost=4500, visual_condition="Mature", qc_status="Passed"),
        Batch(id="M07", commodity="Kentang Granola", sku_code="SKU-RM-KEN", lot_number="LOT-KEN-01", material_type="RAW", sector_mode="manufacturing_fnb", plant_code="PLANT-BDG-01", warehouse_zone="Zona-2 Sejuk", stock=320, grade="A", rsl=10, unit_cost=11000, visual_condition="Fresh", qc_status="Passed"),
        Batch(id="M08", commodity="Kubis Hijau", sku_code="SKU-RM-KUB", lot_number="LOT-KUB-02", material_type="RAW", sector_mode="manufacturing_fnb", plant_code="PLANT-BDG-01", warehouse_zone="Quarantine-Q1", stock=120, grade="C", rsl=1, unit_cost=4000, visual_condition="Mature", qc_status="Quarantine"),
        Batch(id="M09", commodity="Saus Sambal Tomat-Cabai 1kg", sku_code="SKU-FG-SAUS", lot_number="LOT-SAUS-01", material_type="FG", sector_mode="manufacturing_fnb", plant_code="PLANT-BDG-01", warehouse_zone="FG-Ambient", stock=600, grade="A", rsl=25, unit_cost=24000, visual_condition="Fresh", qc_status="Passed"),
        Batch(id="M10", commodity="Paket Sayur Sop Fresh-Cut 1kg", sku_code="SKU-FG-SOP", lot_number="LOT-SOP-01", material_type="FG", sector_mode="manufacturing_fnb", plant_code="PLANT-BDG-01", warehouse_zone="Zona-1 Dingin", stock=450, grade="A", rsl=6, unit_cost=16500, visual_condition="Fresh", qc_status="Passed"),
        Batch(id="M11", commodity="Paket Sayur Sop Fresh-Cut 1kg", sku_code="SKU-FG-SOP", lot_number="LOT-SOP-02", material_type="FG", sector_mode="manufacturing_fnb", plant_code="PLANT-BDG-01", warehouse_zone="Zona-1 Dingin", stock=220, grade="B", rsl=2, unit_cost=14500, visual_condition="Mature", qc_status="Passed"),
        Batch(id="M12", commodity="Pasta Tomat B2B", sku_code="SKU-FG-PASTA", lot_number="LOT-PAS-01", material_type="FG", sector_mode="manufacturing_fnb", plant_code="PLANT-BDG-01", warehouse_zone="FG-Ambient", stock=180, grade="B", rsl=15, unit_cost=15500, visual_condition="Medium", qc_status="Hold"),
    ]

    orders = [
        # Pesanan B2B & OEM khusus sayuran segar & produk kemasan/olahan sayuran
        CustomerOrder(id="MO03", name="Distributor Horeca Bandung", commodity="Paket Sayur Sop Fresh-Cut 1kg", sku_code="SKU-FG-SOP", channel="Distributor B2B", order_type="B2B_Sales", sector_mode="manufacturing_fnb", demand=320, min_grade="B", min_rsl=2, price_per_unit=22500, anti_rejection_threshold=0.5, penalty_unmet=2000),
        CustomerOrder(id="MO04", name="Pabrik Bumbu Sayur (Salvage)", commodity="Tomat Roma", sku_code="SKU-RM-TOM", channel="Food Processing", order_type="Salvage_Processing", sector_mode="manufacturing_fnb", demand=200, min_grade="C", min_rsl=1, price_per_unit=11500, anti_rejection_threshold=0.5, penalty_unmet=1000),
        CustomerOrder(id="MO05", name="Katering Dapur Sehat (Salvage)", commodity="Kubis Hijau", sku_code="SKU-RM-KUB", channel="Food Processing", order_type="Salvage_Processing", sector_mode="manufacturing_fnb", demand=90, min_grade="C", min_rsl=1, price_per_unit=6500, anti_rejection_threshold=0.5, penalty_unmet=1200),
        CustomerOrder(id="MO01", name="PT Kuliner Nusantara (OEM)", commodity="Saus Sambal Tomat-Cabai 1kg", sku_code="SKU-FG-SAUS", channel="OEM Manufacturing", order_type="OEM_Contract", sector_mode="manufacturing_fnb", demand=500, min_grade="A", min_rsl=14, price_per_unit=34000, anti_rejection_threshold=0.7, penalty_unmet=4500),
        CustomerOrder(id="MO02", name="Jaringan Minimarket Nasional", commodity="Paket Sayur Sop Fresh-Cut 1kg", sku_code="SKU-FG-SOP", channel="Modern Retail", order_type="B2B_Sales", sector_mode="manufacturing_fnb", demand=500, min_grade="A", min_rsl=5, price_per_unit=27500, anti_rejection_threshold=0.8, penalty_unmet=4000),
    ]

    fleet = FleetConstraint(max_weight_kg=6000.0, max_volume_m3=18.0)

    return {
        "sector_mode": "manufacturing_fnb",
        "skus": skus,
        "boms": boms,
        "work_centers": work_centers,
        "work_orders": work_orders,
        "batches": batches,
        "orders": orders,
        "fleet": fleet,
    }


def _compute_comparison_metrics(panetra_res: OptimizationResult, fefo_res: Dict) -> Dict:
    """Hitung metrik perbandingan operasional antara Panetra MILP dan baseline FEFO."""
    loss_saved = fefo_res["total_food_loss_cost"] - panetra_res.total_food_loss_cost
    rev_gain = (panetra_res.total_revenue + panetra_res.total_production_value) - (
        fefo_res["total_revenue"] + fefo_res.get("total_production_value", 0.0)
    )
    value_protected = loss_saved + rev_gain

    fefo_loss = fefo_res["total_food_loss_cost"]
    panetra_loss = panetra_res.total_food_loss_cost
    eff_gain_pct = ((fefo_loss - panetra_loss) / fefo_loss * 100.0) if fefo_loss > 0 else 0.0

    panetra_res.fefo_revenue = fefo_res["total_revenue"]
    panetra_res.fefo_production_value = fefo_res.get("total_production_value", 0.0)
    panetra_res.fefo_loss_cost = fefo_loss
    panetra_res.fefo_loss_units = fefo_res["total_food_loss_units"]
    panetra_res.value_protected = round(value_protected, 2)
    panetra_res.efficiency_gain_pct = round(eff_gain_pct, 1)

    return {
        "value_protected_rp": value_protected,
        "loss_reduction_rp": loss_saved,
        "revenue_gain_rp": rev_gain,
        "food_loss_diverted_units": fefo_res["total_food_loss_units"] - panetra_res.total_food_loss_units,
        "food_loss_reduction_pct": eff_gain_pct,
        "solve_time_ms": panetra_res.solve_time_ms,
    }


def run_benchmark(mode: SectorMode = "agro_dc") -> Dict:
    """
    Menjalankan simulasi head-to-head antara Panetra MILP dan FEFO Baseline
    untuk mode Distribution Center (`agro_dc`) atau Manufaktur ERP (`manufacturing_fnb`).
    """
    solver = PanetraSolver(weight_revenue=1.0, weight_food_loss=2.5, weight_unmet_demand=1.0)
    fefo = FEFOBaseline()

    if mode == "manufacturing_fnb":
        ds = get_manufacturing_erp_dataset()
        batches = ds["batches"]
        orders = ds["orders"]
        fleet = ds["fleet"]
        boms = ds["boms"]
        work_orders = ds["work_orders"]
        work_centers = ds["work_centers"]

        panetra_res = solver.solve(
            batches,
            orders,
            fleet,
            boms=boms,
            work_orders=work_orders,
            work_centers=work_centers,
            sector_mode="manufacturing_fnb",
        )
        fefo_orders = sorted(orders, key=lambda c: c.price_per_unit)
        fefo_res = fefo.allocate(batches, fefo_orders, boms=boms, work_orders=work_orders)
    else:
        batches, orders, fleet = get_realistic_dc_dataset()
        panetra_res = solver.solve(batches, orders, fleet, sector_mode="agro_dc")
        schedule = ["C10", "C11", "C05", "C06", "C07", "C01", "C02", "C03", "C04", "C08", "C09", "C12"]
        fefo_orders = sorted(orders, key=lambda c: schedule.index(c.id) if c.id in schedule else 99)
        fefo_res = fefo.allocate(batches, fefo_orders)

    comparison = _compute_comparison_metrics(panetra_res, fefo_res)
    return {
        "mode": mode,
        "panetra": panetra_res,
        "fefo": fefo_res,
        "comparison": comparison,
    }


if __name__ == "__main__":
    for run_mode in ("agro_dc", "manufacturing_fnb"):
        res = run_benchmark(run_mode)
        p = res["panetra"]
        f = res["fefo"]
        c = res["comparison"]
        print("=" * 74)
        print(f"PANETRA HYBRID DECISION INTELLIGENCE - MODE: {run_mode.upper()}")
        print("=" * 74)
        print(f"Status: {p.solver_status} in {p.solve_time_ms:.1f} ms | Value Protected: Rp {c['value_protected_rp']:,.0f}")
        print(f"Food Loss FEFO: {f['total_food_loss_units']} kg (Rp {f['total_food_loss_cost']:,.0f}) -> Panetra: {p.total_food_loss_units} kg (Rp {p.total_food_loss_cost:,.0f})")
        print(f"Production Output Value (Work Orders): Rp {p.total_production_value:,.0f} ({p.work_orders_fulfilled_units} unit) | QC Blocked: {p.qc_blocked_units} kg")
