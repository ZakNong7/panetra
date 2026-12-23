import pytest
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core.models import Batch, CustomerOrder, FleetConstraint, GRADE_RANK
from core.solver import PanetraSolver
from core.benchmark import get_realistic_dc_dataset


def test_solver_optimal_status():
    batches, orders, fleet = get_realistic_dc_dataset()
    solver = PanetraSolver()
    result = solver.solve(batches, orders, fleet)

    assert result.solver_status == "Optimal"
    assert result.solve_time_ms > 0
    assert result.solve_time_ms < 5000
    assert result.total_revenue > 0


def test_stock_conservation():
    batches, orders, fleet = get_realistic_dc_dataset()
    solver = PanetraSolver()
    result = solver.solve(batches, orders, fleet)

    allocated_per_batch = {}
    for a in result.allocations:
        allocated_per_batch[a.batch_id] = allocated_per_batch.get(a.batch_id, 0) + a.quantity

    batch_map = {b.id: b for b in batches}
    for b_id, total_alloc in allocated_per_batch.items():
        assert total_alloc <= batch_map[b_id].stock, f"Batch {b_id} over-allocated: {total_alloc} > {batch_map[b_id].stock}"


def test_quality_grade_and_rsl_compliance():
    batches, orders, fleet = get_realistic_dc_dataset()
    solver = PanetraSolver()
    result = solver.solve(batches, orders, fleet)

    batch_map = {b.id: b for b in batches}
    order_map = {c.id: c for c in orders}

    for a in result.allocations:
        b = batch_map[a.batch_id]
        c = order_map[a.customer_id]
        assert b.commodity == c.commodity
        assert GRADE_RANK[b.grade] >= GRADE_RANK[c.min_grade]
        assert b.rsl >= c.min_rsl


def test_anti_rejection_threshold():
    batches, orders, fleet = get_realistic_dc_dataset()
    solver = PanetraSolver()
    result = solver.solve(batches, orders, fleet)

    delivered_per_customer = {}
    for a in result.allocations:
        delivered_per_customer[a.customer_id] = delivered_per_customer.get(a.customer_id, 0) + a.quantity

    order_map = {c.id: c for c in orders}
    for c_id, total_deliv in delivered_per_customer.items():
        c = order_map[c_id]
        min_thresh = int(c.anti_rejection_threshold * c.demand)
        assert total_deliv >= min_thresh
        assert total_deliv <= c.demand


def test_fleet_capacity_limits():
    batches, orders, fleet = get_realistic_dc_dataset()
    strict_fleet = FleetConstraint(max_weight_kg=3000.0, max_volume_m3=8.0)
    solver = PanetraSolver()
    result = solver.solve(batches, orders, strict_fleet)

    batch_map = {b.id: b for b in batches}
    total_weight = sum(batch_map[a.batch_id].unit_weight_kg * a.quantity for a in result.allocations)
    total_volume = sum(batch_map[a.batch_id].unit_volume_m3 * a.quantity for a in result.allocations)

    assert total_weight <= strict_fleet.max_weight_kg + 1e-3
    assert total_volume <= strict_fleet.max_volume_m3 + 1e-3


def test_dispatch_copilot_modify_lock():
    batches, orders, fleet = get_realistic_dc_dataset()
    solver = PanetraSolver()
    base_result = solver.solve(batches, orders, fleet)
    assert len(base_result.allocations) > 0

    locked = {("B01", "C01"): 200}
    modified_result = solver.solve(batches, orders, fleet, locked_allocations=locked)

    b01_c01_alloc = [a for a in modified_result.allocations if a.batch_id == "B01" and a.customer_id == "C01"]
    assert len(b01_c01_alloc) == 1
    assert b01_c01_alloc[0].quantity == 200
    assert modified_result.solver_status == "Optimal"


def test_rsl_risk_boundaries_and_empty_inputs():
    """TC-SOL-07: Boundary check untuk level risiko RSL (Critical<=2, Warning 3-4, Safe>=5) dan input kosong."""
    b_crit = Batch(id="BC", commodity="A", stock=10, grade="A", rsl=2, unit_cost=1000)
    b_warn = Batch(id="BW", commodity="A", stock=10, grade="A", rsl=3, unit_cost=1000)
    b_safe = Batch(id="BS", commodity="A", stock=10, grade="A", rsl=5, unit_cost=1000)

    assert b_crit.risk_level == "Critical" and b_crit.value_at_risk == 10000.0
    assert b_warn.risk_level == "Warning" and b_warn.value_at_risk == 10000.0
    assert b_safe.risk_level == "Safe" and b_safe.value_at_risk == 0.0

    # Tanpa order, batch critical tercatat Spoiled Food Loss, batch safe tercatat Safe Carry-Over
    res = PanetraSolver().solve([b_crit, b_warn, b_safe], [])
    assert res.solver_status == "Optimal"
    assert res.total_food_loss_units == 10
    status_by_id = {u.batch_id: u.status for u in res.unallocated_batches}
    assert status_by_id["BC"] == "Spoiled Food Loss"
    assert status_by_id["BS"] == "Safe Carry-Over"
