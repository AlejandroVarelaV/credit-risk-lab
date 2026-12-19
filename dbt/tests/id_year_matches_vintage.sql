{# Loan identifier PYYQnXXXXXXX: YY must equal the file vintage, in origination and performance. The only accepted differences are the counts in
   params id_year_exceptions, and only for loans whose first payment year equals the identifier year. Identifiers are never selected. #}
{% set ex = var('id_year_exceptions', []) %}
with expected as (
  {% for e in ex %}
  select {{ e['vintage'] }} as vintage, {{ e['expected_mismatches'] }} as n{{ ' union all ' if not loop.last }}
  {% else %}
  select cast(null as integer) as vintage, cast(null as integer) as n where false
  {% endfor %}
), loaded as (
  select distinct vintage from {{ ref('stg_orig') }}
), mismatch as (
  select loan_id, vintage, 2000 + try_cast(substr(loan_id, 2, 2) as integer) as id_year, year(first_payment_date) as first_payment_year
  from {{ ref('stg_orig') }}
  where not coalesce(id_year_matches_vintage, false)
), found as (
  select vintage, count(*) as n from mismatch group by vintage
), accepted as (
  select m.loan_id from mismatch m join expected e on e.vintage = m.vintage where m.first_payment_year = m.id_year
)
select 'orig: mismatch count' as broken_rule, l.vintage
from loaded l left join expected e on e.vintage = l.vintage left join found f on f.vintage = l.vintage
where coalesce(f.n, 0) <> coalesce(e.n, 0)
union all
select 'orig: first payment year differs from identifier year', m.vintage
from mismatch m join expected e on e.vintage = m.vintage
where m.first_payment_year is distinct from m.id_year
union all
select 'perf: unaccepted mismatch', p.vintage
from {{ ref('stg_perf') }} p
where try_cast(substr(p.loan_id, 2, 2) as integer) is distinct from p.vintage % 100
  and p.loan_id not in (select loan_id from accepted)
