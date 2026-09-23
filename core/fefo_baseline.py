from typing import List, Dict
import copy
from .models import (
    Batch,
    CustomerOrder,
    AllocationItem,
    GRADE_RANK
)

class FEFOBaseline:
    """
    Standard FEFO (First-Expired, First-Out) heuristic allocator.
    Serves as the conventional baseline representing how traditional WMS/ERP
    currently operates in fresh produce distribution centers.
    """

    def allocate(
        self,
        batches: List[Batch],
        orders: List[CustomerOrder]
    ) -> Dict:
        # Deepcopy to track remaining stock without mutating inputs
        rem_batches = [copy.deepcopy(b) for b in batches]
        
        # In conventional FEFO, batches are strictly sorted by RSL ascending (oldest first)
        rem_batches.sort(key=lambda b: (b.rsl, -GRADE_RANK[b.grade]))
        
        # Orders are processed in order of arrival / priority
        allocations: List[AllocationItem] = []
        total_revenue = 0.0
        
        for c in orders:
            needed = c.demand
            # Candidate batches matching customer requirement
            for b in rem_batches:
                if needed <= 0:
                    break
                if b.stock <= 0:
                    continue
                
                # Check eligibility (commodity, grade, and shelf life)
                is_commodity_ok = b.commodity == c.commodity
                is_grade_ok = GRADE_RANK[b.grade] >= GRADE_RANK[c.min_grade]
                is_rsl_ok = b.rsl >= c.min_rsl
                
                if is_commodity_ok and is_grade_ok and is_rsl_ok:
                    take = min(b.stock, needed)
                    b.stock -= take
                    needed -= take
                    item_price = take * c.price_per_unit
                    allocations.append(
                        AllocationItem(
                            batch_id=b.id,
                            commodity=b.commodity,
                            customer_id=c.id,
                            customer_name=c.name,
                            channel=c.channel,
                            quantity=take,
                            unit_price=c.price_per_unit,
                            total_price=item_price,
                            batch_grade=b.grade,
                            batch_rsl=b.rsl,
                            customer_min_grade=c.min_grade,
                            customer_min_rsl=c.min_rsl
                        )
                    )

        # Check for Rejection-at-Dock on conventional FEFO
        # If total allocated to customer j is below theta_j * demand_j, customer rejects delivery at dock!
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
            if delivered < min_thresh and delivered > 0:
                # REJECTION AT DOCK! Goods rejected, roundtrip logistics burned, produce degrades
                rejection_food_loss_units += delivered
                # Incur average procurement cost
                rejection_food_loss_cost += delivered * (c.price_per_unit * 0.7)
            else:
                # Accepted
                for alloc in allocations:
                    if alloc.customer_id == c.id:
                        valid_allocations.append(alloc)
                        total_revenue += alloc.total_price

        # Unallocated batches with RSL <= 2 in warehouse are spoiled food loss
        warehouse_food_loss_cost = 0.0
        warehouse_food_loss_units = 0
        for b in rem_batches:
            if b.stock > 0 and b.rsl <= 2:
                warehouse_food_loss_units += b.stock
                warehouse_food_loss_cost += (b.stock * b.unit_cost)

        total_loss_cost = warehouse_food_loss_cost + rejection_food_loss_cost
        total_loss_units = warehouse_food_loss_units + rejection_food_loss_units

        return {
            "total_revenue": total_revenue,
            "total_food_loss_cost": total_loss_cost,
            "total_food_loss_units": total_loss_units,
            "warehouse_loss_units": warehouse_food_loss_units,
            "rejection_dock_units": rejection_food_loss_units,
            "allocations": valid_allocations,
            "remaining_inventory": rem_batches
        }
