{# candidate loan-quarters (computed here independently from the performance table) = kept + excluded by reason, exactly, per
   vintage; and kept = rows in the mart. Runs once on the complete marts. #}
{% set obs_end_idx = ym_idx(var('obs_end')) %}
with b as (
  select vintage, loan_id, min(period_idx) as f, max(period_idx) as l from {{ ref('stg_perf') }} group by 1, 2
), cand as (
  select b.vintage, count(*) as n_candidates
  from b join (select i as t from range(1990 * 12, 2100 * 12) r(i)
               where (i % 12) + 1 in ({{ var('obs_months') | join(', ') }}) and i <= {{ obs_end_idx }}) q
    on q.t between b.f and least(b.l, {{ obs_end_idx }})
  group by 1
), rec as (
  select vintage, sum(n) as n_reconciled, sum(case when outcome = 'kept' then n else 0 end) as n_kept
  from {{ ref('pd_panel_reconciliation') }} group by 1
), mart as (select vintage, count(*) as n_mart from {{ ref('mart_pd_panel') }} group by 1)
select c.vintage, c.n_candidates, r.n_reconciled, r.n_kept, m.n_mart
from cand c left join rec r using (vintage) left join mart m using (vintage)
where c.n_candidates is distinct from r.n_reconciled or r.n_kept is distinct from m.n_mart
