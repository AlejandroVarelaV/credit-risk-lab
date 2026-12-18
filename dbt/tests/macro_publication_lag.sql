{# Every macro feature: reference period + publication lag <= observation date (month granularity). Applies to the PD panel
   (UNRATE, HPI, HPI at origination) and to the HPI used for updated LTV at default. #}
with pd as (
  select loan_id, year(obs_date) * 12 + month(obs_date) - 1 as t_idx, unrate_ref_date, hpi_ref_date, hpi_orig_ref_date from {{ ref('mart_pd_panel') }}
), l as (
  select loan_id, year(default_date) * 12 + month(default_date) - 1 as t_idx, null::date as unrate_ref_date, hpi_ref_date, hpi_orig_ref_date
  from {{ ref('mart_lgd_defaults') }}
), a as (select * from pd union all select * from l)
select loan_id, t_idx from a
where (unrate_ref_date is not null and year(unrate_ref_date) * 12 + month(unrate_ref_date) - 1 + {{ var('unrate_pub_lag_months') }} > t_idx)
   or (hpi_ref_date is not null and year(hpi_ref_date) * 12 + month(hpi_ref_date) - 1 + 2 + {{ var('hpi_pub_lag_months') }} > t_idx)
   or (hpi_orig_ref_date is not null and year(hpi_orig_ref_date) * 12 + month(hpi_orig_ref_date) - 1 + 2 + {{ var('hpi_pub_lag_months') }} > t_idx)
