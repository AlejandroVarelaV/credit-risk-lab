{# Values non-empty in the source but NULL after parsing in staging (dates, status number). Any count > 0 fails. Column and count only. #}
select 'perf.period' as col, count(*) as n from {{ raw_perf() }} r where r.period is not null and {{ ym_date('r.period') }} is null having count(*) > 0
union all
select 'perf.zb_date', count(*) from {{ raw_perf() }} r where r.zb_date is not null and {{ ym_date('r.zb_date') }} is null having count(*) > 0
union all
select 'perf.defect_settlement_date', count(*) from {{ raw_perf() }} r where r.defect_settlement_date is not null and {{ ym_date('r.defect_settlement_date') }} is null having count(*) > 0
union all
select 'orig.first_payment_date', count(*) from {{ raw_orig() }} r where r.first_payment_date is not null and {{ ym_date('r.first_payment_date') }} is null having count(*) > 0
