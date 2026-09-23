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
    assert result.solve_time_ms < 5000  # Sub-second to 5-second guarantee
    assert result.total_revenue > 0

def test_stock_conservation():
    batches, orders, fleet = get_realistic_dc_dataset()
    solver = PanetraSolver()
    result = solver.solve(batches, orders, fleet)

    # Sum allocated per batch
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

        # Commodity must match
        assert b.commodity == c.commodity, f"Commodity mismatch: {b.commodity} vs {c.commodity}"
        # Grade must satisfy requirement
        assert GRADE_RANK[b.grade] >= GRADE_RANK[c.min_grade], f"Grade violated: {b.grade} < {c.min_grade}"
        # RSL must satisfy requirement
        assert b.rsl >= c.min_rsl, f"RSL violated: {b.rsl} < {c.min_rsl}"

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
        assert total_deliv >= min_thresh, f"Customer {c_id} received {total_deliv} below threshold {min_thresh}"
        assert total_deliv <= c.demand, f"Customer {c_id} received {total_deliv} exceeding demand {c.demand}"

def test_fleet_capacity_limits():
    batches, orders, fleet = get_realistic_dc_dataset()
    # Enforce strict fleet limit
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
    
    # 1. Base solve
    base_result = solver.solve(batches, orders, fleet)
    assert len(base_result.allocations) > 0

    # 2. Supervisor locks/modifies B01 -> C01 to 200 kg (C01 needs min 455 kg, B02 has 300 kg)
    locked = {("B01", "C01"): 200}
    modified_result = solver.solve(batches, orders, fleet, locked_allocations=locked)

    # Verify that B01 -> C01 is exactly 200 kg
    b01_c01_alloc = [a for a in modified_result.allocations if a.batch_id == "B01" and a.customer_id == "C01"]
    assert len(b01_c01_alloc) == 1
    assert b01_c01_alloc[0].quantity == 200
    assert modified_result.solver_status == "Optimal"
