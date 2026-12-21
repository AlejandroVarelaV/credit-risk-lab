{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='vintage') }}
{# Grain: loan x reporting date (ecl.report_date and ecl.prior_report_date). Every loan with a record in the reporting month, INCLUDING loans in
   an open default episode (mart_pd_panel leaves those out). Loans with a zero balance code in that month are kept and flagged
   (exclusion_reason_t = terminated_at_t) so that the counts reconcile; the portfolio is the rest. Only information with period <= t is read.
   Scorecard features are those of the Phase 2 panel (int_features_at_t); the ECL inputs are the balance, the current rate and the remaining
   months to legal maturity of the reporting month, the open episode and the last cure month. #}
{% set e = var('ecl') %}
{% set candidates = var('pd')['candidates'] %}
with f as (
  select * from {{ ref('int_features_at_t') }}
  where t_idx in ({{ ym_idx(e['report_date']) }}, {{ ym_idx(e['prior_report_date']) }})
), ep as (select * from {{ ref('int_default_episodes') }} where {{ vintage_filter() }})
select
  f.loan_id, f.vintage, f.obs_date as report_date, f.t_idx, f.exclusion_reason_t,
  {% for c in candidates %}f.{{ c }}, {% endfor %}f.harp_indicator,
  m.upb as ead, m.status, m.remaining_months, m.current_rate, o.orig_rate as orig_rate_check, m.zb_code,
  f.t_idx - f.months_since_first_payment as first_pay_idx,
  (select count(*) from ep x where x.loan_id = f.loan_id and x.start_idx <= f.t_idx and (x.end_idx is null or x.end_idx > f.t_idx)) as n_open_episodes,
  (select max(x.end_idx) from ep x where x.loan_id = f.loan_id and x.end_type = 'cured' and x.end_idx <= f.t_idx) as last_cure_idx
from f
join {{ ref('int_loan_months') }} m on m.loan_id = f.loan_id and m.period_idx = f.t_idx
join {{ ref('stg_orig') }} o on o.loan_id = f.loan_id and {{ vintage_filter('o.vintage') }}
