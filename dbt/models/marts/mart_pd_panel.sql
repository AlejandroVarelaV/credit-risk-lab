{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='vintage') }}
{# Grain: loan x quarter-end observation date. Kept rows only; exclusions are counted in pd_panel_reconciliation. #}
select
  loan_id, obs_date, vintage, is_annual_snapshot,
  default_12m, exit_12m,
  ({{ idx_to_date('t_idx + ' ~ var('horizon_months')) }} + interval 1 month - interval 1 day)::date as label_window_end,
  months_since_first_payment, current_balance, current_status, worst_status_12m, n_30plus_12m, previously_defaulted,
  modified_flag,
  fico, ltv, cltv, dti, orig_rate, orig_term, purpose, occupancy, property_type, channel, units, n_borrowers, harp_indicator, state, mi_pct,
  unrate_lag1, unrate_ref_date, hpi_lag1q, hpi_12m_change, hpi_ref_date, hpi_orig_ref_date, hpi_series, hpi_fallback_national,
  updated_ltv, orig_spread, pmms_ref_date
from {{ ref('int_pd_labelled') }}
where pd_outcome = 'kept'
