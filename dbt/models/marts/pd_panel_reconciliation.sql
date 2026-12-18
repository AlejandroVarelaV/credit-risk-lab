{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='vintage') }}
{# candidate loan-quarters = kept + excluded by reason, per vintage. Candidates with a record come from int_pd_labelled;
   candidates without a record (gaps) from int_pd_no_record. #}
select vintage, pd_outcome as outcome, count(*) as n from {{ ref('int_pd_labelled') }} group by 1, 2
union all
select vintage, 'no_record_at_t' as outcome, count(*) as n from {{ ref('int_pd_no_record') }} group by 1
