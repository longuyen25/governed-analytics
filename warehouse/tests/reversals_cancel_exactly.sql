-- We drop a reversed line and its reversal together, which is only safe if they net to zero.
select r.line_id, r.monthly_amount, o.monthly_amount as original_amount
from {{ ref('raw_lines') }} r
join {{ ref('raw_lines') }} o on o.line_id = r.reverses_line_id
where r.is_reversal and r.delivery_number = 1 and o.delivery_number = 1
    and r.monthly_amount + o.monthly_amount <> 0
