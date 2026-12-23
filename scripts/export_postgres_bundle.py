"""
Membuat 1 berkas SQL PostgreSQL lengkap (Skema 13 Tabel + Anti-Redundansi + Data Olahan Kaggle)
siap dibagikan dan langsung dieksekusi di Supabase SQL Editor, pgAdmin, DBeaver, maupun psql.
"""
import csv
import os
import sys

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MIGRATIONS_DIR = os.path.join(BASE_DIR, "db", "migrations")
KAGGLE_DIR = os.path.join(BASE_DIR, "data", "kaggle_ready")
OUT_SQL = r"C:\Users\Advan\Videos\Proyek 1\Proyek 2\panetra_postgres_full.sql"


def sql_str(val):
    if val is None or val == "":
        return "NULL"
    return "'" + str(val).replace("'", "''") + "'"


def build_bundle():
    parts = []
    parts.append(
        "-- ============================================================================\n"
        "-- PANETRA v2.0 ERP — Complete PostgreSQL / Supabase Database Bundle\n"
        "-- Berisi: Skema Relasional 13 Tabel (001 + 002) + Constraint Anti-Redundansi\n"
        "--         (003) + Dataset Kaggle Tervalidasi (38 SKU, 5 Mesin, 47 Lot, 32 Order)\n"
        "-- Sifat : Idempoten (aman dijalankan berulang via ON CONFLICT DO UPDATE)\n"
        "-- ============================================================================\n\n"
        "-- Pastikan role anon/authenticated tersedia jika dijalankan di PostgreSQL lokal\n"
        "do $$\n"
        "begin\n"
        "  if not exists (select 1 from pg_roles where rolname = 'anon') then\n"
        "    create role anon nologin;\n"
        "  end if;\n"
        "  if not exists (select 1 from pg_roles where rolname = 'authenticated') then\n"
        "    create role authenticated nologin;\n"
        "  end if;\n"
        "end $$;\n"
    )

    for mig in ("001_initial_schema.sql", "002_manufacturing_erp.sql", "003_anti_redundancy_constraints.sql"):
        path = os.path.join(MIGRATIONS_DIR, mig)
        with open(path, "r", encoding="utf-8") as f:
            parts.append(f"\n-- >>> START MIGRATION: {mig} <<<\n" + f.read().strip() + f"\n-- >>> END MIGRATION: {mig} <<<\n")

    # Pastikan RLS & Grants aktif pada 7 tabel awal juga bila dijalankan di fresh DB
    parts.append(
        "\n-- >>> RLS & GRANTS UNTUK 7 TABEL AWAL (IDEMPOTEN) <<<\n"
        "do $$\n"
        "declare\n"
        "  t text;\n"
        "begin\n"
        "  foreach t in array array['batches','customer_orders','fleet_constraints','optimization_sessions','allocation_items','unallocated_batches','unmet_demands']\n"
        "  loop\n"
        "    execute format('alter table public.%I enable row level security', t);\n"
        "    execute format('drop policy if exists %I on public.%I', t || '_anon_select', t);\n"
        "    execute format('create policy %I on public.%I for select to anon using (true)', t || '_anon_select', t);\n"
        "    execute format('drop policy if exists %I on public.%I', t || '_auth_all', t);\n"
        "    execute format('create policy %I on public.%I for all to authenticated using (true) with check (true)', t || '_auth_all', t);\n"
        "  end loop;\n"
        "end $$;\n"
        "grant select on public.batches, public.customer_orders, public.fleet_constraints, public.optimization_sessions, public.allocation_items, public.unallocated_batches, public.unmet_demands to anon;\n"
        "grant select, insert, update, delete on public.batches, public.customer_orders, public.fleet_constraints, public.optimization_sessions, public.allocation_items, public.unallocated_batches, public.unmet_demands to authenticated;\n"
    )

    # ------------------------------------------------------------------
    # DATA SECTION (UPSERT IDEMPOTEN — BEBAS REDUNDANSI)
    # ------------------------------------------------------------------
    parts.append("\n-- >>> SEED DATA KAGGLE TERVALIDASI (IDEMPOTENT UPSERT) <<<\nbegin;\n")

    # 1. product_skus
    skus = list(csv.DictReader(open(os.path.join(KAGGLE_DIR, "product_skus_kaggle.csv"), encoding="utf-8")))
    parts.append(
        "insert into public.product_skus (sku_code, name, material_type, sector, uom, standard_cost, shelf_life_days, erp_external_id)\nvalues\n  "
        + ",\n  ".join(
            f"({sql_str(r['sku_code'])}, {sql_str(r['name'])}, {sql_str(r['material_type'])}, {sql_str(r['sector'])}, "
            f"{sql_str(r['uom'])}, {float(r['standard_cost']):.2f}, {int(r['shelf_life_days'])}, {sql_str(r['erp_external_id'])})"
            for r in skus
        )
        + "\non conflict (sku_code) do update set\n"
        "  name = excluded.name,\n"
        "  material_type = excluded.material_type,\n"
        "  sector = excluded.sector,\n"
        "  uom = excluded.uom,\n"
        "  standard_cost = excluded.standard_cost,\n"
        "  shelf_life_days = excluded.shelf_life_days,\n"
        "  erp_external_id = excluded.erp_external_id;\n"
    )

    # 2. work_centers
    wcs = list(csv.DictReader(open(os.path.join(KAGGLE_DIR, "work_centers_kaggle.csv"), encoding="utf-8")))
    parts.append(
        "\ninsert into public.work_centers (code, name, plant_code, max_hours_per_shift, max_capacity_kg_per_shift, hourly_operating_cost, is_active)\nvalues\n  "
        + ",\n  ".join(
            f"({sql_str(r['code'])}, {sql_str(r['name'])}, {sql_str(r['plant_code'])}, {float(r['max_hours_per_shift']):.2f}, "
            f"{float(r['max_capacity_kg_per_shift']):.2f}, {float(r['hourly_operating_cost']):.2f}, {r['is_active'].lower()})"
            for r in wcs
        )
        + "\non conflict (code) do update set\n"
        "  name = excluded.name,\n"
        "  plant_code = excluded.plant_code,\n"
        "  max_hours_per_shift = excluded.max_hours_per_shift,\n"
        "  max_capacity_kg_per_shift = excluded.max_capacity_kg_per_shift,\n"
        "  hourly_operating_cost = excluded.hourly_operating_cost,\n"
        "  is_active = excluded.is_active;\n"
    )

    # 3. batches (tanpa risk_level karena GENERATED ALWAYS AS STORED!)
    batches = list(csv.DictReader(open(os.path.join(KAGGLE_DIR, "batches_perishable_kaggle.csv"), encoding="utf-8")))
    parts.append(
        "\ninsert into public.batches (batch_id, commodity, stock, grade, rsl, unit_cost, unit_weight_kg, unit_volume_m3, visual_condition, inbound_date, sector_mode, sku_code, lot_number, material_type, qc_status, plant_code, warehouse_zone)\nvalues\n  "
        + ",\n  ".join(
            f"({sql_str(r['batch_id'])}, {sql_str(r['commodity'])}, {int(r['stock'])}, {sql_str(r['grade'])}, {int(r['rsl'])}, "
            f"{float(r['unit_cost']):.2f}, {float(r['unit_weight_kg']):.4f}, {float(r['unit_volume_m3']):.6f}, {sql_str(r['visual_condition'])}, "
            f"{sql_str(r['inbound_date'])}::date, {sql_str(r['sector_mode'])}, {sql_str(r['sku_code'])}, {sql_str(r['lot_number'])}, "
            f"{sql_str(r['material_type'])}, {sql_str(r['qc_status'])}, {sql_str(r['plant_code'])}, {sql_str(r['warehouse_zone'])})"
            for r in batches
        )
        + "\non conflict (batch_id) do update set\n"
        "  commodity = excluded.commodity,\n"
        "  stock = excluded.stock,\n"
        "  grade = excluded.grade,\n"
        "  rsl = excluded.rsl,\n"
        "  unit_cost = excluded.unit_cost,\n"
        "  unit_weight_kg = excluded.unit_weight_kg,\n"
        "  unit_volume_m3 = excluded.unit_volume_m3,\n"
        "  visual_condition = excluded.visual_condition,\n"
        "  inbound_date = excluded.inbound_date,\n"
        "  sector_mode = excluded.sector_mode,\n"
        "  sku_code = excluded.sku_code,\n"
        "  lot_number = excluded.lot_number,\n"
        "  material_type = excluded.material_type,\n"
        "  qc_status = excluded.qc_status,\n"
        "  plant_code = excluded.plant_code,\n"
        "  warehouse_zone = excluded.warehouse_zone;\n"
    )

    # 4. customer_orders
    orders = list(csv.DictReader(open(os.path.join(KAGGLE_DIR, "customer_orders_kaggle.csv"), encoding="utf-8")))
    parts.append(
        "\ninsert into public.customer_orders (customer_id, name, commodity, channel, demand, min_grade, min_rsl, price_per_unit, anti_rejection_threshold, penalty_unmet, sector_mode, sku_code, order_type)\nvalues\n  "
        + ",\n  ".join(
            f"({sql_str(r['customer_id'])}, {sql_str(r['name'])}, {sql_str(r['commodity'])}, {sql_str(r['channel'])}, "
            f"{int(r['demand'])}, {sql_str(r['min_grade'])}, {int(r['min_rsl'])}, {float(r['price_per_unit']):.2f}, "
            f"{float(r['anti_rejection_threshold']):.4f}, {float(r['penalty_unmet']):.2f}, {sql_str(r['sector_mode'])}, "
            f"{sql_str(r['sku_code'])}, {sql_str(r['order_type'])})"
            for r in orders
        )
        + "\non conflict (customer_id) do update set\n"
        "  name = excluded.name,\n"
        "  commodity = excluded.commodity,\n"
        "  channel = excluded.channel,\n"
        "  demand = excluded.demand,\n"
        "  min_grade = excluded.min_grade,\n"
        "  min_rsl = excluded.min_rsl,\n"
        "  price_per_unit = excluded.price_per_unit,\n"
        "  anti_rejection_threshold = excluded.anti_rejection_threshold,\n"
        "  penalty_unmet = excluded.penalty_unmet,\n"
        "  sector_mode = excluded.sector_mode,\n"
        "  sku_code = excluded.sku_code,\n"
        "  order_type = excluded.order_type;\n"
    )

    # 5. fleet_constraints default
    parts.append(
        "\ninsert into public.fleet_constraints (operational_date, max_weight_kg, max_volume_m3)\n"
        "values (current_date, 10000.00, 25.000)\n"
        "on conflict (operational_date) do update set\n"
        "  max_weight_kg = excluded.max_weight_kg,\n"
        "  max_volume_m3 = excluded.max_volume_m3;\n"
    )

    parts.append("\ncommit;\n")

    content = "\n".join(parts)
    with open(OUT_SQL, "w", encoding="utf-8") as f:
        f.write(content)
    print(
        f"Generated SQL bundle: {OUT_SQL} ({os.path.getsize(OUT_SQL)} bytes, "
        f"{len(skus)} SKUs, {len(wcs)} WCs, {len(batches)} Batches, {len(orders)} Orders)"
    )


if __name__ == "__main__":
    build_bundle()
