select
  series_id,
  ref_date,
  value,
  pull_date,
  year(ref_date) * 12 + month(ref_date) - 1 as ref_idx,
  year(ref_date) * 4 + (month(ref_date) - 1) // 3 as ref_q
from {{ raw_macro() }}
