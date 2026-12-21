{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='vintage') }}
{# Grain: one row per loan of mart_ecl_portfolio that is not terminated at a reporting date: its FIRST December snapshot (the first December
   month with a record), with the Phase 2 scorecard features known on that date. It is the reference for the staging rule on a significant
   increase in credit risk. #}
{% set candidates = var('pd')['candidates'] %}
with loans as (select distinct loan_id from {{ ref('mart_ecl_portfolio') }} where exclusion_reason_t is distinct from 'terminated_at_t'),
first_dec as (
  select f.loan_id, min(f.t_idx) as t_idx
  from {{ ref('int_features_at_t') }} f join loans using (loan_id) where f.is_annual_snapshot group by f.loan_id
)
select f.loan_id, f.vintage, f.obs_date as first_dec_date, f.t_idx,
  {% for c in candidates %}f.{{ c }}, {% endfor %}f.harp_indicator
from {{ ref('int_features_at_t') }} f join first_dec d on d.loan_id = f.loan_id and d.t_idx = f.t_idx
where {{ vintage_filter('f.vintage') }}
