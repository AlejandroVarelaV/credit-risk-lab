{# int_pd_labelled reads the exit reason as the last non-null zero balance code, which is only right if a loan's records stop in its
   zero balance month. Later loss updates on that same monthly row are fine; a later month is not. No identifier is selected. #}
select vintage
from {{ ref('stg_perf') }}
group by vintage, loan_id
having max(period) > min(period) filter (where zb_code is not null)
