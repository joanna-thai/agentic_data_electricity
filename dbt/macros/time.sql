{# Southern-hemisphere meteorological seasons. #}
{% macro au_season(month_expr) -%}
    case
        when {{ month_expr }} in (12, 1, 2) then 'Summer'
        when {{ month_expr }} in (3, 4, 5) then 'Autumn'
        when {{ month_expr }} in (6, 7, 8) then 'Winter'
        else 'Spring'
    end
{%- endmacro %}

{# Australian financial year, labelled by the year it ends: 1 Jul 2025 - 30 Jun 2026 = FY2026. #}
{% macro financial_year(ts_expr) -%}
    (year({{ ts_expr }}) + case when month({{ ts_expr }}) >= 7 then 1 else 0 end)
{%- endmacro %}
