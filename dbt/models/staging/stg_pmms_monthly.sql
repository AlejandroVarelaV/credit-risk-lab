{# Monthly mean of the weekly Freddie Mac PMMS rates (FRED MORTGAGE30US, MORTGAGE15US). The origination spread uses the mean over the
   origination month, which is complete long before any observation date of the loan (origination month < first payment month <= t). #}
select series_id, ref_idx, avg(value) as value, count(*) as n_weeks
from {{ ref('stg_macro') }}
where series_id in ('{{ var("macro")["pmms_30y"] }}', '{{ var("macro")["pmms_15y"] }}')
group by series_id, ref_idx
