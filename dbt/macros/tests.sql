{# Fails for rows where the column is outside [min_value, max_value]. #}
{% test between(model, column_name, min_value, max_value) %}
select * from {{ model }}
where {{ column_name }} < {{ min_value }} or {{ column_name }} > {{ max_value }}
{% endtest %}

{# Fails if the combination of columns is not unique. #}
{% test unique_combination(model, columns) %}
select {{ columns | join(', ') }}, count(*) as n
from {{ model }}
group by {{ columns | join(', ') }}
having count(*) > 1
{% endtest %}

{# Fails for timestamps not on a 5-minute boundary. #}
{% test on_five_minute_boundary(model, column_name) %}
select * from {{ model }}
where minute({{ column_name }}) % 5 != 0 or second({{ column_name }}) != 0
{% endtest %}
