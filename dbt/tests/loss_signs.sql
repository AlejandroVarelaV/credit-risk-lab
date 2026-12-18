{{ config(severity='warn') }}
{# Recoveries must be <= 0 and expenses >= 0 (Release 47 convention). Exceptions are reported as counts (warn). #}
select
  sum(case when mi_recoveries > 0 then 1 else 0 end) as mi_recoveries_positive,
  sum(case when non_mi_recoveries > 0 then 1 else 0 end) as non_mi_recoveries_positive,
  sum(case when net_sales_proceeds > 0 then 1 else 0 end) as net_sales_proceeds_positive,
  sum(case when total_expenses < 0 or legal_costs < 0 or maintenance_costs < 0 or taxes_insurance < 0 or misc_expenses < 0 then 1 else 0 end) as expenses_negative
from {{ ref('mart_lgd_defaults') }}
having mi_recoveries_positive + non_mi_recoveries_positive + net_sales_proceeds_positive + expenses_negative > 0
