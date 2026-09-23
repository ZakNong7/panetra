import time
from typing import List, Dict, Tuple, Optional
import pulp

from .models import (
    Batch,
    CustomerOrder,
    FleetConstraint,
    AllocationItem,
    UnallocatedBatch,
    UnmetDemand,
    RiskRadarSummary,
    OptimizationResult,
    GRADE_RANK
)

class PanetraSolver:
    """
    Core Decision Intelligence Engine (MILP Solver) for Perishable Produce DC.
    Formulates a multi-objective Mixed Integer Linear Program that maximizes revenue,
    minimizes perishable food-loss penalty, and minimizes unmet customer demand,
    subject to quality grading, anti-rejection shelf-life, and fleet constraints.
    """

    def __init__(
        self,
        weight_revenue: float = 1.0,
        weight_food_loss: float = 1.5,
        weight_unmet_demand: float = 0.8
    ):
        self.w1 = weight_revenue
        self.w2 = weight_food_loss
        self.w3 = weight_unmet_demand

    def solve(
        self,
        batches: List[Batch],
        orders: List[CustomerOrder],
        fleet: Optional[FleetConstraint] = None,
        locked_allocations: Optional[Dict[Tuple[str, str], int]] = None
    ) -> OptimizationResult:
        start_time = time.time()

        if fleet is None:
            fleet = FleetConstraint()

        locked = locked_allocations or {}

        # 1. Calculate Risk Radar summary of active inventory
        radar = RiskRadarSummary()
        for b in batches:
            radar.total_stock += b.stock
            if b.risk_level == "Safe":
                radar.safe_batches += 1
            elif b.risk_level == "Warning":
                radar.warning_batches += 1
                radar.total_value_at_risk += b.value_at_risk
            elif b.risk_level == "Critical":
                radar.critical_batches += 1
                radar.total_value_at_risk += b.value_at_risk

        # 2. Build PuLP Model
        model = pulp.LpProblem("Panetra_Batch_Allocation", pulp.LpMaximize)

        # Decision Variables:
        # x[i, j]: integer amount of batch i allocated to customer j
        x: Dict[Tuple[str, str], pulp.LpVariable] = {}
        # u_loss[i]: leftover units of batch i unallocated
        u_loss: Dict[str, pulp.LpVariable] = {}
        # v_unmet[j]: unmet demand for customer j
        v_unmet: Dict[str, pulp.LpVariable] = {}
        # y[j]: binary indicator whether customer j receives delivery
        y: Dict[str, pulp.LpVariable] = {}

        # Pre-filter eligible pairs based on Commodity, Grade and Shelf-Life
        eligible_pairs = set()
        for b in batches:
            for c in orders:
                is_commodity_ok = b.commodity == c.commodity
                is_grade_ok = GRADE_RANK[b.grade] >= GRADE_RANK[c.min_grade]
                is_rsl_ok = b.rsl >= c.min_rsl
                if is_commodity_ok and is_grade_ok and is_rsl_ok:
                    eligible_pairs.add((b.id, c.id))

        for b in batches:
            u_loss[b.id] = pulp.LpVariable(f"u_loss_{b.id}", lowBound=0, cat=pulp.LpInteger)
            for c in orders:
                if (b.id, c.id) in eligible_pairs:
                    var_name = f"x_{b.id}_{c.id}"
                    # Check if this allocation is locked by supervisor modify
                    if (b.id, c.id) in locked:
                        fixed_val = locked[(b.id, c.id)]
                        x[b.id, c.id] = pulp.LpVariable(var_name, lowBound=fixed_val, upBound=fixed_val, cat=pulp.LpInteger)
                    else:
                        x[b.id, c.id] = pulp.LpVariable(var_name, lowBound=0, upBound=min(b.stock, c.demand), cat=pulp.LpInteger)

        for c in orders:
            v_unmet[c.id] = pulp.LpVariable(f"v_unmet_{c.id}", lowBound=0, upBound=c.demand, cat=pulp.LpInteger)
            y[c.id] = pulp.LpVariable(f"y_deliver_{c.id}", cat=pulp.LpBinary)

        # 3. Objective Function:
        # Maximize: w1 * Revenue - w2 * FoodLossPenalty - w3 * UnmetDemandPenalty
        batch_dict = {b.id: b for b in batches}
        order_dict = {c.id: c for c in orders}

        revenue_terms = []
        for (b_id, c_id), var in x.items():
            price = order_dict[c_id].price_per_unit
            revenue_terms.append(price * var)

        loss_terms = []
        for b in batches:
            # Only batches with low RSL are at real risk of physical food loss if leftover
            if b.rsl <= 2:
                # Critical: will spoil if not rescued today
                penalty_per_unit = b.unit_cost * 2.5
                loss_terms.append(penalty_per_unit * u_loss[b.id])
            elif b.rsl <= 3:
                # Warning: high risk of degradation
                penalty_per_unit = b.unit_cost * 1.0
                loss_terms.append(penalty_per_unit * u_loss[b.id])
            else:
                # Safe inventory: normal carry-over to tomorrow, no food loss penalty
                pass

        unmet_terms = []
        for c in orders:
            unmet_terms.append(c.penalty_unmet * v_unmet[c.id])

        model += (
            self.w1 * pulp.lpSum(revenue_terms)
            - self.w2 * pulp.lpSum(loss_terms)
            - self.w3 * pulp.lpSum(unmet_terms)
        ), "Total_Multi_Objective_Value"

        # 4. Constraints

        # Constraint 1: Stock Conservation for each batch i
        for b in batches:
            allocated_from_b = [x[b.id, c.id] for c in orders if (b.id, c.id) in x]
            model += (
                pulp.lpSum(allocated_from_b) + u_loss[b.id] == b.stock,
                f"Stock_Conservation_{b.id}"
            )

        # Constraint 2: Demand Satisfaction for each customer j
        for c in orders:
            received_by_c = [x[b.id, c.id] for b in batches if (b.id, c.id) in x]
            model += (
                pulp.lpSum(received_by_c) + v_unmet[c.id] == c.demand,
                f"Demand_Satisfaction_{c.id}"
            )

        # Constraint 3: Anti-Rejection Delivery Threshold for each customer j
        # theta_j * D_j * y_j <= sum_i x_ij <= D_j * y_j
        for c in orders:
            received_by_c = [x[b.id, c.id] for b in batches if (b.id, c.id) in x]
            min_accept = int(c.anti_rejection_threshold * c.demand)
            model += (
                pulp.lpSum(received_by_c) >= min_accept * y[c.id],
                f"Anti_Rejection_Min_{c.id}"
            )
            model += (
                pulp.lpSum(received_by_c) <= c.demand * y[c.id],
                f"Anti_Rejection_Max_{c.id}"
            )

        # Constraint 4: Fleet Capacity Limits (Weight & Volume)
        weight_terms = []
        volume_terms = []
        for (b_id, c_id), var in x.items():
            b = batch_dict[b_id]
            weight_terms.append(b.unit_weight_kg * var)
            volume_terms.append(b.unit_volume_m3 * var)

        if weight_terms:
            model += (
                pulp.lpSum(weight_terms) <= fleet.max_weight_kg,
                "Fleet_Max_Weight"
            )
            model += (
                pulp.lpSum(volume_terms) <= fleet.max_volume_m3,
                "Fleet_Max_Volume"
            )

        # 5. Solve with CBC
        solver_cmd = pulp.PULP_CBC_CMD(msg=False, timeLimit=10)
        status_code = model.solve(solver_cmd)
        solver_status = pulp.LpStatus[status_code]

        elapsed_ms = (time.time() - start_time) * 1000.0

        # 6. Parse Results
        allocations: List[AllocationItem] = []
        total_rev = 0.0
        total_loss_cost = 0.0
        total_loss_units = 0
        total_unmet_cost = 0.0
        total_unmet_units = 0

        for (b_id, c_id), var in x.items():
            qty = int(var.varValue or 0)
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
                        status="Recommended"
                    )
                )

        unallocated: List[UnallocatedBatch] = []
        for b in batches:
            rem = int(u_loss[b.id].varValue or 0)
            if rem > 0:
                cost = rem * b.unit_cost
                is_spoil_risk = b.rsl <= 2
                if is_spoil_risk:
                    total_loss_units += rem
                    total_loss_cost += cost
                unallocated.append(
                    UnallocatedBatch(
                        batch_id=b.id,
                        commodity=b.commodity,
                        remaining_stock=rem,
                        rsl=b.rsl,
                        grade=b.grade,
                        loss_cost=cost if is_spoil_risk else 0.0,
                        status="Spoiled Food Loss" if is_spoil_risk else "Safe Carry-Over"
                    )
                )

        unmet: List[UnmetDemand] = []
        for c in orders:
            unmet_qty = int(v_unmet[c.id].varValue or 0)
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
                        penalty_cost=pen
                    )
                )

        obj_val = float(pulp.value(model.objective) or 0.0)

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
            risk_radar=radar
        )
