select m.loan_id, m.obs_date
from {{ ref('mart_pd_panel') }} m
join {{ ref('int_default_episodes') }} e on e.loan_id = m.loan_id
where e.start_idx <= year(m.obs_date) * 12 + month(m.obs_date) - 1
  and (e.end_idx is null or e.end_idx > year(m.obs_date) * 12 + month(m.obs_date) - 1)
