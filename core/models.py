from typing import List, Dict, Optional, Literal
from pydantic import BaseModel, Field

GradeType = Literal["A", "B", "C"]
RiskLevel = Literal["Safe", "Warning", "Critical"]
ConditionType = Literal["Fresh", "Medium", "Mature"]
MaterialType = Literal["RAW", "WIP", "FG"]
QCStatus = Literal["Passed", "Hold", "Quarantine"]
SectorMode = Literal["agro_dc", "manufacturing_fnb", "hybrid"]
OrderType = Literal["B2B_Sales", "OEM_Contract", "Salvage_Processing", "Internal_Transfer"]
WorkOrderStatus = Literal["Draft", "Scheduled", "InProgress", "Completed", "Cancelled"]

GRADE_RANK: Dict[str, int] = {
    "A": 3,
    "B": 2,
    "C": 1,
}


class ProductSKU(BaseModel):
    """Master SKU/Material ERP yang kompatibel dengan Odoo product.product & SAP MARA."""

    sku_code: str = Field(..., min_length=1, description="Kode unik SKU, misal SKU-RM-TOM")
    name: str = Field(..., min_length=1, description="Nama material atau produk jadi")
    material_type: MaterialType = Field(default="RAW", description="Tipe material: RAW, WIP, atau FG")
    sector: Literal["manufacturing_fnb", "agro_dc"] = Field(default="manufacturing_fnb")
    uom: str = Field(default="kg", description="Unit of Measure (kg, liter, unit)")
    standard_cost: float = Field(default=0.0, ge=0, description="Biaya standar per unit (Rp)")
    shelf_life_days: int = Field(default=7, ge=0, description="Umur simpan standar (hari)")
    erp_external_id: Optional[str] = Field(default=None, description="Referensi eksternal Odoo/SAP MATNR")
    ideal_zone: Optional[str] = Field(default=None, description="Zona penyimpanan ideal, misal Cool Room (7–10°C)")
    min_temp_c: Optional[float] = Field(default=None, description="Suhu penyimpanan minimum (°C)")
    max_temp_c: Optional[float] = Field(default=None, description="Suhu penyimpanan maksimum (°C)")
    humidity_rh: Optional[str] = Field(default=None, description="Kelembapan relatif ideal, misal 90–95%")
    ethylene_role: Optional[Literal["Producer", "Sensitive", "Neutral"]] = Field(
        default=None, description="Peran gas etilen: Producer, Sensitive, atau Neutral"
    )
    storage_tip: Optional[str] = Field(default=None, description="Tips operasional penyimpanan untuk admin gudang")
    shelf_life_note: Optional[str] = Field(default=None, description="Catatan manfaat perpanjangan umur simpan")


class BOMLine(BaseModel):
    """Satu baris komponen bahan baku pada Bill of Materials (BOM)."""

    component_sku_code: str = Field(..., min_length=1)
    component_name: str = Field(..., min_length=1)
    qty_per_unit: float = Field(..., gt=0, description="Kuantitas bahan per 1 unit output BOM")
    scrap_factor: float = Field(default=0.0, ge=0.0, lt=1.0, description="Faktor susut proses (0.0 - <1.0)")

    def effective_qty_per_output(self, batch_yield_pct: float = 100.0, output_qty: float = 1.0) -> float:
        """Hitung kebutuhan bahan efektif per 1 unit produk jadi dengan memperhitungkan scrap & yield."""
        yield_ratio = max(0.01, batch_yield_pct / 100.0)
        return (self.qty_per_unit / (1.0 - self.scrap_factor)) / yield_ratio / max(0.0001, output_qty)


class BillOfMaterial(BaseModel):
    """Struktur Bill of Materials (BOM) untuk mengonversi bahan baku menjadi produk jadi."""

    bom_code: str = Field(..., min_length=1, description="Kode unik BOM, misal BOM-SAUS-01")
    name: str = Field(..., min_length=1, description="Nama resep produksi")
    finished_sku_code: str = Field(..., min_length=1, description="Kode SKU produk jadi hasil BOM")
    output_qty: float = Field(default=1.0, gt=0)
    batch_yield_pct: float = Field(default=100.0, gt=0, le=100.0)
    is_active: bool = Field(default=True)
    lines: List[BOMLine] = Field(default_factory=list)


class WorkCenterConstraint(BaseModel):
    """Batasan kapasitas lini produksi / mesin pabrik per shift (Odoo mrp.workcenter / SAP CRHD)."""

    code: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    plant_code: str = Field(default="PLANT-BDG-01")
    max_hours_per_shift: float = Field(default=8.0, gt=0)
    max_capacity_kg_per_shift: float = Field(default=5000.0, gt=0)
    hourly_operating_cost: float = Field(default=0.0, ge=0)
    is_active: bool = Field(default=True)


class WorkOrder(BaseModel):
    """Perintah Kerja Produksi (MRP Work Order) yang mengonsumsi lot bahan baku perishable."""

    wo_number: str = Field(..., min_length=1, description="Nomor unik Work Order, misal WO-2026-101")
    bom_code: str = Field(..., min_length=1)
    target_sku_code: str = Field(..., min_length=1)
    target_product_name: str = Field(..., min_length=1)
    work_center_code: str = Field(..., min_length=1)
    target_qty: int = Field(..., gt=0)
    min_material_grade: GradeType = Field(default="B")
    min_material_rsl: int = Field(default=1, ge=0)
    hours_per_unit: float = Field(default=0.01, gt=0)
    production_value_per_unit: float = Field(default=0.0, ge=0)
    penalty_delay_per_unit: float = Field(default=1500.0, ge=0)
    priority: int = Field(default=1, ge=1)
    scheduled_date: Optional[str] = Field(default=None)
    status: WorkOrderStatus = Field(default="Scheduled")


class Batch(BaseModel):
    """Lot/Batch inventori produk segar maupun bahan baku/jadi manufaktur."""

    id: str = Field(..., description="Unique batch identifier, e.g. B01 atau LOT-01")
    commodity: str = Field(..., description="Nama komoditas/material, e.g. Tomat Roma atau Konsentrat Tomat")
    stock: int = Field(..., ge=0, description="Jumlah stok fisik tersedia (kg/unit)")
    grade: GradeType = Field(..., description="Kualitas mutu produk (A/B/C)")
    rsl: int = Field(..., ge=0, description="Remaining Shelf Life / Sisa Umur Simpan (hari)")
    unit_cost: float = Field(..., ge=0, description="HPP / Harga Pokok Pengadaan per unit (Rp)")
    unit_weight_kg: float = Field(default=1.0, gt=0, description="Berat fisik per unit (kg)")
    unit_volume_m3: float = Field(default=0.002, gt=0, description="Kubikasi per unit (m³)")
    visual_condition: ConditionType = Field(default="Fresh", description="Kondisi visual penerimaan")
    inbound_date: Optional[str] = Field(default=None, description="Tanggal penerimaan batch")
    sector_mode: Literal["agro_dc", "manufacturing_fnb"] = Field(default="agro_dc")
    sku_code: Optional[str] = Field(default=None, description="Kode SKU ERP (Odoo/SAP)")
    lot_number: Optional[str] = Field(default=None, description="Nomor lot traceability pabrik")
    material_type: MaterialType = Field(default="FG", description="RAW, WIP, atau FG")
    qc_status: QCStatus = Field(default="Passed", description="Status Quality Control: Passed, Hold, atau Quarantine")
    plant_code: str = Field(default="DC-01", description="Kode plant atau gudang")
    warehouse_zone: str = Field(default="Cold-A", description="Zona penyimpanan cold/ambient")

    @property
    def effective_sku(self) -> str:
        """Identifier material untuk pencocokan BOM & pesanan (SKU jika tersedia, selain itu commodity)."""
        return self.sku_code or self.commodity

    @property
    def is_allocatable(self) -> bool:
        """Hanya batch berstatus QC Passed dengan stok > 0 yang boleh dialokasikan."""
        return self.qc_status == "Passed" and self.stock > 0

    @property
    def risk_level(self) -> RiskLevel:
        if self.rsl <= 2:
            return "Critical"
        elif self.rsl <= 4:
            return "Warning"
        return "Safe"

    @property
    def value_at_risk(self) -> float:
        """Total rupiah yang terancam jika batch ini tidak terselamatkan."""
        if self.risk_level in ("Critical", "Warning"):
            return float(self.stock * self.unit_cost)
        return 0.0


class CustomerOrder(BaseModel):
    """Pesanan pelanggan B2B / OEM Manufacturing / Kanal Salvage."""

    id: str = Field(..., description="Unique customer/order identifier, e.g. C01")
    name: str = Field(..., description="Nama pelanggan, e.g. Supermarket Segar Grand")
    commodity: str = Field(..., description="Komoditas/produk yang dipesan")
    channel: str = Field(..., description="Channel pelanggan (Modern Retail, Horeca, OEM Manufacturing, Food Processing, dll)")
    demand: int = Field(..., ge=0, description="Jumlah pesanan yang diminta (kg/unit)")
    min_grade: GradeType = Field(..., description="Syarat minimum mutu produk yang dapat diterima")
    min_rsl: int = Field(..., ge=0, description="Syarat minimum sisa umur simpan saat tiba di dermaga (hari)")
    price_per_unit: float = Field(..., ge=0, description="Harga jual yang disepakati per unit (Rp)")
    anti_rejection_threshold: float = Field(default=0.5, ge=0.0, le=1.0, description="Rasio minimal pemenuhan agar tidak ditolak di dermaga (theta_j)")
    penalty_unmet: float = Field(default=2000.0, ge=0, description="Penalti reputasi/kontrak per unit yang gagal dipenuhi (Rp)")
    sector_mode: Literal["agro_dc", "manufacturing_fnb"] = Field(default="agro_dc")
    sku_code: Optional[str] = Field(default=None)
    order_type: OrderType = Field(default="B2B_Sales")

    @property
    def effective_sku(self) -> str:
        """Identifier produk untuk pencocokan stok/lot (SKU jika tersedia, selain itu commodity)."""
        return self.sku_code or self.commodity


class FleetConstraint(BaseModel):
    max_weight_kg: float = Field(default=10000.0, gt=0, description="Kapasitas tonase total armada pengiriman hari ini (kg)")
    max_volume_m3: float = Field(default=25.0, gt=0, description="Kapasitas kubikasi total armada pengiriman hari ini (m³)")


class AllocationItem(BaseModel):
    batch_id: str
    commodity: str
    customer_id: str
    customer_name: str
    channel: str
    quantity: int
    unit_price: float
    total_price: float
    batch_grade: str
    batch_rsl: int
    customer_min_grade: str
    customer_min_rsl: int
    sku_code: Optional[str] = None
    lot_number: Optional[str] = None
    status: Literal["Recommended", "Approved", "Modified", "Rejected"] = "Recommended"


class WorkOrderAllocationItem(BaseModel):
    """Alokasi lot bahan baku dari gudang ke Work Order lini produksi pabrik."""

    wo_number: str
    target_sku_code: str
    target_product_name: str
    work_center_code: str
    batch_id: str
    lot_number: Optional[str] = None
    sku_code: Optional[str] = None
    commodity: str
    allocated_qty: int
    planned_output_qty: int
    production_value: float
    batch_grade: str
    batch_rsl: int
    status: Literal["Recommended", "Approved", "Modified", "Rejected"] = "Recommended"


class UnfulfilledWorkOrder(BaseModel):
    """Work Order produksi yang tidak terpenuhi penuh akibat kurangnya bahan baku atau kapasitas mesin."""

    wo_number: str
    target_product_name: str
    target_qty: int
    planned_qty: int
    shortfall_qty: int
    delay_penalty_cost: float


class UnallocatedBatch(BaseModel):
    batch_id: str
    commodity: str
    remaining_stock: int
    rsl: int
    grade: str
    loss_cost: float
    status: str
    qc_status: QCStatus = "Passed"


class UnmetDemand(BaseModel):
    customer_id: str
    customer_name: str
    ordered: int
    fulfilled: int
    unmet: int
    penalty_cost: float


class RiskRadarSummary(BaseModel):
    safe_batches: int = 0
    warning_batches: int = 0
    critical_batches: int = 0
    qc_blocked_batches: int = 0
    total_stock: int = 0
    total_value_at_risk: float = 0.0


class OptimizationResult(BaseModel):
    solver_status: str
    solve_time_ms: float
    total_revenue: float
    total_food_loss_cost: float
    total_food_loss_units: int
    total_unmet_demand_cost: float
    total_unmet_demand_units: int
    objective_value: float
    allocations: List[AllocationItem]
    unallocated_batches: List[UnallocatedBatch]
    unmet_demands: List[UnmetDemand]
    risk_radar: RiskRadarSummary
    fefo_revenue: float = 0.0
    fefo_production_value: float = 0.0
    fefo_loss_cost: float = 0.0
    fefo_loss_units: int = 0
    value_protected: float = 0.0
    efficiency_gain_pct: float = 0.0
    sector_mode: SectorMode = "agro_dc"
    work_order_allocations: List[WorkOrderAllocationItem] = Field(default_factory=list)
    unfulfilled_work_orders: List[UnfulfilledWorkOrder] = Field(default_factory=list)
    total_production_value: float = 0.0
    work_orders_fulfilled_units: int = 0
    qc_blocked_units: int = 0
    session_id: Optional[str] = None
