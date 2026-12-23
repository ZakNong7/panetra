from typing import List, Dict, Optional
import copy
from .models import (
    Batch,
    CustomerOrder,
    BillOfMaterial,
    WorkOrder,
    AllocationItem,
    GRADE_RANK,
)


class FEFOBaseline:
    """
    Standard FEFO (First-Expired, First-Out) heuristic allocator.
    Mewakili perilaku ERP/WMS konvensional di Distribution Center & lini bahan baku pabrik
    yang mengutamakan stok umur terpendek secara berurutan tanpa Anti-Rejection Shield maupun optimasi BOM.
    """

    def allocate(
        self,
        batches: List[Batch],
        orders: List[CustomerOrder],
        boms: Optional[List[BillOfMaterial]] = None,
        work_orders: Optional[List[WorkOrder]] = None,
    ) -> Dict:
        rem_batches = [copy.deepcopy(b) for b in batches]
        rem_batches.sort(key=lambda b: (b.rsl, -GRADE_RANK[b.grade]))

        allocations: List[AllocationItem] = []

        for c in orders:
            needed = c.demand
            for b in rem_batches:
                if needed <= 0:
                    break
                if not b.is_allocatable:
                    continue

                sku_match = (
                    (b.sku_code is not None and c.sku_code is not None and b.sku_code == c.sku_code)
                    or (b.commodity == c.commodity)
                )
                grade_ok = GRADE_RANK[b.grade] >= GRADE_RANK[c.min_grade]
                rsl_ok = b.rsl >= c.min_rsl

                if sku_match and grade_ok and rsl_ok:
                    take = min(b.stock, needed)
                    b.stock -= take
                    needed -= take
                    allocations.append(
                        AllocationItem(
                            batch_id=b.id,
                            commodity=b.commodity,
                            customer_id=c.id,
                            customer_name=c.name,
                            channel=c.channel,
                            quantity=take,
                            unit_price=c.price_per_unit,
                            total_price=take * c.price_per_unit,
                            batch_grade=b.grade,
                            batch_rsl=b.rsl,
                            customer_min_grade=c.min_grade,
                            customer_min_rsl=c.min_rsl,
                            sku_code=b.sku_code,
                            lot_number=b.lot_number,
                        )
                    )

        production_value = 0.0
        bom_map = {bom.bom_code: bom for bom in (boms or []) if bom.is_active}
        for wo in (work_orders or []):
            if wo.status not in ("Scheduled", "InProgress"):
                continue
            bom = bom_map.get(wo.bom_code)
            if not bom or not bom.lines:
                continue
            possible_outputs = []
            for line in bom.lines:
                eff_qty = line.effective_qty_per_output(bom.batch_yield_pct, bom.output_qty)
                avail = sum(
                    b.stock
                    for b in rem_batches
                    if b.is_allocatable
                    and (b.effective_sku == line.component_sku_code or b.commodity == line.component_sku_code)
                    and GRADE_RANK[b.grade] >= GRADE_RANK[wo.min_material_grade]
                    and b.rsl >= wo.min_material_rsl
                )
                possible_outputs.append(int(avail // eff_qty))
            planned = min(wo.target_qty, min(possible_outputs) if possible_outputs else 0)
            if planned > 0:
                for line in bom.lines:
                    eff_qty = line.effective_qty_per_output(bom.batch_yield_pct, bom.output_qty)
                    req = int(round(planned * eff_qty))
                    for b in rem_batches:
                        if req <= 0:
                            break
                        if not b.is_allocatable:
                            continue
                        if (
                            (b.effective_sku == line.component_sku_code or b.commodity == line.component_sku_code)
                            and GRADE_RANK[b.grade] >= GRADE_RANK[wo.min_material_grade]
                            and b.rsl >= wo.min_material_rsl
                        ):
                            take = min(b.stock, req)
                            b.stock -= take
                            req -= take
                production_value += planned * wo.production_value_per_unit

        total_delivered_per_customer: Dict[str, int] = {}
        for alloc in allocations:
            total_delivered_per_customer[alloc.customer_id] = (
                total_delivered_per_customer.get(alloc.customer_id, 0) + alloc.quantity
            )

        valid_allocations: List[AllocationItem] = []
        total_revenue = 0.0
        rejection_food_loss_cost = 0.0
        rejection_food_loss_units = 0

        for c in orders:
            delivered = total_delivered_per_customer.get(c.id, 0)
            min_thresh = int(c.anti_rejection_threshold * c.demand)
            if 0 < delivered < min_thresh:
                rejection_food_loss_units += delivered
                rejection_food_loss_cost += delivered * (c.price_per_unit * 0.7)
            else:
                for alloc in allocations:
                    if alloc.customer_id == c.id:
                        valid_allocations.append(alloc)
                        total_revenue += alloc.total_price

        warehouse_food_loss_cost = 0.0
        warehouse_food_loss_units = 0
        for b in rem_batches:
            if b.qc_status == "Passed" and b.stock > 0 and b.rsl <= 2:
                warehouse_food_loss_units += b.stock
                warehouse_food_loss_cost += b.stock * b.unit_cost

        total_loss_cost = warehouse_food_loss_cost + rejection_food_loss_cost
        total_loss_units = warehouse_food_loss_units + rejection_food_loss_units

        return {
            "total_revenue": total_revenue,
            "total_production_value": production_value,
            "total_food_loss_cost": total_loss_cost,
            "total_food_loss_units": total_loss_units,
            "warehouse_loss_units": warehouse_food_loss_units,
            "rejection_dock_units": rejection_food_loss_units,
            "allocations": valid_allocations,
            "remaining_inventory": rem_batches,
        }
