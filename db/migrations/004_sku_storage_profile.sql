-- =============================================================================
-- Migration 004: Custom Cold-Chain Storage Profile Columns on product_skus
-- Allows warehouse admins to register new vegetables/commodities with custom
-- ideal temperature (°C), humidity (RH), zone, ethylene role, and storage tips
-- directly from the PANETRA web dashboard without editing backend code.
-- =============================================================================

alter table public.product_skus
    add column if not exists ideal_zone text,
    add column if not exists min_temp_c numeric(5, 2),
    add column if not exists max_temp_c numeric(5, 2),
    add column if not exists humidity_rh text,
    add column if not exists ethylene_role text,
    add column if not exists storage_tip text,
    add column if not exists shelf_life_note text;

do $$
begin
    if not exists (
        select 1 from pg_constraint where conname = 'product_skus_ethylene_role_check'
    ) then
        alter table public.product_skus
            add constraint product_skus_ethylene_role_check
            check (ethylene_role is null or ethylene_role in ('Producer', 'Sensitive', 'Neutral'));
    end if;

    if not exists (
        select 1 from pg_constraint where conname = 'product_skus_temp_range_check'
    ) then
        alter table public.product_skus
            add constraint product_skus_temp_range_check
            check (min_temp_c is null or max_temp_c is null or min_temp_c <= max_temp_c);
    end if;
end $$;
