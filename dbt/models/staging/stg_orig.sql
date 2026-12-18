{# Origination fields, missing-value codes converted to NULL (counted in qa_missing_codes). #}
{% set mc = var('missing_codes') %}
{% set mt = var('missing_codes_text') %}
select
  loan_id,
  vintage,
  (try_cast(substr(loan_id, 2, 2) as integer) = vintage % 100) as id_year_matches_vintage,
  {{ ym_date('first_payment_date') }} as first_payment_date,
  year({{ ym_date('first_payment_date') }}) * 12 + month({{ ym_date('first_payment_date') }}) - 1 as first_pay_idx,
  year({{ ym_date('first_payment_date') }}) * 12 + month({{ ym_date('first_payment_date') }}) - 1
     - {{ var('orig_date_lag_months') }} as orig_idx,
  nullif(fico, {{ mc['fico'] }}) as fico,
  nullif(ltv, {{ mc['ltv'] }}) as ltv,
  nullif(cltv, {{ mc['cltv'] }}) as cltv,
  nullif(dti, {{ mc['dti'] }}) as dti,
  nullif(mi_pct, {{ mc['mi_pct'] }}) as mi_pct,
  nullif(units, {{ mc['units'] }}) as units,
  orig_upb,
  orig_rate,
  orig_term,
  nullif(n_borrowers, {{ mc['n_borrowers'] }}) as n_borrowers,
  harp as harp_indicator,
  nullif(purpose, '{{ mt['purpose'] }}') as purpose,
  nullif(occupancy, '{{ mt['occupancy'] }}') as occupancy,
  nullif(property_type, '{{ mt['property_type'] }}') as property_type,
  nullif(channel, '{{ mt['channel'] }}') as channel,
  state,
  orig_upb / nullif(nullif(ltv, {{ mc['ltv'] }}) / 100.0, 0) as orig_value
from {{ raw_orig() }}
