import time
from typing import List, Dict, Tuple, Optional
import pulp

from .models import (
    Batch,
    CustomerOrder,
    FleetConstraint,
    BillOfMaterial,
    WorkOrder,
    WorkCenterConstraint,
    AllocationItem,
    WorkOrderAllocationItem,
    UnfulfilledWorkOrder,
    UnallocatedBatch,
    UnmetDemand,
    RiskRadarSummary,
    OptimizationResult,
    SectorMode,
    GRADE_RANK,
)


def _match_batch_to_order(b: Batch, c: CustomerOrder) -> bool:
    """Periksa apakah batch lolos QC dan memenuhi syarat SKU/komoditas, grade, serta RSL pelanggan."""
    if not b.is_allocatable:
        return False
    sku_match = (
        (b.sku_code is not None and c.sku_code is not None and b.sku_code == c.sku_code)
        or (b.commodity == c.commodity)
    )
    grade_ok = GRADE_RANK[b.grade] >= GRADE_RANK[c.min_grade]
    rsl_ok = b.rsl >= c.min_rsl
    return sku_match and grade_ok and rsl_ok


def _match_batch_to_bom_component(b: Batch, component_sku: str, min_grade: str, min_rsl: int) -> bool:
    """Periksa apakah batch bahan baku lolos QC dan memenuhi syarat mutu komponen BOM pada Work Order."""
    if not b.is_allocatable:
        return False
    sku_match = b.effective_sku == component_sku or b.commodity == component_sku
    grade_ok = GRADE_RANK[b.grade] >= GRADE_RANK[min_grade]
    rsl_ok = b.rsl >= min_rsl
    return sku_match and grade_ok and rsl_ok


class PanetraSolver:
    """
    Core Decision Intelligence Engine (Hybrid MILP Solver) untuk Distribution Center & Manufaktur ERP.
    Menformulasi Mixed Integer Linear Program multi-objektif untuk memaksimalkan pendapatan penjualan
    serta nilai output Work Order produksi, meminimalkan penalti food-loss/material expiry,
    dan menekan kekurangan demand/produksi dengan mematuhi QC hold, BOM, Work Center, dan kapasitas armada.
    """

    def __init__(
        self,
        weight_revenue: float = 1.0,
        weight_food_loss: float = 1.5,
        weight_unmet_demand: float = 0.8,
    ):
        self.w1 = weight_revenue
        self.w2 = weight_food_loss
        self.w3 = weight_unmet_demand

    def solve(
        self,
        batches: List[Batch],
        orders: List[CustomerOrder],
        fleet: Optional[FleetConstraint] = None,
        locked_allocations: Optional[Dict[Tuple[str, str], int]] = None,
        boms: Optional[List[BillOfMaterial]] = None,
        work_orders: Optional[List[WorkOrder]] = None,
        work_centers: Optional[List[WorkCenterConstraint]] = None,
        sector_mode: SectorMode = "agro_dc",
    ) -> OptimizationResult:
        start_time = time.time()

        if fleet is None:
            fleet = FleetConstraint()

        locked = locked_allocations or {}
        bom_map: Dict[str, BillOfMaterial] = {
            bom.bom_code: bom for bom in (boms or []) if bom.is_active
        }
        active_wos: List[WorkOrder] = [
            wo for wo in (work_orders or []) if wo.status in ("Scheduled", "InProgress")
        ]
        wc_map: Dict[str, WorkCenterConstraint] = {
            wc.code: wc for wc in (work_centers or []) if wc.is_active
        }

        # 1. Hitung ringkasan Risk Radar & stok terblokir QC
        radar = RiskRadarSummary()
        qc_blocked_units = 0
        for b in batches:
            radar.total_stock += b.stock
            if b.qc_status != "Passed":
                radar.qc_blocked_batches += 1
                qc_blocked_units += b.stock
            if b.risk_level == "Safe":
                radar.safe_batches += 1
            elif b.risk_level == "Warning":
                radar.warning_batches += 1
                radar.total_value_at_risk += b.value_at_risk
            elif b.risk_level == "Critical":
                radar.critical_batches += 1
                radar.total_value_at_risk += b.value_at_risk

        # 2. Bangun Model PuLP
        model = pulp.LpProblem("Panetra_Hybrid_ERP_Allocation", pulp.LpMaximize)

        x: Dict[Tuple[str, str], pulp.LpVariable] = {}
        m_wo: Dict[Tuple[str, str], pulp.LpVariable] = {}
        p_wo: Dict[str, pulp.LpVariable] = {}
        d_short: Dict[str, pulp.LpVariable] = {}
        u_loss: Dict[str, pulp.LpVariable] = {}
        v_unmet: Dict[str, pulp.LpVariable] = {}
        y: Dict[str, pulp.LpVariable] = {}

        batch_dict = {b.id: b for b in batches}
        order_dict = {c.id: c for c in orders}
        wo_dict = {wo.wo_number: wo for wo in active_wos}

        for b in batches:
            u_loss[b.id] = model.add_variable(f"u_loss_{b.id}", lowBound=0, upBound=b.stock, cat=pulp.LpInteger)
            for c in orders:
                if _match_batch_to_order(b, c):
                    var_name = f"x_{b.id}_{c.id}"
                    if (b.id, c.id) in locked:
                        fixed_val = locked[(b.id, c.id)]
                        x[b.id, c.id] = model.add_variable(
                            var_name, lowBound=fixed_val, upBound=fixed_val, cat=pulp.LpInteger
                        )
                    else:
                        x[b.id, c.id] = model.add_variable(
                            var_name, lowBound=0, upBound=min(b.stock, c.demand), cat=pulp.LpInteger
                        )

        for c in orders:
            v_unmet[c.id] = model.add_variable(f"v_unmet_{c.id}", lowBound=0, upBound=c.demand, cat=pulp.LpInteger)
            y[c.id] = model.add_variable(f"y_deliver_{c.id}", cat=pulp.LpBinary)

        for wo in active_wos:
            p_wo[wo.wo_number] = model.add_variable(
                f"p_wo_{wo.wo_number}", lowBound=0, upBound=wo.target_qty, cat=pulp.LpInteger
            )
            d_short[wo.wo_number] = model.add_variable(
                f"d_short_{wo.wo_number}", lowBound=0, upBound=wo.target_qty, cat=pulp.LpInteger
            )
            bom = bom_map.get(wo.bom_code)
            if not bom or not bom.lines:
                continue
            for b in batches:
                if any(
                    _match_batch_to_bom_component(b, line.component_sku_code, wo.min_material_grade, wo.min_material_rsl)
                    for line in bom.lines
                ):
                    m_wo[b.id, wo.wo_number] = model.add_variable(
                        f"m_{b.id}_{wo.wo_number}", lowBound=0, upBound=b.stock, cat=pulp.LpInteger
                    )

        # 3. Fungsi Objektif Multi-Objektif
        revenue_terms = [order_dict[c_id].price_per_unit * var for (_, c_id), var in x.items()]
        production_terms = [wo_dict[wo_no].production_value_per_unit * var for wo_no, var in p_wo.items()]

        loss_terms = []
        for b in batches:
            if b.qc_status != "Passed":
                continue
            if b.rsl <= 2:
                loss_terms.append((b.unit_cost * 2.5) * u_loss[b.id])
            elif b.rsl <= 3:
                loss_terms.append((b.unit_cost * 1.0) * u_loss[b.id])

        unmet_terms = [c.penalty_unmet * v_unmet[c.id] for c in orders]
        delay_terms = [wo.penalty_delay_per_unit * d_short[wo.wo_number] for wo in active_wos]

        model += (
            self.w1 * (pulp.lpSum(revenue_terms) + pulp.lpSum(production_terms))
            - self.w2 * pulp.lpSum(loss_terms)
            - self.w3 * (pulp.lpSum(unmet_terms) + pulp.lpSum(delay_terms))
        ), "Total_Multi_Objective_Value"

        # 4. Kendala Matematis
        for b in batches:
            alloc_cust = [x[b.id, c.id] for c in orders if (b.id, c.id) in x]
            alloc_wo = [m_wo[b.id, wo.wo_number] for wo in active_wos if (b.id, wo.wo_number) in m_wo]
            model += (
                pulp.lpSum(alloc_cust) + pulp.lpSum(alloc_wo) + u_loss[b.id] == b.stock,
                f"Stock_Conservation_{b.id}",
            )

        for c in orders:
            received_by_c = [x[b.id, c.id] for b in batches if (b.id, c.id) in x]
            model += (
                pulp.lpSum(received_by_c) + v_unmet[c.id] == c.demand,
                f"Demand_Satisfaction_{c.id}",
            )
            min_accept = int(c.anti_rejection_threshold * c.demand)
            model += (pulp.lpSum(received_by_c) >= min_accept * y[c.id], f"Anti_Rejection_Min_{c.id}")
            model += (pulp.lpSum(received_by_c) <= c.demand * y[c.id], f"Anti_Rejection_Max_{c.id}")

        weight_terms = [batch_dict[b_id].unit_weight_kg * var for (b_id, _), var in x.items()]
        volume_terms = [batch_dict[b_id].unit_volume_m3 * var for (b_id, _), var in x.items()]
        if weight_terms:
            model += (pulp.lpSum(weight_terms) <= fleet.max_weight_kg, "Fleet_Max_Weight")
            model += (pulp.lpSum(volume_terms) <= fleet.max_volume_m3, "Fleet_Max_Volume")

        for wo in active_wos:
            model += (
                p_wo[wo.wo_number] + d_short[wo.wo_number] == wo.target_qty,
                f"WO_Target_{wo.wo_number}",
            )
            bom = bom_map.get(wo.bom_code)
            if not bom or not bom.lines:
                model += (p_wo[wo.wo_number] == 0, f"WO_No_BOM_{wo.wo_number}")
                continue
            for idx, line in enumerate(bom.lines):
                eff_qty = line.effective_qty_per_output(bom.batch_yield_pct, bom.output_qty)
                matching_m = [
                    m_wo[b.id, wo.wo_number]
                    for b in batches
                    if (b.id, wo.wo_number) in m_wo
                    and (b.effective_sku == line.component_sku_code or b.commodity == line.component_sku_code)
                ]
                if not matching_m:
                    model += (p_wo[wo.wo_number] == 0, f"WO_Missing_Comp_{wo.wo_number}_{idx}")
                else:
                    model += (
                        pulp.lpSum(matching_m) >= eff_qty * p_wo[wo.wo_number],
                        f"WO_BOM_Min_{wo.wo_number}_{idx}",
                    )
                    model += (
                        pulp.lpSum(matching_m) <= eff_qty * p_wo[wo.wo_number] + 0.999,
                        f"WO_BOM_ExactCap_{wo.wo_number}_{idx}",
                    )

        for wc_code, wc in wc_map.items():
            wc_wos = [wo for wo in active_wos if wo.work_center_code == wc_code]
            if not wc_wos:
                continue
            model += (
                pulp.lpSum(wo.hours_per_unit * p_wo[wo.wo_number] for wo in wc_wos) <= wc.max_hours_per_shift,
                f"WC_Max_Hours_{wc_code}",
            )
            wc_mat_terms = [
                batch_dict[b_id].unit_weight_kg * m_wo[b_id, wo.wo_number]
                for wo in wc_wos
                for (b_id, wo_no) in m_wo
                if wo_no == wo.wo_number
            ]
            if wc_mat_terms:
                model += (
                    pulp.lpSum(wc_mat_terms) <= wc.max_capacity_kg_per_shift,
                    f"WC_Max_Weight_{wc_code}",
                )

        # 5. Solve menggunakan HiGHS
        solver = pulp.getSolver("HiGHS", msg=False, timeLimit=10)
        result = model.solve(solver)
        solver_status = result.status.name if result else "Not Solved"
        elapsed_ms = (time.time() - start_time) * 1000.0

        # 6. Parse Hasil
        allocations: List[AllocationItem] = []
        total_rev = 0.0
        for (b_id, c_id), var in x.items():
            qty = int(round(var.varValue or 0))
            if qty > 0:
                b = batch_dict[b_id]
                c = order_dict[c_id]
                t_price = qty * c.price_per_unit
                total_rev += t_price
                allocations.append(
                    AllocationItem(
                        batch_id=b.id,
                        commodity=b.commodity,
                        customer_id=c.id,
                        customer_name=c.name,
                        channel=c.channel,
                        quantity=qty,
                        unit_price=c.price_per_unit,
                        total_price=t_price,
                        batch_grade=b.grade,
                        batch_rsl=b.rsl,
                        customer_min_grade=c.min_grade,
                        customer_min_rsl=c.min_rsl,
                        sku_code=b.sku_code,
                        lot_number=b.lot_number,
                        status="Recommended",
                    )
                )

        wo_allocations: List[WorkOrderAllocationItem] = []
        total_prod_val = 0.0
        wo_fulfilled_units = 0
        for wo in active_wos:
            planned = int(round(p_wo[wo.wo_number].varValue or 0))
            wo_fulfilled_units += planned
            wo_val = planned * wo.production_value_per_unit
            total_prod_val += wo_val
            for (b_id, wo_no), var in m_wo.items():
                if wo_no != wo.wo_number:
                    continue
                qty = int(round(var.varValue or 0))
                if qty > 0:
                    b = batch_dict[b_id]
                    wo_allocations.append(
                        WorkOrderAllocationItem(
                            wo_number=wo.wo_number,
                            target_sku_code=wo.target_sku_code,
                            target_product_name=wo.target_product_name,
                            work_center_code=wo.work_center_code,
                            batch_id=b.id,
                            lot_number=b.lot_number,
                            sku_code=b.sku_code,
                            commodity=b.commodity,
                            allocated_qty=qty,
                            planned_output_qty=planned,
                            production_value=wo_val,
                            batch_grade=b.grade,
                            batch_rsl=b.rsl,
                            status="Recommended",
                        )
                    )

        unfulfilled_wos: List[UnfulfilledWorkOrder] = []
        for wo in active_wos:
            short = int(round(d_short[wo.wo_number].varValue or 0))
            if short > 0:
                unfulfilled_wos.append(
                    UnfulfilledWorkOrder(
                        wo_number=wo.wo_number,
                        target_product_name=wo.target_product_name,
                        target_qty=wo.target_qty,
                        planned_qty=wo.target_qty - short,
                        shortfall_qty=short,
                        delay_penalty_cost=short * wo.penalty_delay_per_unit,
                    )
                )

        unallocated: List[UnallocatedBatch] = []
        total_loss_cost = 0.0
        total_loss_units = 0
        for b in batches:
            rem = int(round(u_loss[b.id].varValue or 0))
            if rem > 0:
                cost = rem * b.unit_cost
                if b.qc_status != "Passed":
                    status_label = f"QC {b.qc_status} (Blocked)"
                    loss_cost_val = cost if b.rsl <= 2 else 0.0
                elif b.rsl <= 2:
                    total_loss_units += rem
                    total_loss_cost += cost
                    status_label = "Spoiled Food Loss"
                    loss_cost_val = cost
                else:
                    status_label = "Safe Carry-Over"
                    loss_cost_val = 0.0
                unallocated.append(
                    UnallocatedBatch(
                        batch_id=b.id,
                        commodity=b.commodity,
                        remaining_stock=rem,
                        rsl=b.rsl,
                        grade=b.grade,
                        loss_cost=loss_cost_val,
                        status=status_label,
                        qc_status=b.qc_status,
                    )
                )

        unmet: List[UnmetDemand] = []
        total_unmet_cost = 0.0
        total_unmet_units = 0
        for c in orders:
            unmet_qty = int(round(v_unmet[c.id].varValue or 0))
            fulfilled = c.demand - unmet_qty
            if unmet_qty > 0:
                pen = unmet_qty * c.penalty_unmet
                total_unmet_units += unmet_qty
                total_unmet_cost += pen
                unmet.append(
                    UnmetDemand(
                        customer_id=c.id,
                        customer_name=c.name,
                        ordered=c.demand,
                        fulfilled=fulfilled,
                        unmet=unmet_qty,
                        penalty_cost=pen,
                    )
                )

        obj_val = float(model.objective.value() or 0.0)

        return OptimizationResult(
            solver_status=solver_status,
            solve_time_ms=round(elapsed_ms, 2),
            total_revenue=total_rev,
            total_food_loss_cost=total_loss_cost,
            total_food_loss_units=total_loss_units,
            total_unmet_demand_cost=total_unmet_cost,
            total_unmet_demand_units=total_unmet_units,
            objective_value=round(obj_val, 2),
            allocations=allocations,
            unallocated_batches=unallocated,
            unmet_demands=unmet,
            risk_radar=radar,
            sector_mode=sector_mode,
            work_order_allocations=wo_allocations,
            unfulfilled_work_orders=unfulfilled_wos,
            total_production_value=total_prod_val,
            work_orders_fulfilled_units=wo_fulfilled_units,
            qc_blocked_units=qc_blocked_units,
        )
