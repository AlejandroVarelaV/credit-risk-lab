select loan_id, episode_seq from {{ ref('int_default_episodes') }} where episode_seq > {{ var('max_episodes_per_loan') }}
