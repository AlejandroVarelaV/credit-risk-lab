{# Counts of missing-value codes converted to NULL in staging (aggregates only). #}
{% set mc = var('missing_codes') %}
{% set mt = var('missing_codes_text') %}
{% for f, code in mc.items() %}
select vintage, '{{ f }}' as field, count(*) as n_loans,
  sum(case when {{ f }} = {{ code }} then 1 else 0 end) as n_missing_code from {{ raw_orig() }} group by 1
union all
{% endfor %}
{% for f, code in mt.items() %}
select vintage, '{{ f }}' as field, count(*) as n_loans,
  sum(case when {{ f }} = '{{ code }}' then 1 else 0 end) as n_missing_code from {{ raw_orig() }} group by 1
{{ 'union all' if not loop.last }}
{% endfor %}
