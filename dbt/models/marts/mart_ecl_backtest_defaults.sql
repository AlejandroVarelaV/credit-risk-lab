{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='vintage') }}
{# Backtest of the ECL: default episodes (Phase 3 merge rule) that start in the 12 months after the reporting date. Same outcome and loss_status rules as
   mart_lgd_defaults, which stops at lgd_start_before and is not changed. No LGD is computed here; house price columns are not needed. #}
{% set data_end_idx = ym_idx(var('data_end')) %}
{% set req = var('loss_required_components') %}
{% set t0 = ym_idx(var('ecl')['report_date']) %}
with e as (
  select * from {{ ref('int_episode_merged') }} where start_idx between {{ t0 }} + 1 and {{ t0 }} + {{ var('horizon_months') }}
), m as (select * from {{ ref('int_loan_months') }}),
j as (
  select e.*,
    s.upb as start_upb, s.prev_upb as start_prev_upb, s.current_rate as interest_rate_at_default,
    z.zb_removal_upb, z.mi_recoveries, z.net_sales_proceeds, z.non_mi_recoveries, z.total_expenses, z.delinquent_accrued_interest,
    z.actual_loss as reported_actual_loss, z.defect_settlement_date,
    case when e.end_type = 'terminated' and e.end_zb_code in {{ sql_list(var('default_zb_codes')) }} then 'liquidated'
         when e.end_type = 'terminated' and e.end_zb_code = '{{ var('prepaid_zb_code') }}' then 'prepaid'
         when e.end_type = 'cured' then 'cured'
         when e.end_type = 'censored' then 'censored'
         else 'unresolved' end as outcome
  from e
  join m s on s.loan_id = e.loan_id and s.period_idx = e.start_idx
  left join m z on z.loan_id = e.loan_id and z.period_idx = e.end_idx and e.end_type in ('terminated', 'censored')
), k as (
  select *, coalesce(nullif(start_upb, 0), start_prev_upb) as balance_at_default,
    (coalesce(zb_removal_upb, 0) + coalesce(net_sales_proceeds, 0) + coalesce(delinquent_accrued_interest, 0)
       + coalesce(total_expenses, 0) + coalesce(mi_recoveries, 0) + coalesce(non_mi_recoveries, 0)) as recomputed_actual_loss
  from j
)
select
  loan_id, episode_id, vintage, start_idx, end_idx, outcome, end_zb_code, end_idx - start_idx as months_to_resolution,
  balance_at_default, interest_rate_at_default, zb_removal_upb, mi_recoveries, net_sales_proceeds, non_mi_recoveries, total_expenses,
  case
    when end_zb_code = '96' or defect_settlement_date is not null then 'defect'
    when outcome <> 'liquidated' then 'not_applicable'
    when end_idx >= {{ data_end_idx }} - {{ var('too_recent_months') }} + 1 then 'too_recent'
    when reported_actual_loss = 0 and not coalesce({% for c in req %}{{ c }} is not null and {% endfor %}abs(recomputed_actual_loss) <= {{ var('recon_tolerance_usd') }}
         and net_sales_proceeds <> 0, false) then 'suspect_zero'
    when reported_actual_loss = 0 then 'true_zero'
    when reported_actual_loss is null or {% for c in req %}{{ c }} is null{{ ' or ' if not loop.last }}{% endfor %} then 'missing_components'
    else 'observed' end as loss_status
from k
