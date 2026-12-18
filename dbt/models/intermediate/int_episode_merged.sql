{# LGD view of default episodes: episodes of the same loan are merged when the gap between cure and the next default is
   under merge_gap_months. This uses future information (the next default) and is used ONLY for the LGD mart, never for PD.
   Whether this matches EBA/GL/2017/16 is "to verify". #}
with ep as (
  select e.*,
    lag(end_idx) over w as prev_end_idx, lag(end_type) over w as prev_end_type
  from {{ ref('int_default_episodes') }} e
  where {{ vintage_filter() }}
  window w as (partition by loan_id order by episode_seq)
), flagged as (
  select *, case when prev_end_idx is null or prev_end_type <> 'cured'
                      or (start_idx - prev_end_idx) >= {{ var('merge_gap_months') }} then 1 else 0 end as new_group
  from ep
), grp as (
  select *, sum(new_group) over (partition by loan_id order by episode_seq) as episode_id from flagged
)
select loan_id, any_value(vintage) as vintage, episode_id,
  min(start_idx) as start_idx,
  arg_max(end_idx, episode_seq) as end_idx,
  arg_max(end_type, episode_seq) as end_type,
  arg_max(end_zb_code, episode_seq) as end_zb_code,
  count(*) as n_episodes_merged,
  bool_or(modified_in_episode) as modified_in_episode
from grp
group by loan_id, episode_id
