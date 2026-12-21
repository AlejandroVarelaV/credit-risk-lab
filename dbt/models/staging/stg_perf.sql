{# Monthly performance: typed, status/zero balance codes normalised, dates parsed. Casts are TRY_ so no value is echoed. #}
select
  loan_id,
  vintage,
  {{ ym_date('period') }} as period,
  year({{ ym_date('period') }}) * 12 + month({{ ym_date('period') }}) - 1 as period_idx,
  upb,
  remaining_months,
  case when status ~ '^[0-9]{1,3}$' then lpad(status, 2, '0') else status end as status,
  mod_flag,
  disaster_flag,
  case when zb_code ~ '^[0-9]{1,2}$' then lpad(zb_code, 2, '0') else zb_code end as zb_code,
  {{ ym_date('zb_date') }} as zb_date,
  {{ ym_date('defect_settlement_date') }} as defect_settlement_date,
  current_rate,
  mi_recoveries, net_sales_proceeds, non_mi_recoveries,
  total_expenses, legal_costs, maintenance_costs, taxes_insurance, misc_expenses,
  actual_loss, cum_mod_costs, zb_removal_upb, delinquent_accrued_interest, cramdown_costs
from {{ raw_perf() }}
