{{ config(severity='warn') }}
{# Reported actual loss = 0 but the recomputed loss is more than $1 from 0: reported as a count (warn), not part of the 99% share. #}
select count(*) as n_reported_zero_nonzero_recompute
from {{ ref('mart_lgd_defaults') }}
where outcome = 'liquidated' and reported_actual_loss = 0 and loss_status not in ('defect', 'too_recent')
  and abs(recomputed_actual_loss) > {{ var('recon_tolerance_usd') }}
having count(*) > 0
