{# Loan x quarter-end rows THAT HAVE A RECORD, with every feature known at t, BEFORE any label-based exclusion (this is the model
   the truncation test compares). A quarter-end without a record is not a row here: whether it is a gap or the end of the loan
   is only known from later data, so those are counted at the label stage (int_pd_no_record). Only information with
   period <= t (and macro values published by t) is used. #}
{% set obs_end_idx = ym_idx(var('obs_end')) %}
with m as (select * from {{ ref('int_loan_months') }}),
w as (
  select m.*,
    max(status_rank) over (partition by loan_id order by period_idx range between 11 preceding and current row) as worst_status_12m,
    sum(case when status_rank >= 1 then 1 else 0 end)
      over (partition by loan_id order by period_idx range between 11 preceding and current row) as n_30plus_12m,
    max(case when mod_flag in ('Y', 'P') then 1 else 0 end)
      over (partition by loan_id order by period_idx rows between unbounded preceding and current row) as modified_ever
  from m
), qdates as (
  select i as t_idx from range(1990 * 12, 2100 * 12) r(i)
  where (i % 12) + 1 in ({{ var('obs_months') | join(', ') }}) and i <= {{ obs_end_idx }}
), grid as (
  select m.loan_id, m.period_idx as t_idx from m join qdates q on q.t_idx = m.period_idx
), ep as (select * from {{ ref('int_default_episodes') }} where {{ vintage_filter() }}),
base as (
  select g.loan_id, g.t_idx, o.vintage, ({{ idx_to_date('g.t_idx') }} + interval 1 month - interval 1 day)::date as obs_date,
    g.t_idx - o.first_pay_idx as months_since_first_payment,
    w.upb as current_balance, w.status as current_status, w.zb_code,
    w.worst_status_12m, coalesce(w.n_30plus_12m, 0) as n_30plus_12m,
    coalesce(w.modified_ever, 0) as modified_flag,
    (select count(*) from ep e where e.loan_id = g.loan_id and e.start_idx < g.t_idx) as n_prior_episodes,
    exists (select 1 from ep e where e.loan_id = g.loan_id and e.start_idx <= g.t_idx
            and (e.end_idx is null or e.end_idx > g.t_idx)) as in_open_episode,
    o.fico, o.ltv, o.cltv, o.dti, o.orig_rate, o.orig_term, o.purpose, o.occupancy, o.property_type, o.channel, o.units,
    o.n_borrowers, o.harp_indicator, o.state, o.mi_pct, o.orig_upb, o.orig_value, o.orig_idx
  from grid g
  join {{ ref('stg_orig') }} o on o.loan_id = g.loan_id and {{ vintage_filter('o.vintage') }}
  join w on w.loan_id = g.loan_id and w.period_idx = g.t_idx
), refs as (
  select *, t_idx - {{ var('unrate_lag_months') }} as unrate_ref_idx from base
), hpi as (
  select * from {{ attach_hpi('refs') }}
)
select
  h.loan_id, h.obs_date, h.vintage, h.t_idx, extract(month from h.obs_date) = 12 as is_annual_snapshot,
  case when h.zb_code is not null then 'terminated_at_t'
       when h.in_open_episode then 'in_open_default_episode'
       when h.current_status is null or h.current_status not in {{ sql_list(var('status_eligible')) }} then 'status_not_eligible'
  end as exclusion_reason_t,
  h.months_since_first_payment, h.current_balance, h.current_status, h.worst_status_12m, h.n_30plus_12m,
  (h.n_prior_episodes > 0)::integer as previously_defaulted, h.modified_flag,
  h.fico, h.ltv, h.cltv, h.dti, h.orig_rate, h.orig_term, h.purpose, h.occupancy, h.property_type, h.channel, h.units,
  h.n_borrowers, h.harp_indicator, h.state, h.mi_pct,
  u.value as unrate_lag1, {{ idx_to_date('h.unrate_ref_idx') }} as unrate_ref_date,
  h.hpi_t as hpi_lag1q, h.hpi_12m_change, h.hpi_ref_date, h.hpi_orig_ref_date, h.hpi_series, h.hpi_fallback_national,
  case when h.ltv is not null and h.hpi_orig > 0
       then 100.0 * h.current_balance / (h.orig_value * h.hpi_t / h.hpi_orig) end as updated_ltv,
  h.orig_rate - pm.value as orig_spread, case when pm.value is not null then {{ idx_to_date('pm.ref_idx') }} end as pmms_ref_date
from hpi h
left join {{ ref('stg_pmms_monthly') }} pm on pm.ref_idx = h.orig_idx and h.orig_idx < h.t_idx   {# never a PMMS month at or after the observation month #}
  and pm.series_id = case when h.orig_term <= {{ var('macro')['pmms_short_term_max_months'] }}
                          then '{{ var("macro")["pmms_15y"] }}' else '{{ var("macro")["pmms_30y"] }}' end
left join {{ ref('stg_macro') }} u on u.series_id = '{{ var("macro")["unemployment"] }}' and u.ref_idx = h.unrate_ref_idx
