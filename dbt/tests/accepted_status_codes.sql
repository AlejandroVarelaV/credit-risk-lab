{# An unknown delinquency status fails the build (00..99, RA, XX). #}
select status, count(*) as n from {{ ref('stg_perf') }}
where status is null or not (status ~ '^[0-9]{2}$' or status in ('RA', 'XX'))
group by 1
