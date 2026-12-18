{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='vintage') }}
{# Grain: one row per default episode (after the 9-month merge). Episodes starting before lgd_start_before, followed through
   data_end. No LGD is computed here. loss_status rules (FINAL, first match wins): defect (zero balance code 96 or settlement date),
   not_applicable (outcome is not liquidated), too_recent, suspect_zero (reported 0 but not supported by complete components that
   recompute to ~0 with non-zero net sales proceeds), true_zero (the other reported zeros), missing_components (reported loss or any
   required component null), observed. MI and non-MI recoveries: NULL counts as 0 in the recompute. Cramdown costs are excluded
   from the recompute (not in the guide's formula). #}
{% set data_end_idx = ym_idx(var('data_end')) %}
{% set req = var('loss_required_components') %}
with e as (
  select * from {{ ref('int_episode_merged') }} where start_idx < {{ ym_idx(var('lgd_start_before')) }}
), m as (select * from {{ ref('int_loan_months') }}),
j as (
  select e.*,
    s.upb as start_upb, s.prev_upb as start_prev_upb, s.current_rate as interest_rate_at_default,
    z.zb_removal_upb, z.mi_recoveries, z.net_sales_proceeds, z.non_mi_recoveries, z.total_expenses, z.legal_costs,
    z.maintenance_costs, z.taxes_insurance, z.misc_expenses, z.delinquent_accrued_interest, z.cramdown_costs,
    z.actual_loss as reported_actual_loss, z.defect_settlement_date,
    coalesce(z.cum_mod_costs, lr.cum_mod_costs) as cum_mod_costs,
    o.state, o.orig_upb, o.orig_value, o.ltv, o.orig_idx,
    case when e.end_type = 'terminated' and e.end_zb_code in {{ sql_list(var('default_zb_codes')) }} then 'liquidated'
         when e.end_type = 'terminated' and e.end_zb_code = '{{ var('prepaid_zb_code') }}' then 'prepaid'
         when e.end_type = 'cured' then 'cured'
         when e.end_type = 'censored' then 'censored'
         else 'unresolved' end as outcome
  from e
  join m s on s.loan_id = e.loan_id and s.period_idx = e.start_idx
  left join m z on z.loan_id = e.loan_id and z.period_idx = e.end_idx and e.end_type in ('terminated', 'censored')
  left join m lr on lr.loan_id = e.loan_id and lr.period_idx = coalesce(e.end_idx, (select max(period_idx) from m x where x.loan_id = e.loan_id))
  join {{ ref('stg_orig') }} o on o.loan_id = e.loan_id and {{ vintage_filter('o.vintage') }}
), k as (
  select *, coalesce(nullif(start_upb, 0), start_prev_upb) as balance_at_default,
    start_idx as t_idx,
    (coalesce(zb_removal_upb, 0) + coalesce(net_sales_proceeds, 0) + coalesce(delinquent_accrued_interest, 0)
       + coalesce(total_expenses, 0) + coalesce(mi_recoveries, 0) + coalesce(non_mi_recoveries, 0)) as recomputed_actual_loss
  from j
), h as (
  select * from {{ attach_hpi('k') }}
)
select
  loan_id, episode_id, vintage, state, n_episodes_merged, modified_in_episode,
  {{ idx_to_date('start_idx') }} as default_date,
  case when end_idx is not null then {{ idx_to_date('end_idx') }} end as resolution_date,
  end_idx - start_idx as months_to_resolution,
  outcome, end_zb_code,
  balance_at_default, interest_rate_at_default,
  zb_removal_upb, mi_recoveries, net_sales_proceeds, non_mi_recoveries, total_expenses, legal_costs, maintenance_costs,
  taxes_insurance, misc_expenses, delinquent_accrued_interest, cramdown_costs,
  reported_actual_loss, recomputed_actual_loss, cum_mod_costs, defect_settlement_date,
  case when ltv is not null and hpi_orig > 0 then 100.0 * balance_at_default / (orig_value * hpi_t / hpi_orig) end as updated_ltv_at_default,
  hpi_ref_date, hpi_orig_ref_date, hpi_series, hpi_fallback_national,
  case
    when end_zb_code = '96' or defect_settlement_date is not null then 'defect'
    when outcome <> 'liquidated' then 'not_applicable'
    when end_idx >= {{ data_end_idx }} - {{ var('too_recent_months') }} + 1 then 'too_recent'
    when reported_actual_loss = 0 and not coalesce({% for c in req %}{{ c }} is not null and {% endfor %}abs(recomputed_actual_loss) <= {{ var('recon_tolerance_usd') }}
         and net_sales_proceeds <> 0, false) then 'suspect_zero'
    when reported_actual_loss = 0 then 'true_zero'
    when reported_actual_loss is null or {% for c in req %}{{ c }} is null{{ ' or ' if not loop.last }}{% endfor %} then 'missing_components'
    else 'observed' end as loss_status,
  (start_idx <= {{ ym_idx(var('covid_month')) }} and (end_idx is null or end_idx > {{ ym_idx(var('covid_month')) }})) as covid_overlap
from h
