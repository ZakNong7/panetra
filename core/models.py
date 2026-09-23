from typing import List, Dict, Optional, Literal
from pydantic import BaseModel, Field

GradeType = Literal["A", "B", "C"]
RiskLevel = Literal["Safe", "Warning", "Critical"]
ConditionType = Literal["Fresh", "Medium", "Mature"]

GRADE_RANK: Dict[str, int] = {
    "A": 3,
    "B": 2,
    "C": 1
}

class Batch(BaseModel):
    id: str = Field(..., description="Unique batch identifier, e.g. B01")
    commodity: str = Field(..., description="Nama komoditas, e.g. Tomat Roma")
    stock: int = Field(..., ge=0, description="Jumlah stok fisik tersedia (kg/box)")
    grade: GradeType = Field(..., description="Kualitas mutu produk (A/B/C)")
    rsl: int = Field(..., ge=0, description="Remaining Shelf Life / Sisa Umur Simpan (hari)")
    unit_cost: float = Field(..., ge=0, description="HPP / Harga Pokok Pengadaan per unit (Rp)")
    unit_weight_kg: float = Field(default=1.0, gt=0, description="Berat fisik per unit (kg)")
    unit_volume_m3: float = Field(default=0.002, gt=0, description="Kubikasi per unit (m³)")
    visual_condition: ConditionType = Field(default="Fresh", description="Kondisi visual penerimaan")
    inbound_date: Optional[str] = Field(default=None, description="Tanggal penerimaan batch")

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
    id: str = Field(..., description="Unique customer/order identifier, e.g. C01")
    name: str = Field(..., description="Nama pelanggan, e.g. Supermarket Hero")
    commodity: str = Field(..., description="Komoditas yang dipesan, e.g. Tomat Roma")
    channel: str = Field(..., description="Channel pelanggan, e.g. Modern Retail, Horeca, Food Processing")
    demand: int = Field(..., ge=0, description="Jumlah pesanan yang diminta (kg/box)")
    min_grade: GradeType = Field(..., description="Syarat minimum mutu produk yang dapat diterima")
    min_rsl: int = Field(..., ge=0, description="Syarat minimum sisa umur simpan saat tiba di dermaga (hari)")
    price_per_unit: float = Field(..., ge=0, description="Harga jual yang disepakati per unit (Rp)")
    anti_rejection_threshold: float = Field(default=0.5, ge=0.0, le=1.0, description="Rasio minimal pemenuhan agar tidak ditolak di dermaga (theta_j)")
    penalty_unmet: float = Field(default=2000.0, ge=0, description="Penalti reputasi/kontrak per unit yang gagal dipenuhi (Rp)")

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
    status: Literal["Recommended", "Approved", "Modified", "Rejected"] = "Recommended"

class UnallocatedBatch(BaseModel):
    batch_id: str
    commodity: str
    remaining_stock: int
    rsl: int
    grade: str
    loss_cost: float
    status: str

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
    # Comparison metrics vs baseline FEFO
    fefo_revenue: float = 0.0
    fefo_loss_cost: float = 0.0
    fefo_loss_units: int = 0
    value_protected: float = 0.0
    efficiency_gain_pct: float = 0.0
