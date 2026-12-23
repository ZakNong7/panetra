-- ============================================================
-- PANETRA - Migration 003: Anti-Redundancy & Integrity Guards
-- Menjamin nol duplikasi baris (lot, komponen BOM, hasil sesi)
-- serta menjaga konsistensi relasi antar tabel.
-- Idempotent (aman dijalankan ulang di Supabase SQL Editor).
-- ============================================================

-- 1. Pastikan nomor lot di batches unik (jika terisi / tidak NULL)
create unique index if not exists uq_batches_lot_number_not_null
  on public.batches (lot_number)
  where lot_number is not null;

-- 2. Pastikan dalam 1 resep BOM tidak ada komponen SKU yang tertulis ganda
do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'uq_bom_lines_bom_component'
      and conrelid = 'public.bom_lines'::regclass
  ) then
    alter table public.bom_lines
      add constraint uq_bom_lines_bom_component unique (bom_id, component_sku_code);
  end if;
end $$;

-- 3. Cegah duplikasi rincian hasil optimasi di dalam 1 session_id yang sama
do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'uq_alloc_items_session_batch_cust'
      and conrelid = 'public.allocation_items'::regclass
  ) then
    alter table public.allocation_items
      add constraint uq_alloc_items_session_batch_cust unique (session_id, batch_id, customer_id);
  end if;

  if not exists (
    select 1 from pg_constraint
    where conname = 'uq_wo_alloc_session_wo_batch'
      and conrelid = 'public.work_order_allocations'::regclass
  ) then
    alter table public.work_order_allocations
      add constraint uq_wo_alloc_session_wo_batch unique (session_id, wo_number, batch_id);
  end if;

  if not exists (
    select 1 from pg_constraint
    where conname = 'uq_unalloc_session_batch'
      and conrelid = 'public.unallocated_batches'::regclass
  ) then
    alter table public.unallocated_batches
      add constraint uq_unalloc_session_batch unique (session_id, batch_id);
  end if;

  if not exists (
    select 1 from pg_constraint
    where conname = 'uq_unmet_session_customer'
      and conrelid = 'public.unmet_demands'::regclass
  ) then
    alter table public.unmet_demands
      add constraint uq_unmet_session_customer unique (session_id, customer_id);
  end if;
end $$;
