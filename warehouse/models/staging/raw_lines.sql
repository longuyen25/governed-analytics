-- One row per delivered row. Nothing is dropped here, only typed and flagged.
with typed as (
    select
        line_id,
        contract_id,
        upper(trim(product_code)) as product_code,
        line_type,
        cast(quantity as integer) as quantity,
        cast(unit_price as decimal(18, 2)) as unit_price,
        cast(stated_monthly_total as decimal(18, 2)) as stated_monthly_total,
        cast(start_date as date) as start_date,
        cast(end_date as date) as end_date,
        nullif(reverses_line_id, '') as reverses_line_id,
        cast(entered_on as date) as entered_on
    from {{ source('raw', 'contract_lines') }}
)

select
    *,
    -- Recomputed from its parts: the source total is wrong on some rows.
    cast(quantity * unit_price as decimal(18, 2)) as monthly_amount,
    row_number() over (partition by line_id order by entered_on, start_date) as delivery_number,
    line_type = 'reversal' as is_reversal,
    line_id in (select reverses_line_id from typed where reverses_line_id is not null) as is_reversed,
    entered_on > last_day(start_date) as is_late_entry
from typed
