{# Adds the 12-month label and the censoring/exclusion outcome to every candidate row. Label information stops at label_end. #}
{% set label_end_idx = ym_idx(var('label_end')) %}
with f as (select * from {{ ref('int_features_at_t') }}),
ep as (select loan_id, start_idx from {{ ref('int_default_episodes') }} where {{ vintage_filter() }}
       and start_idx <= {{ label_end_idx }}),
last_row as (
  select loan_id, max(period_idx) as last_idx, arg_max(zb_code, period_idx) as last_zb
  from {{ ref('int_loan_months') }} where period_idx <= {{ label_end_idx }} group by loan_id
), n as (
  select f.*, l.last_idx, l.last_zb,
    (select count(*) from ep e where e.loan_id = f.loan_id
       and e.start_idx between f.t_idx + 1 and f.t_idx + {{ var('horizon_months') }}) as n_default_starts
  from f left join last_row l using (loan_id)
)
select *,
  (n_default_starts > 0)::integer as default_12m,
  case when exclusion_reason_t is not null then null
       when n_default_starts > 0 then 'default'
       when last_idx <= t_idx + {{ var('horizon_months') }} and last_zb = '{{ var('prepaid_zb_code') }}' then 'prepaid'
       when last_idx <= t_idx + {{ var('horizon_months') }} and last_zb = '16' then 'censored_code_16'
       when last_idx <= t_idx + {{ var('horizon_months') }} and last_zb = '96' then 'censored_code_96'
       when last_idx < t_idx + {{ var('horizon_months') }} then 'censored_record_stops'
       else 'none' end as exit_12m,
  coalesce(exclusion_reason_t,
    case when n_default_starts > 0 then 'kept'
         when last_idx <= t_idx + {{ var('horizon_months') }} and last_zb = '{{ var('prepaid_zb_code') }}' then 'kept'
         when last_idx <= t_idx + {{ var('horizon_months') }} and last_zb = '16' then 'censored_code_16'
         when last_idx <= t_idx + {{ var('horizon_months') }} and last_zb = '96' then 'censored_code_96'
         when last_idx < t_idx + {{ var('horizon_months') }} then 'censored_record_stops'
         else 'kept' end) as pd_outcome
from n
