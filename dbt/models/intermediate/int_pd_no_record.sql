{# Candidate quarter-ends WITHOUT a record: the loan has records before and after (or up to) the date, within obs_end.
   Needs the loan's last record, i.e. future information, so it is counted at the label stage and is not part of the
   feature model that the truncation test compares. #}
{% set obs_end_idx = ym_idx(var('obs_end')) %}
with m as (select loan_id, vintage, period_idx from {{ ref('int_loan_months') }}),
b as (select loan_id, any_value(vintage) as vintage, min(period_idx) as first_idx, max(period_idx) as last_idx from m group by loan_id),
q as (select i as t_idx from range(1990 * 12, 2100 * 12) r(i)
      where (i % 12) + 1 in ({{ var('obs_months') | join(', ') }}) and i <= {{ obs_end_idx }})
select b.loan_id, b.vintage, q.t_idx, ({{ idx_to_date('q.t_idx') }} + interval 1 month - interval 1 day)::date as obs_date
from b join q on q.t_idx between b.first_idx and least(b.last_idx, {{ obs_end_idx }})
where not exists (select 1 from m where m.loan_id = b.loan_id and m.period_idx = q.t_idx)
