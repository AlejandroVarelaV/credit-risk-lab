{# Loan identifier PYYQnXXXXXXX: YY must equal the file vintage, in origination and performance. #}
select 'orig' as src, loan_id from {{ ref('stg_orig') }} where not id_year_matches_vintage or id_year_matches_vintage is null
union all
select 'perf', loan_id from {{ ref('stg_perf') }} where try_cast(substr(loan_id, 2, 2) as integer) is distinct from vintage % 100
