select zb_code, count(*) as n from {{ ref('stg_perf') }}
where zb_code is not null and zb_code not in ('01', '02', '03', '09', '15', '16', '96')
group by 1
