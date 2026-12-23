-- ============================================================
-- PANETRA - Decision Intelligence MILP System
-- Migration 001: Initial Distribution Center Schema (7 Tables)
-- ============================================================

create extension if not exists "pgcrypto";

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

-- 1. batches
create table if not exists public.batches (
  id               uuid primary key default gen_random_uuid(),
  batch_id         text not null unique,
  commodity        text not null,
  stock            integer not null check (stock >= 0),
  grade            text not null check (grade in ('A', 'B', 'C')),
  rsl              integer not null check (rsl >= 0),
  unit_cost        numeric(15, 2) not null,
  unit_weight_kg   numeric(10, 4) not null default 1.0,
  unit_volume_m3   numeric(10, 6) not null default 0.002,
  visual_condition text not null check (visual_condition in ('Fresh', 'Medium', 'Mature')),
  inbound_date     date,
  risk_level       text generated always as (
    case
      when rsl <= 2 then 'Critical'
      when rsl <= 4 then 'Warning'
      else 'Safe'
    end
  ) stored,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);

-- 2. customer_orders
create table if not exists public.customer_orders (
  id                       uuid primary key default gen_random_uuid(),
  customer_id              text not null unique,
  name                     text not null,
  commodity                text not null,
  channel                  text not null check (channel in ('Modern Retail', 'Horeca', 'Food Processing', 'Wholesale Market')),
  demand                   integer not null check (demand > 0),
  min_grade                text not null check (min_grade in ('A', 'B', 'C')),
  min_rsl                  integer not null check (min_rsl >= 0),
  price_per_unit           numeric(15, 2) not null,
  anti_rejection_threshold numeric(5, 4) not null default 0.5 check (anti_rejection_threshold >= 0 and anti_rejection_threshold <= 1),
  penalty_unmet            numeric(15, 2) not null default 2000,
  created_at               timestamptz not null default now(),
  updated_at               timestamptz not null default now()
);

-- 3. fleet_constraints
create table if not exists public.fleet_constraints (
  id               uuid primary key default gen_random_uuid(),
  operational_date date not null unique,
  max_weight_kg    numeric(12, 2) not null default 10000,
  max_volume_m3    numeric(10, 3) not null default 25.0,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);

-- 4. optimization_sessions
create table if not exists public.optimization_sessions (
  id                       uuid primary key default gen_random_uuid(),
  solver_status            text not null,
  solve_time_ms            numeric(10, 3) not null,
  total_revenue            numeric(18, 2) not null default 0,
  total_food_loss_cost     numeric(18, 2) not null default 0,
  total_food_loss_units    integer not null default 0,
  total_unmet_demand_cost  numeric(18, 2) not null default 0,
  total_unmet_demand_units integer not null default 0,
  objective_value          numeric(18, 4) not null,
  fefo_revenue             numeric(18, 2),
  fefo_loss_cost           numeric(18, 2),
  fefo_loss_units          integer,
  value_protected          numeric(18, 2),
  efficiency_gain_pct      numeric(8, 4),
  fleet_constraint_id      uuid references public.fleet_constraints (id) on delete set null,
  created_at               timestamptz not null default now()
);

-- 5. allocation_items
create table if not exists public.allocation_items (
  id                 uuid primary key default gen_random_uuid(),
  session_id         uuid not null references public.optimization_sessions (id) on delete cascade,
  batch_ref_id       uuid references public.batches (id) on delete set null,
  batch_id           text not null,
  commodity          text not null,
  batch_grade        text not null check (batch_grade in ('A', 'B', 'C')),
  batch_rsl          integer not null,
  customer_ref_id    uuid references public.customer_orders (id) on delete set null,
  customer_id        text not null,
  customer_name      text not null,
  channel            text not null,
  customer_min_grade text not null check (customer_min_grade in ('A', 'B', 'C')),
  customer_min_rsl   integer not null,
  quantity           integer not null check (quantity > 0),
  unit_price         numeric(15, 2) not null,
  total_price        numeric(18, 2) not null,
  status             text not null default 'Recommended' check (status in ('Recommended', 'Approved', 'Modified', 'Rejected')),
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now()
);

-- 6. unallocated_batches
create table if not exists public.unallocated_batches (
  id              uuid primary key default gen_random_uuid(),
  session_id      uuid not null references public.optimization_sessions (id) on delete cascade,
  batch_ref_id    uuid references public.batches (id) on delete set null,
  batch_id        text not null,
  commodity       text not null,
  remaining_stock integer not null check (remaining_stock >= 0),
  rsl             integer not null,
  grade           text not null check (grade in ('A', 'B', 'C')),
  loss_cost       numeric(15, 2) not null default 0,
  status          text not null check (status in ('Spoiled Food Loss', 'Safe Carry-Over')),
  created_at      timestamptz not null default now()
);

-- 7. unmet_demands
create table if not exists public.unmet_demands (
  id              uuid primary key default gen_random_uuid(),
  session_id      uuid not null references public.optimization_sessions (id) on delete cascade,
  customer_ref_id uuid references public.customer_orders (id) on delete set null,
  customer_id     text not null,
  customer_name   text not null,
  ordered         integer not null check (ordered > 0),
  fulfilled       integer not null check (fulfilled >= 0),
  unmet           integer not null check (unmet >= 0),
  penalty_cost    numeric(15, 2) not null default 0,
  created_at      timestamptz not null default now(),
  constraint unmet_demands_check_unmet check (unmet = ordered - fulfilled)
);
