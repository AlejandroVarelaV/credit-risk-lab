{# Share of liquidated episodes whose recomputed actual loss is within $1 of the reported value must be >= 99%.
   Population: liquidated, reported loss non-null and non-zero, excluding defect and too_recent (their loss fields are null).
   Reported zeros are NOT part of this share; they are counted separately in reported_zero_nonzero_recompute. #}
with x as (
  select count(*) as n, sum(case when abs(recomputed_actual_loss - reported_actual_loss) <= {{ var('recon_tolerance_usd') }} then 1 else 0 end) as n_ok
  from {{ ref('mart_lgd_defaults') }}
  where outcome = 'liquidated' and reported_actual_loss is not null and reported_actual_loss <> 0
    and loss_status not in ('defect', 'too_recent')
)
select n, n_ok, n_ok * 1.0 / n as share from x where n > 0 and n_ok * 1.0 / n < {{ var('recon_min_share') }}
