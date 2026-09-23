import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

try:
    from core.models import Batch, CustomerOrder, FleetConstraint, OptimizationResult
    from core.solver import PanetraSolver
    from core.fefo_baseline import FEFOBaseline
except ImportError:
    from .models import Batch, CustomerOrder, FleetConstraint, OptimizationResult
    from .solver import PanetraSolver
    from .fefo_baseline import FEFOBaseline
from typing import List, Dict, Tuple

def get_realistic_dc_dataset() -> Tuple[List[Batch], List[CustomerOrder], FleetConstraint]:
    """
    Generates realistic daily operational dataset for an Indonesian Fresh Produce DC
    (18 batches across 5 key commodities, with 10 B2B customer orders).
    Demonstrates the classic failure modes of conventional FEFO (dock rejection &
    un-salvaged near-expiry batches) vs Panetra Proactive Salvage Allocation.
    """
    batches = [
        # --- TOMAT ROMA (Total: 1,800 kg) ---
        Batch(id="B01", commodity="Tomat Roma", stock=350, grade="A", rsl=7, unit_cost=9000, visual_condition="Fresh"),
        Batch(id="B02", commodity="Tomat Roma", stock=300, grade="A", rsl=5, unit_cost=9000, visual_condition="Fresh"),
        Batch(id="B03", commodity="Tomat Roma", stock=250, grade="A", rsl=2, unit_cost=9000, visual_condition="Mature"), # Critical!
        Batch(id="B04", commodity="Tomat Roma", stock=400, grade="B", rsl=4, unit_cost=7500, visual_condition="Medium"),
        Batch(id="B05", commodity="Tomat Roma", stock=200, grade="B", rsl=2, unit_cost=7500, visual_condition="Mature"), # Critical!
        Batch(id="B06", commodity="Tomat Roma", stock=300, grade="C", rsl=2, unit_cost=5500, visual_condition="Mature"), # Critical!

        # --- CABAI MERAH KERITING (Total: 750 kg) ---
        Batch(id="B07", commodity="Cabai Merah", stock=200, grade="A", rsl=6, unit_cost=28000, visual_condition="Fresh"),
        Batch(id="B08", commodity="Cabai Merah", stock=180, grade="A", rsl=3, unit_cost=28000, visual_condition="Medium"), # Warning!
        Batch(id="B09", commodity="Cabai Merah", stock=220, grade="B", rsl=4, unit_cost=23000, visual_condition="Medium"),
        Batch(id="B10", commodity="Cabai Merah", stock=150, grade="B", rsl=2, unit_cost=23000, visual_condition="Mature"), # Critical!

        # --- WORTEL BRASTAGI (Total: 1,000 kg) ---
        Batch(id="B11", commodity="Wortel Brastagi", stock=450, grade="A", rsl=8, unit_cost=8000, visual_condition="Fresh"),
        Batch(id="B12", commodity="Wortel Brastagi", stock=300, grade="B", rsl=4, unit_cost=6500, visual_condition="Medium"),
        Batch(id="B13", commodity="Wortel Brastagi", stock=250, grade="B", rsl=2, unit_cost=6500, visual_condition="Mature"), # Critical!

        # --- KUBIS HIJAU (Total: 1,050 kg) ---
        Batch(id="B14", commodity="Kubis Hijau", stock=500, grade="A", rsl=6, unit_cost=5000, visual_condition="Fresh"),
        Batch(id="B15", commodity="Kubis Hijau", stock=350, grade="B", rsl=3, unit_cost=4000, visual_condition="Medium"), # Warning!
        Batch(id="B16", commodity="Kubis Hijau", stock=200, grade="C", rsl=1, unit_cost=3000, visual_condition="Mature"), # Critical!

        # --- KENTANG GRANOLA (Total: 1,000 kg) ---
        Batch(id="B17", commodity="Kentang Granola", stock=600, grade="A", rsl=12, unit_cost=11000, visual_condition="Fresh"),
        Batch(id="B18", commodity="Kentang Granola", stock=400, grade="B", rsl=7, unit_cost=9500, visual_condition="Medium"),
    ]

    orders = [
        # Premium Supermarket (Strict Grade A, High Shelf Life >= 5 days)
        CustomerOrder(
            id="C01",
            name="Supermarket Segar Grand",
            commodity="Tomat Roma",
            channel="Modern Retail",
            demand=650,
            min_grade="A",
            min_rsl=5,
            price_per_unit=17500,
            anti_rejection_threshold=0.7, # Strict drop-size threshold
            penalty_unmet=3000
        ),
        CustomerOrder(
            id="C02",
            name="Supermarket Segar Grand",
            commodity="Cabai Merah",
            channel="Modern Retail",
            demand=350,
            min_grade="A",
            min_rsl=4,
            price_per_unit=38000,
            anti_rejection_threshold=0.6,
            penalty_unmet=5000
        ),

        # Hypermarket (Grade B, RSL >= 4 days)
        CustomerOrder(
            id="C03",
            name="Hypermarket Lottemart",
            commodity="Tomat Roma",
            channel="Modern Retail",
            demand=500,
            min_grade="B",
            min_rsl=4,
            price_per_unit=14500,
            anti_rejection_threshold=0.6,
            penalty_unmet=2500
        ),
        CustomerOrder(
            id="C04",
            name="Hypermarket Lottemart",
            commodity="Kentang Granola",
            channel="Modern Retail",
            demand=700,
            min_grade="A",
            min_rsl=6,
            price_per_unit=16500,
            anti_rejection_threshold=0.5,
            penalty_unmet=2500
        ),

        # Horeca (Hotels & Casual Restaurants)
        CustomerOrder(
            id="C05",
            name="Hotel Grand Papandayan",
            commodity="Wortel Brastagi",
            channel="Horeca",
            demand=450,
            min_grade="A",
            min_rsl=4,
            price_per_unit=13500,
            anti_rejection_threshold=0.5,
            penalty_unmet=2500
        ),
        CustomerOrder(
            id="C06",
            name="Restoran Dapur Sunda",
            commodity="Tomat Roma",
            channel="Horeca",
            demand=300,
            min_grade="B",
            min_rsl=2,
            price_per_unit=12000,
            anti_rejection_threshold=0.5,
            penalty_unmet=1500
        ),
        CustomerOrder(
            id="C07",
            name="Restoran Dapur Sunda",
            commodity="Cabai Merah",
            channel="Horeca",
            demand=250,
            min_grade="B",
            min_rsl=2,
            price_per_unit=30000,
            anti_rejection_threshold=0.5,
            penalty_unmet=3000
        ),

        # Food Processing & Secondary Salvage (Sauce Factory, fast turnover, RSL >= 1)
        CustomerOrder(
            id="C08",
            name="Pabrik Saus Indosambal (Salvage)",
            commodity="Tomat Roma",
            channel="Food Processing",
            demand=350,
            min_grade="C",
            min_rsl=1,
            price_per_unit=9500,
            anti_rejection_threshold=0.5,
            penalty_unmet=1000
        ),
        CustomerOrder(
            id="C09",
            name="Pabrik Saus Indosambal (Salvage)",
            commodity="Cabai Merah",
            channel="Food Processing",
            demand=150,
            min_grade="C",
            min_rsl=1,
            price_per_unit=24000,
            anti_rejection_threshold=0.6, # min 90 kg
            penalty_unmet=1500
        ),

        # Wholesale Wet Market & Catering
        CustomerOrder(
            id="C10",
            name="Koperasi Pasar Caringin",
            commodity="Kubis Hijau",
            channel="Wholesale Market",
            demand=700,
            min_grade="B",
            min_rsl=2,
            price_per_unit=6500,
            anti_rejection_threshold=0.5,
            penalty_unmet=1000
        ),
        CustomerOrder(
            id="C11",
            name="Koperasi Pasar Caringin",
            commodity="Wortel Brastagi",
            channel="Wholesale Market",
            demand=500,
            min_grade="B",
            min_rsl=2,
            price_per_unit=9500,
            anti_rejection_threshold=0.5,
            penalty_unmet=1200
        ),
        CustomerOrder(
            id="C12",
            name="Katering Dapur Sehat (Salvage)",
            commodity="Kubis Hijau",
            channel="Food Processing",
            demand=200,
            min_grade="C",
            min_rsl=1,
            price_per_unit=4500,
            anti_rejection_threshold=0.4,
            penalty_unmet=800
        )
    ]

    fleet = FleetConstraint(
        max_weight_kg=8500.0,
        max_volume_m3=22.0
    )

    return batches, orders, fleet

def run_benchmark() -> Dict:
    """
    Executes head-to-head comparison between Panetra MILP and traditional FEFO baseline.
    """
    batches, orders, fleet = get_realistic_dc_dataset()
    
    # 1. Run Panetra MILP
    solver = PanetraSolver(weight_revenue=1.0, weight_food_loss=2.5, weight_unmet_demand=1.0)
    panetra_res: OptimizationResult = solver.solve(batches, orders, fleet)

    # 2. Run FEFO Baseline (orders processed by typical truck departure schedule)
    # Conventional DC loads early morning wholesale/horeca first, then retail, then salvage
    schedule = ["C10", "C11", "C05", "C06", "C07", "C01", "C02", "C03", "C04", "C08", "C09", "C12"]
    fefo_orders = sorted(orders, key=lambda c: schedule.index(c.id) if c.id in schedule else 99)
    fefo = FEFOBaseline()
    fefo_res = fefo.allocate(batches, fefo_orders)

    # 3. Calculate Value Protected
    loss_saved = fefo_res["total_food_loss_cost"] - panetra_res.total_food_loss_cost
    rev_gain = panetra_res.total_revenue - fefo_res["total_revenue"]
    value_protected = loss_saved + rev_gain
    
    fefo_loss = fefo_res["total_food_loss_cost"]
    panetra_loss = panetra_res.total_food_loss_cost
    eff_gain_pct = ((fefo_loss - panetra_loss) / fefo_loss * 100.0) if fefo_loss > 0 else 0.0

    panetra_res.fefo_revenue = fefo_res["total_revenue"]
    panetra_res.fefo_loss_cost = fefo_loss
    panetra_res.fefo_loss_units = fefo_res["total_food_loss_units"]
    panetra_res.value_protected = round(value_protected, 2)
    panetra_res.efficiency_gain_pct = round(eff_gain_pct, 1)

    return {
        "panetra": panetra_res,
        "fefo": fefo_res,
        "comparison": {
            "value_protected_rp": value_protected,
            "loss_reduction_rp": loss_saved,
            "revenue_gain_rp": rev_gain,
            "food_loss_diverted_units": fefo_res["total_food_loss_units"] - panetra_res.total_food_loss_units,
            "food_loss_reduction_pct": eff_gain_pct,
            "solve_time_ms": panetra_res.solve_time_ms
        }
    }

if __name__ == "__main__":
    print("=" * 74)
    print("PANETRA DECISION INTELLIGENCE - SIMULASI BENCHMARK vs FEFO")
    print("=" * 74)
    result = run_benchmark()
    p = result["panetra"]
    f = result["fefo"]
    c = result["comparison"]

    print(f"\n[1] STATUS SOLVER PANETRA: {p.solver_status} in {p.solve_time_ms:.1f} ms")
    print(f"  - Total Stok Dikelola       : {p.risk_radar.total_stock:,} kg")
    print(f"  - Batch Kritis (RSL <= 2)   : {p.risk_radar.critical_batches} batch")
    print(f"  - Batch Warning (RSL 3-4)   : {p.risk_radar.warning_batches} batch")
    print(f"  - Nilai Terancam (VaR)      : Rp {p.risk_radar.total_value_at_risk:,.0f}")
    
    print("\n[2] PERBANDINGAN PERFORMA OPERASIONAL:")
    print(f"  {'Metrik':<30} | {'FEFO Tradisional':<20} | {'Panetra MILP':<20}")
    print("  " + "-" * 74)
    print(f"  {'Pendapatan Terjual':<30} | Rp {f['total_revenue']:>17,.0f} | Rp {p.total_revenue:>17,.0f}")
    print(f"  {'Kerugian Food Loss':<30} | Rp {f['total_food_loss_cost']:>17,.0f} | Rp {p.total_food_loss_cost:>17,.0f}")
    print(f"  {'Stok Busuk / Terbuang':<30} | {f['total_food_loss_units']:>17,d} kg | {p.total_food_loss_units:>17,d} kg")
    print(f"    - Busuk di Gudang         | {f.get('warehouse_loss_units', 0):>17,d} kg | {p.total_food_loss_units:>17,d} kg")
    print(f"    - Ditolak di Dermaga (Dock)| {f.get('rejection_dock_units', 0):>17,d} kg | {0:>17,d} kg")
    print("  " + "-" * 74)
    print(f"  >> TOTAL VALUE PROTECTED    : Rp {c['value_protected_rp']:>17,.0f}")
    print(f"  >> PENURUNAN FOOD LOSS      : {c['food_loss_reduction_pct']:.1f}%")
    print(f"  >> VOLUME TERSELAMATKAN     : {c['food_loss_diverted_units']:,} kg")
    print("=" * 74)
