{{ config(severity='warn') }}
select count(*) as n_mismatch from {{ ref('stg_perf') }}
where zb_code is not null and zb_date is distinct from period having count(*) > 0
