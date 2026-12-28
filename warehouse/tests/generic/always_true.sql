{# Fails for every row where the rule is false or unknown. #}
{% test always_true(model, rule) %}
select * from {{ model }} where not coalesce(({{ rule }}), false)
{% endtest %}
