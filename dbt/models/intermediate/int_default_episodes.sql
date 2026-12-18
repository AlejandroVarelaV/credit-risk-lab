{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='vintage', tags=['persisted']) }}
{# Default episodes (one row per loan x episode). Start: first month with status >= 03, RA, or zero balance code 02/03/09/15.
   End by cure: 3 consecutive months at status 00 (12 if the loan was modified, flag Y, between the start and the cure month);
   the cure date is the last month of the run, so it uses no later information. A missing month breaks a run.
   End by termination: the zero balance month (codes 16 and 96 end the episode as 'censored', they are not default events).
   Passes are generated for episode 1..N+1; a test fails if any loan reaches episode N+1. #}
{% set n = var('max_episodes_per_loan') %}
with m as (select * from {{ ref('int_loan_months') }}),
loan_last as (select loan_id, max(period_idx) as last_idx, max(cum_mod) as max_cum_mod from m group by loan_id)
{% for k in range(1, n + 2) %}
, s{{ k }} as (
  select m.loan_id, min(m.period_idx) as start_idx
  from m
  {% if k > 1 %}join e{{ k - 1 }} p on p.loan_id = m.loan_id and p.end_type = 'cured' and m.period_idx > p.end_idx{% endif %}
  where m.is_trigger
  group by m.loan_id
), b{{ k }} as (
  select s.loan_id, s.start_idx, m0.vintage, m0.cum_mod - m0.mod_y as mod_base,
    case when m0.zb_code is not null and m0.zb_code in {{ sql_list(var('default_zb_codes')) }}
           and not (m0.status in {{ sql_list(var('default_status_codes')) }} or m0.status_num >= {{ var('default_status_min') }})
         then 'zero_balance' when m0.status = 'RA' then 'ra' else 'status' end as start_trigger
  from s{{ k }} s join m m0 on m0.loan_id = s.loan_id and m0.period_idx = s.start_idx
), c{{ k }} as (
  select b.loan_id, min(m.period_idx) as cure_idx
  from b{{ k }} b join m on m.loan_id = b.loan_id and m.period_idx > b.start_idx
  where m.is_current
    and m.run00 >= case when m.cum_mod - b.mod_base > 0 then {{ var('cure_months_modified') }} else {{ var('cure_months') }} end
  group by b.loan_id
), t{{ k }} as (
  select b.loan_id, min(m.period_idx) as term_idx, arg_min(m.zb_code, m.period_idx) as term_zb
  from b{{ k }} b join m on m.loan_id = b.loan_id and m.period_idx >= b.start_idx and m.zb_code is not null
  group by b.loan_id
), e{{ k }} as (
  select b.loan_id, b.vintage, {{ k }} as episode_seq, b.start_idx, b.start_trigger,
    case when t.term_idx is not null and (c.cure_idx is null or t.term_idx <= c.cure_idx) then t.term_idx
         else c.cure_idx end as end_idx,
    case when t.term_idx is not null and (c.cure_idx is null or t.term_idx <= c.cure_idx)
           then (case when t.term_zb in {{ sql_list(var('censor_zb_codes')) }} then 'censored' else 'terminated' end)
         when c.cure_idx is not null then 'cured' else 'open' end as end_type,
    case when t.term_idx is not null and (c.cure_idx is null or t.term_idx <= c.cure_idx) then t.term_zb end as end_zb_code,
    b.mod_base
  from b{{ k }} b left join c{{ k }} c using (loan_id) left join t{{ k }} t using (loan_id)
)
{% endfor %}
select e.loan_id, e.vintage, e.episode_seq, e.start_idx, e.end_idx, e.end_type, e.end_zb_code, e.start_trigger,
  (coalesce(me.cum_mod, ll.max_cum_mod) - e.mod_base) > 0 as modified_in_episode
from (
  {% for k in range(1, n + 2) %}select * from e{{ k }}{{ ' union all ' if not loop.last }}{% endfor %}
) e
join loan_last ll using (loan_id)
left join m me on me.loan_id = e.loan_id and me.period_idx = e.end_idx
