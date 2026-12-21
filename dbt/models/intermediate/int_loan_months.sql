{# One row per loan-month with default triggers, current-status runs and running modification count. A view: the
   performance table is never stored a second time. Restricted to one vintage when --vars vintage is set. #}
with p as (
  select *,
    try_cast(status as integer) as status_num,
    case when status = 'RA' then {{ var('ra_status_rank') }} else try_cast(status as integer) end as status_rank
  from {{ ref('stg_perf') }}
  where {{ vintage_filter() }}
), f as (
  select *,
    coalesce(status_num >= {{ var('default_status_min') }}
       or status in {{ sql_list(var('default_status_codes')) }}
       or zb_code in {{ sql_list(var('default_zb_codes')) }}, false) as is_trigger,
    coalesce(status = '00', false) as is_current,
    coalesce((mod_flag = 'Y')::integer, 0) as mod_y
  from p
), g as (
  select *,
    period_idx - row_number() over (partition by loan_id, is_current order by period_idx) as run_key
  from f
)
select
  loan_id, vintage, period, period_idx, upb, remaining_months, status, status_num, status_rank, mod_flag, zb_code, zb_date,
  defect_settlement_date, current_rate, is_trigger, is_current, mod_y,
  case when is_current
       then row_number() over (partition by loan_id, is_current, run_key order by period_idx) else 0 end as run00,
  sum(mod_y) over (partition by loan_id order by period_idx rows between unbounded preceding and current row) as cum_mod,
  lag(upb) over (partition by loan_id order by period_idx) as prev_upb,
  mi_recoveries, net_sales_proceeds, non_mi_recoveries, total_expenses, legal_costs, maintenance_costs, taxes_insurance,
  misc_expenses, actual_loss, cum_mod_costs, zb_removal_upb, delinquent_accrued_interest, cramdown_costs
from g
