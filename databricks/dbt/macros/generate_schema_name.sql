{# Use the configured schema name as is (STAGING, CORE, MARTS), without the target prefix. #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ (custom_schema_name or target.schema) | trim }}
{%- endmacro %}
