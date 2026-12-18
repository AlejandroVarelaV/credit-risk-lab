select loan_id, obs_date, label_window_end from {{ ref('mart_pd_panel') }}
where obs_date > last_day(make_date({{ var('obs_end')[:4] | int }}, {{ var('obs_end')[5:7] | int }}, 1))
   or label_window_end > last_day(make_date({{ var('label_end')[:4] | int }}, {{ var('label_end')[5:7] | int }}, 1))
