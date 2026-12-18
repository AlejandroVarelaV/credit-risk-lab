{# Real data only: exactly expected_orig_per_vintage origination loans per vintage. #}
{% if var('expected_orig_per_vintage') is none %}
select 1 as n where false
{% else %}
select vintage, count(*) as n from {{ ref('stg_orig') }} group by 1 having count(*) <> {{ var('expected_orig_per_vintage') }}
{% endif %}
