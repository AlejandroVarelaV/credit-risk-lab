{# Shared helpers. All definition parameters come from config/params.yml through --vars. #}

{% macro ym_idx(s) -%}
({{ s[:4] | int }} * 12 + {{ s[5:7] | int }} - 1)
{%- endmacro %}

{% macro idx_to_date(col) -%}
make_date(({{ col }}) // 12, (({{ col }}) % 12) + 1, 1)
{%- endmacro %}

{% macro vintage_filter(col='vintage') -%}
{%- if var('vintage') == 'all' -%} true {%- else -%} {{ col }} = {{ var('vintage') | int }} {%- endif -%}
{%- endmacro %}

{% macro raw_orig() -%}
read_parquet('{{ var("data_dir") }}/parquet/orig/*/data.parquet', hive_partitioning = true)
{%- endmacro %}

{% macro raw_perf() -%}
read_parquet('{{ var("data_dir") }}/parquet/perf/*/data.parquet', hive_partitioning = true)
{%- endmacro %}

{% macro raw_macro() -%}
read_parquet('{{ var("data_dir") }}/macro/macro.parquet')
{%- endmacro %}

{% macro sql_list(items) -%}
({% for i in items %}'{{ i }}'{{ ',' if not loop.last }}{% endfor %})
{%- endmacro %}

{# yyyymm text -> first day of month, NULL if not parseable #}
{% macro ym_date(col) -%}
try_strptime({{ col }} || '01', '%Y%m%d')::date
{%- endmacro %}

{#
  Attach house price index columns. `rel` must expose t_idx (month index of the observation), orig_idx (month index of the
  origination proxy) and state. Reference quarter = min(t quarter - lag, latest quarter published at t) so the publication lag
  is respected for any month, and the origination-quarter index is capped at that reference quarter (it may not yet be published).
#}
{% macro attach_hpi(rel) -%}
(
with r as (
  select *,
    (t_idx // 3) - {{ var('hpi_lag_quarters') }} as q_lagged,
    (t_idx - {{ var('hpi_pub_lag_months') }} - 2) // 3 as q_published
  from {{ rel }}
), r2 as (
  select *, least(q_lagged, q_published) as hpi_ref_q, least(orig_idx // 3, least(q_lagged, q_published)) as hpi_orig_q,
    case when state || '{{ var("macro")["state_hpi_suffix"] }}' in (select distinct series_id from {{ ref('stg_macro') }})
         then state || '{{ var("macro")["state_hpi_suffix"] }}' else '{{ var("macro")["national_hpi"] }}' end as hpi_series
  from r
)
select r2.*,
  r2.hpi_series = '{{ var("macro")["national_hpi"] }}' as hpi_fallback_national,
  h.value as hpi_t, h4.value as hpi_t_minus_4q, ho.value as hpi_orig,
  h.value / nullif(h4.value, 0) - 1 as hpi_12m_change,
  make_date(r2.hpi_ref_q // 4, (r2.hpi_ref_q % 4) * 3 + 1, 1) as hpi_ref_date,
  make_date(r2.hpi_orig_q // 4, (r2.hpi_orig_q % 4) * 3 + 1, 1) as hpi_orig_ref_date
from r2
left join {{ ref('stg_macro') }} h on h.series_id = r2.hpi_series and h.ref_q = r2.hpi_ref_q
left join {{ ref('stg_macro') }} h4 on h4.series_id = r2.hpi_series and h4.ref_q = r2.hpi_ref_q - 4
left join {{ ref('stg_macro') }} ho on ho.series_id = r2.hpi_series and ho.ref_q = r2.hpi_orig_q
)
{%- endmacro %}
