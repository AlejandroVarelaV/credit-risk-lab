{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='vintage') }}
{# candidate loan-quarters = kept + excluded by reason, per vintage. Candidates with a record come from int_pd_labelled;
   candidates without a record (gaps) from int_pd_no_record. `loans` counts distinct loans (what the suppression threshold applies to);
   vintage_loans is the distinct loans over all outcomes of the vintage. #}
with r as materialized (
  select vintage, pd_outcome as outcome, loan_id from {{ ref('int_pd_labelled') }}
  union all
  select vintage, 'no_record_at_t' as outcome, loan_id from {{ ref('int_pd_no_record') }}
), v as (select vintage, count(distinct loan_id) as vintage_loans from r group by 1)
select r.vintage, r.outcome, count(*) as n, count(distinct r.loan_id) as loans, any_value(v.vintage_loans) as vintage_loans
from r join v using (vintage) group by 1, 2
