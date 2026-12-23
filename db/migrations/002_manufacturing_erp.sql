-- ============================================================
-- PANETRA - Hybrid Manufacturing ERP & Perishable Intelligence
-- Migration 002: Manufacturing ERP Extension (Idempotent)
-- Aligns with Odoo (mrp.bom, mrp.production, stock.lot) & SAP PP/MM
-- ============================================================

-- Fix mutable search_path on existing trigger function
create or replace function public.update_updated_at_column()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

-- ============================================================
-- 1. TABLE: product_skus (Master Material / SKU ERP)
-- ============================================================
create table if not exists public.product_skus (
  id               uuid primary key default gen_random_uuid(),
  sku_code         text not null unique,
  name             text not null,
  material_type    text not null check (material_type in ('RAW', 'WIP', 'FG')),
  sector           text not null default 'manufacturing_fnb'
                     check (sector in ('manufacturing_fnb', 'agro_dc')),
  uom              text not null default 'kg',
  standard_cost    numeric(15, 2) not null default 0 check (standard_cost >= 0),
  shelf_life_days  integer not null default 7 check (shelf_life_days >= 0),
  erp_external_id  text,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);

comment on table public.product_skus is 'Master SKU/Material ERP compatible with Odoo product.product & SAP MARA';

create index if not exists idx_product_skus_code on public.product_skus (sku_code);
create index if not exists idx_product_skus_type on public.product_skus (material_type);
create index if not exists idx_product_skus_sector on public.product_skus (sector);

alter table public.product_skus enable row level security;

drop policy if exists "product_skus_anon_select" on public.product_skus;
create policy "product_skus_anon_select" on public.product_skus for select to anon using (true);
drop policy if exists "product_skus_auth_select" on public.product_skus;
create policy "product_skus_auth_select" on public.product_skus for select to authenticated using (true);
drop policy if exists "product_skus_auth_insert" on public.product_skus;
create policy "product_skus_auth_insert" on public.product_skus for insert to authenticated with check (true);
drop policy if exists "product_skus_auth_update" on public.product_skus;
create policy "product_skus_auth_update" on public.product_skus for update to authenticated using (true) with check (true);
drop policy if exists "product_skus_auth_delete" on public.product_skus;
create policy "product_skus_auth_delete" on public.product_skus for delete to authenticated using (true);

drop trigger if exists product_skus_updated_at on public.product_skus;
create trigger product_skus_updated_at
  before update on public.product_skus
  for each row execute function public.update_updated_at_column();

-- ============================================================
-- 2. TABLE: bill_of_materials & bom_lines (Recipe / MRP BOM)
-- ============================================================
create table if not exists public.bill_of_materials (
  id                uuid primary key default gen_random_uuid(),
  bom_code          text not null unique,
  name              text not null,
  finished_sku_id   uuid references public.product_skus (id) on delete set null,
  finished_sku_code text not null,
  output_qty        numeric(12, 4) not null default 1.0 check (output_qty > 0),
  batch_yield_pct   numeric(5, 2) not null default 100.0 check (batch_yield_pct > 0 and batch_yield_pct <= 100),
  is_active         boolean not null default true,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);

create index if not exists idx_bom_code on public.bill_of_materials (bom_code);
create index if not exists idx_bom_finished_sku_id on public.bill_of_materials (finished_sku_id);
create index if not exists idx_bom_finished_sku_code on public.bill_of_materials (finished_sku_code);

alter table public.bill_of_materials enable row level security;

drop policy if exists "bom_anon_select" on public.bill_of_materials;
create policy "bom_anon_select" on public.bill_of_materials for select to anon using (true);
drop policy if exists "bom_auth_select" on public.bill_of_materials;
create policy "bom_auth_select" on public.bill_of_materials for select to authenticated using (true);
drop policy if exists "bom_auth_insert" on public.bill_of_materials;
create policy "bom_auth_insert" on public.bill_of_materials for insert to authenticated with check (true);
drop policy if exists "bom_auth_update" on public.bill_of_materials;
create policy "bom_auth_update" on public.bill_of_materials for update to authenticated using (true) with check (true);
drop policy if exists "bom_auth_delete" on public.bill_of_materials;
create policy "bom_auth_delete" on public.bill_of_materials for delete to authenticated using (true);

drop trigger if exists bom_updated_at on public.bill_of_materials;
create trigger bom_updated_at
  before update on public.bill_of_materials
  for each row execute function public.update_updated_at_column();

create table if not exists public.bom_lines (
  id                 uuid primary key default gen_random_uuid(),
  bom_id             uuid not null references public.bill_of_materials (id) on delete cascade,
  component_sku_id   uuid references public.product_skus (id) on delete set null,
  component_sku_code text not null,
  component_name     text not null,
  qty_per_unit       numeric(12, 4) not null check (qty_per_unit > 0),
  scrap_factor       numeric(5, 4) not null default 0.0 check (scrap_factor >= 0 and scrap_factor < 1),
  created_at         timestamptz not null default now()
);

create index if not exists idx_bom_lines_bom_id on public.bom_lines (bom_id);
create index if not exists idx_bom_lines_comp_sku_id on public.bom_lines (component_sku_id);
create index if not exists idx_bom_lines_comp_code on public.bom_lines (component_sku_code);

alter table public.bom_lines enable row level security;

drop policy if exists "bom_lines_anon_select" on public.bom_lines;
create policy "bom_lines_anon_select" on public.bom_lines for select to anon using (true);
drop policy if exists "bom_lines_auth_select" on public.bom_lines;
create policy "bom_lines_auth_select" on public.bom_lines for select to authenticated using (true);
drop policy if exists "bom_lines_auth_insert" on public.bom_lines;
create policy "bom_lines_auth_insert" on public.bom_lines for insert to authenticated with check (true);
drop policy if exists "bom_lines_auth_update" on public.bom_lines;
create policy "bom_lines_auth_update" on public.bom_lines for update to authenticated using (true) with check (true);
drop policy if exists "bom_lines_auth_delete" on public.bom_lines;
create policy "bom_lines_auth_delete" on public.bom_lines for delete to authenticated using (true);

-- ============================================================
-- 3. TABLE: work_centers (Production Line / Machine Capacity)
-- ============================================================
create table if not exists public.work_centers (
  id                       uuid primary key default gen_random_uuid(),
  code                     text not null unique,
  name                     text not null,
  plant_code               text not null default 'PLANT-BDG-01',
  max_hours_per_shift      numeric(6, 2) not null default 8.0 check (max_hours_per_shift > 0),
  max_capacity_kg_per_shift numeric(12, 2) not null default 5000.0 check (max_capacity_kg_per_shift > 0),
  hourly_operating_cost    numeric(15, 2) not null default 0 check (hourly_operating_cost >= 0),
  is_active                boolean not null default true,
  created_at               timestamptz not null default now(),
  updated_at               timestamptz not null default now()
);

create index if not exists idx_work_centers_code on public.work_centers (code);
create index if not exists idx_work_centers_plant on public.work_centers (plant_code);

alter table public.work_centers enable row level security;

drop policy if exists "work_centers_anon_select" on public.work_centers;
create policy "work_centers_anon_select" on public.work_centers for select to anon using (true);
drop policy if exists "work_centers_auth_select" on public.work_centers;
create policy "work_centers_auth_select" on public.work_centers for select to authenticated using (true);
drop policy if exists "work_centers_auth_insert" on public.work_centers;
create policy "work_centers_auth_insert" on public.work_centers for insert to authenticated with check (true);
drop policy if exists "work_centers_auth_update" on public.work_centers;
create policy "work_centers_auth_update" on public.work_centers for update to authenticated using (true) with check (true);
drop policy if exists "work_centers_auth_delete" on public.work_centers;
create policy "work_centers_auth_delete" on public.work_centers for delete to authenticated using (true);

drop trigger if exists work_centers_updated_at on public.work_centers;
create trigger work_centers_updated_at
  before update on public.work_centers
  for each row execute function public.update_updated_at_column();

-- ============================================================
-- 4. TABLE: work_orders (Manufacturing Work Orders / MRP)
-- ============================================================
create table if not exists public.work_orders (
  id                      uuid primary key default gen_random_uuid(),
  wo_number               text not null unique,
  bom_id                  uuid references public.bill_of_materials (id) on delete set null,
  bom_code                text not null,
  target_sku_code         text not null,
  target_product_name     text not null,
  work_center_id          uuid references public.work_centers (id) on delete set null,
  work_center_code        text not null,
  target_qty              integer not null check (target_qty > 0),
  min_material_grade      text not null default 'B' check (min_material_grade in ('A', 'B', 'C')),
  min_material_rsl        integer not null default 1 check (min_material_rsl >= 0),
  hours_per_unit          numeric(8, 4) not null default 0.01 check (hours_per_unit > 0),
  production_value_per_unit numeric(15, 2) not null default 0 check (production_value_per_unit >= 0),
  penalty_delay_per_unit  numeric(15, 2) not null default 1500 check (penalty_delay_per_unit >= 0),
  priority                integer not null default 1 check (priority >= 1),
  scheduled_date          date not null default current_date,
  status                  text not null default 'Scheduled'
                            check (status in ('Draft', 'Scheduled', 'InProgress', 'Completed', 'Cancelled')),
  created_at              timestamptz not null default now(),
  updated_at              timestamptz not null default now()
);

create index if not exists idx_work_orders_number on public.work_orders (wo_number);
create index if not exists idx_work_orders_bom_id on public.work_orders (bom_id);
create index if not exists idx_work_orders_wc_id on public.work_orders (work_center_id);
create index if not exists idx_work_orders_status on public.work_orders (status);
create index if not exists idx_work_orders_date on public.work_orders (scheduled_date desc);

alter table public.work_orders enable row level security;

drop policy if exists "work_orders_anon_select" on public.work_orders;
create policy "work_orders_anon_select" on public.work_orders for select to anon using (true);
drop policy if exists "work_orders_auth_select" on public.work_orders;
create policy "work_orders_auth_select" on public.work_orders for select to authenticated using (true);
drop policy if exists "work_orders_auth_insert" on public.work_orders;
create policy "work_orders_auth_insert" on public.work_orders for insert to authenticated with check (true);
drop policy if exists "work_orders_auth_update" on public.work_orders;
create policy "work_orders_auth_update" on public.work_orders for update to authenticated using (true) with check (true);
drop policy if exists "work_orders_auth_delete" on public.work_orders;
create policy "work_orders_auth_delete" on public.work_orders for delete to authenticated using (true);

drop trigger if exists work_orders_updated_at on public.work_orders;
create trigger work_orders_updated_at
  before update on public.work_orders
  for each row execute function public.update_updated_at_column();

-- ============================================================
-- 5. TABLE: work_order_allocations (Lot-to-WorkOrder Traceability)
-- ============================================================
create table if not exists public.work_order_allocations (
  id                 uuid primary key default gen_random_uuid(),
  session_id         uuid not null references public.optimization_sessions (id) on delete cascade,
  work_order_ref_id  uuid references public.work_orders (id) on delete set null,
  wo_number          text not null,
  batch_ref_id       uuid references public.batches (id) on delete set null,
  batch_id           text not null,
  lot_number         text,
  sku_code           text,
  commodity          text not null,
  allocated_qty      integer not null check (allocated_qty > 0),
  planned_output_qty integer not null default 0 check (planned_output_qty >= 0),
  production_value   numeric(18, 2) not null default 0,
  status             text not null default 'Recommended'
                       check (status in ('Recommended', 'Approved', 'Modified', 'Rejected')),
  created_at         timestamptz not null default now()
);

create index if not exists idx_wo_alloc_session_id on public.work_order_allocations (session_id);
create index if not exists idx_wo_alloc_wo_ref_id on public.work_order_allocations (work_order_ref_id);
create index if not exists idx_wo_alloc_batch_ref_id on public.work_order_allocations (batch_ref_id);
create index if not exists idx_wo_alloc_wo_number on public.work_order_allocations (wo_number);

alter table public.work_order_allocations enable row level security;

drop policy if exists "wo_alloc_anon_select" on public.work_order_allocations;
create policy "wo_alloc_anon_select" on public.work_order_allocations for select to anon using (true);
drop policy if exists "wo_alloc_auth_select" on public.work_order_allocations;
create policy "wo_alloc_auth_select" on public.work_order_allocations for select to authenticated using (true);
drop policy if exists "wo_alloc_auth_insert" on public.work_order_allocations;
create policy "wo_alloc_auth_insert" on public.work_order_allocations for insert to authenticated with check (true);
drop policy if exists "wo_alloc_auth_update" on public.work_order_allocations;
create policy "wo_alloc_auth_update" on public.work_order_allocations for update to authenticated using (true) with check (true);
drop policy if exists "wo_alloc_auth_delete" on public.work_order_allocations;
create policy "wo_alloc_auth_delete" on public.work_order_allocations for delete to authenticated using (true);

-- ============================================================
-- 6. SAFE EXTENSIONS ON EXISTING TABLES
-- ============================================================
alter table public.batches
  add column if not exists sector_mode text not null default 'agro_dc',
  add column if not exists sku_code text,
  add column if not exists lot_number text,
  add column if not exists material_type text not null default 'FG',
  add column if not exists qc_status text not null default 'Passed',
  add column if not exists plant_code text not null default 'DC-01',
  add column if not exists warehouse_zone text not null default 'Cold-A';

do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'batches_sector_mode_check' and conrelid = 'public.batches'::regclass) then
    alter table public.batches add constraint batches_sector_mode_check check (sector_mode in ('agro_dc', 'manufacturing_fnb'));
  end if;
  if not exists (select 1 from pg_constraint where conname = 'batches_material_type_check' and conrelid = 'public.batches'::regclass) then
    alter table public.batches add constraint batches_material_type_check check (material_type in ('RAW', 'WIP', 'FG'));
  end if;
  if not exists (select 1 from pg_constraint where conname = 'batches_qc_status_check' and conrelid = 'public.batches'::regclass) then
    alter table public.batches add constraint batches_qc_status_check check (qc_status in ('Passed', 'Hold', 'Quarantine'));
  end if;
end $$;

create index if not exists idx_batches_sector_mode on public.batches (sector_mode);
create index if not exists idx_batches_qc_status on public.batches (qc_status);
create index if not exists idx_batches_sku_code on public.batches (sku_code);

alter table public.customer_orders
  add column if not exists sector_mode text not null default 'agro_dc',
  add column if not exists sku_code text,
  add column if not exists order_type text not null default 'B2B_Sales';

do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'customer_orders_sector_mode_check' and conrelid = 'public.customer_orders'::regclass) then
    alter table public.customer_orders add constraint customer_orders_sector_mode_check check (sector_mode in ('agro_dc', 'manufacturing_fnb'));
  end if;
  if not exists (select 1 from pg_constraint where conname = 'customer_orders_order_type_check' and conrelid = 'public.customer_orders'::regclass) then
    alter table public.customer_orders add constraint customer_orders_order_type_check check (order_type in ('B2B_Sales', 'OEM_Contract', 'Salvage_Processing', 'Internal_Transfer'));
  end if;
  -- Expand channel constraint safely to allow OEM/Distributor Manufacturing channels
  if exists (select 1 from pg_constraint where conname = 'customer_orders_channel_check' and conrelid = 'public.customer_orders'::regclass) then
    alter table public.customer_orders drop constraint customer_orders_channel_check;
  end if;
  alter table public.customer_orders add constraint customer_orders_channel_check
    check (channel in ('Modern Retail', 'Horeca', 'Food Processing', 'Wholesale Market', 'OEM Manufacturing', 'Distributor B2B', 'Internal Plant'));
end $$;

alter table public.optimization_sessions
  add column if not exists sector_mode text not null default 'agro_dc',
  add column if not exists total_production_value numeric(18, 2) not null default 0,
  add column if not exists work_orders_fulfilled_units integer not null default 0,
  add column if not exists qc_blocked_units integer not null default 0;

alter table public.allocation_items
  add column if not exists sku_code text,
  add column if not exists lot_number text;

alter table public.unallocated_batches
  add column if not exists qc_status text not null default 'Passed';

do $$
begin
  if exists (select 1 from pg_constraint where conname = 'unallocated_batches_status_check' and conrelid = 'public.unallocated_batches'::regclass) then
    alter table public.unallocated_batches drop constraint unallocated_batches_status_check;
  end if;
  alter table public.unallocated_batches add constraint unallocated_batches_status_check
    check (status in ('Spoiled Food Loss', 'Safe Carry-Over', 'QC Hold (Blocked)', 'QC Quarantine (Blocked)'));
end $$;

-- ============================================================
-- 7. GRANTS FOR SUPABASE DATA API
-- ============================================================
grant select on public.product_skus, public.bill_of_materials, public.bom_lines, public.work_centers, public.work_orders, public.work_order_allocations to anon;
grant select, insert, update, delete on public.product_skus, public.bill_of_materials, public.bom_lines, public.work_centers, public.work_orders, public.work_order_allocations to authenticated;
