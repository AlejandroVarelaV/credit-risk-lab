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
{# The chain ends as its LAST episode ends, NULL included (still open). The struct keeps the three fields from that one row:
   arg_max on a bare column would skip NULLs and take the end of an earlier cure. #}
select loan_id, vintage, episode_id, start_idx,
  last_episode.end_idx as end_idx, last_episode.end_type as end_type, last_episode.end_zb_code as end_zb_code,
  n_episodes_merged, modified_in_episode
from (
  select loan_id, any_value(vintage) as vintage, episode_id,
    min(start_idx) as start_idx,
    arg_max(struct_pack(end_idx := end_idx, end_type := end_type, end_zb_code := end_zb_code), episode_seq) as last_episode,
    count(*) as n_episodes_merged,
    bool_or(modified_in_episode) as modified_in_episode
  from grp
  group by loan_id, episode_id
)
