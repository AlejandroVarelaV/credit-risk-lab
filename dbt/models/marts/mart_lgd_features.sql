{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='vintage') }}
{# Grain: one row per episode of mart_lgd_defaults. Every column is known in the month the default starts (t). Nothing about how the
   episode ends is read: from mart_lgd_defaults only the identifiers, the start date, the balance, the rate and the updated LTV of
   month t are taken. House prices use the Phase 1 publication lags (macro attach_hpi). An unknown state code stops the build. #}
{% set lgd = var('lgd') %}
{% set power_of_sale = var('macro')['states'] | reject('in', lgd['judicial_states']) | list %}
with d as (
  select loan_id, episode_id, vintage, default_date, balance_at_default, interest_rate_at_default, updated_ltv_at_default,
    year(default_date) * 12 + month(default_date) - 1 as t_idx
  from {{ ref('mart_lgd_defaults') }}
  where {{ vintage_filter() }}
), modified as (
  select d.loan_id, d.episode_id, coalesce(max((m.mod_flag in ('Y', 'P'))::integer), 0) as modified_before_default
  from d left join {{ ref('int_loan_months') }} m on m.loan_id = d.loan_id and m.period_idx < d.t_idx
  group by d.loan_id, d.episode_id
), base as (
  select d.*, o.fico, o.ltv as orig_ltv, o.mi_pct, o.orig_rate, o.orig_term, o.occupancy, o.purpose, o.property_type, o.state, o.orig_idx,
    d.t_idx - o.first_pay_idx as months_since_first_payment, mo.modified_before_default
  from d
  join {{ ref('stg_orig') }} o on o.loan_id = d.loan_id and {{ vintage_filter('o.vintage') }}
  join modified mo on mo.loan_id = d.loan_id and mo.episode_id = d.episode_id
), hpi as (
  select * from {{ attach_hpi('base') }}
), nat as (
  select ref_q, value from {{ ref('stg_macro') }} where series_id = '{{ var("macro")["national_hpi"] }}'
)
select
  h.loan_id, h.episode_id, h.vintage, h.default_date,
  h.balance_at_default as ebal, h.interest_rate_at_default, h.updated_ltv_at_default as updated_ltv,
  h.fico, h.orig_ltv, h.mi_pct, h.orig_rate,
  h.orig_rate - pm.value as orig_spread, case when pm.value is not null then {{ idx_to_date('pm.ref_idx') }} end as pmms_ref_date,
  h.occupancy, h.purpose, h.property_type, h.state, h.months_since_first_payment, h.modified_before_default,
  h.hpi_12m_change as hpi_12m_change_state, n.value / nullif(n4.value, 0) - 1 as hpi_12m_change_national,
  h.hpi_ref_date, h.hpi_orig_ref_date, h.hpi_series, h.hpi_fallback_national,
  case when h.state in {{ sql_list(lgd['judicial_states']) }} then 'judicial'
       when h.state in {{ sql_list(power_of_sale) }} then 'power_of_sale'
       when h.state in {{ sql_list(lgd['unclassified_territories']) }} then 'unclassified'
       else error('unknown state code: not in the foreclosure lists of config/params.yml') end as foreclosure_regime
from hpi h
left join nat n on n.ref_q = h.hpi_ref_q
left join nat n4 on n4.ref_q = h.hpi_ref_q - 4
left join {{ ref('stg_pmms_monthly') }} pm on pm.ref_idx = h.orig_idx and h.orig_idx < h.t_idx
  and pm.series_id = case when h.orig_term <= {{ var('macro')['pmms_short_term_max_months'] }}
                          then '{{ var("macro")["pmms_15y"] }}' else '{{ var("macro")["pmms_30y"] }}' end
