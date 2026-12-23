"""
Skrip Impor Dataset Kaggle ke Supabase PostgreSQL (Idempoten & Anti-Redundansi).
Cara pakai setelah mengisi .env (SUPABASE_URL & SUPABASE_SERVICE_ROLE_KEY):
  python db/import_kaggle_to_supabase.py --replace
"""
import argparse
import csv
import os
import sys

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BASE_DIR)

from core.models import Batch, CustomerOrder, ProductSKU, WorkCenterConstraint
from db.repository import SupabaseRepository


def main():
    parser = argparse.ArgumentParser(description="Import Kaggle CSV datasets into Supabase safely without duplicates.")
    parser.add_argument("--replace", action="store_true", help="Hapus batch/order agro_dc lama sebelum impor agar tidak tercampur data demo.")
    args = parser.parse_args()

    repo = SupabaseRepository()
    data_dir = os.path.join(BASE_DIR, "data", "kaggle_ready")

    skus = [
        ProductSKU(
            sku_code=r["sku_code"],
            name=r["name"],
            material_type=r["material_type"],
            sector=r["sector"],
            uom=r["uom"],
            standard_cost=float(r["standard_cost"]),
            shelf_life_days=int(r["shelf_life_days"]),
            erp_external_id=r["erp_external_id"] or None,
        )
        for r in csv.DictReader(open(os.path.join(data_dir, "product_skus_kaggle.csv"), encoding="utf-8"))
    ]
    wcs = [
        WorkCenterConstraint(
            code=r["code"],
            name=r["name"],
            plant_code=r["plant_code"],
            max_hours_per_shift=float(r["max_hours_per_shift"]),
            max_capacity_kg_per_shift=float(r["max_capacity_kg_per_shift"]),
            hourly_operating_cost=float(r["hourly_operating_cost"]),
            is_active=r["is_active"].lower() == "true",
        )
        for r in csv.DictReader(open(os.path.join(data_dir, "work_centers_kaggle.csv"), encoding="utf-8"))
    ]
    batches = [
        Batch(
            id=r["batch_id"],
            commodity=r["commodity"],
            stock=int(r["stock"]),
            grade=r["grade"],
            rsl=int(r["rsl"]),
            unit_cost=float(r["unit_cost"]),
            unit_weight_kg=float(r["unit_weight_kg"]),
            unit_volume_m3=float(r["unit_volume_m3"]),
            visual_condition=r["visual_condition"],
            inbound_date=r["inbound_date"] or None,
            sector_mode=r["sector_mode"],
            sku_code=r["sku_code"] or None,
            lot_number=r["lot_number"] or None,
            material_type=r["material_type"],
            qc_status=r["qc_status"],
            plant_code=r["plant_code"],
            warehouse_zone=r["warehouse_zone"],
        )
        for r in csv.DictReader(open(os.path.join(data_dir, "batches_perishable_kaggle.csv"), encoding="utf-8"))
    ]
    orders = [
        CustomerOrder(
            id=r["customer_id"],
            name=r["name"],
            commodity=r["commodity"],
            channel=r["channel"],
            demand=int(r["demand"]),
            min_grade=r["min_grade"],
            min_rsl=int(r["min_rsl"]),
            price_per_unit=float(r["price_per_unit"]),
            anti_rejection_threshold=float(r["anti_rejection_threshold"]),
            penalty_unmet=float(r["penalty_unmet"]),
            sector_mode=r["sector_mode"],
            sku_code=r["sku_code"] or None,
            order_type=r["order_type"],
        )
        for r in csv.DictReader(open(os.path.join(data_dir, "customer_orders_kaggle.csv"), encoding="utf-8"))
    ]

    if args.replace:
        for old_b in repo.list_batches("agro_dc"):
            repo.delete_batch(old_b["id"])
        for old_o in repo.list_orders("agro_dc"):
            repo.delete_order(old_o["id"])

    for s in skus:
        repo.upsert_sku(s)
    for wc in wcs:
        repo.upsert_work_center(wc)
    for b in batches:
        repo.upsert_batch(b)
    for o in orders:
        repo.upsert_order(o)

    print("Import selesai tanpa duplikasi:")
    print(f" - product_skus: {len(repo.list_skus())}")
    print(f" - work_centers: {len(repo.list_work_centers())}")
    print(f" - batches (agro_dc): {len(repo.list_batches('agro_dc'))}")
    print(f" - customer_orders (agro_dc): {len(repo.list_orders('agro_dc'))}")


if __name__ == "__main__":
    main()
