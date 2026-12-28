-- Splitting a bundle must not create or lose a cent.
select c.line_id, sum(c.monthly_amount) as split_total, any_value(r.monthly_amount) as line_total
from {{ ref('clean_lines') }} c
join {{ ref('raw_lines') }} r on r.line_id = c.line_id and r.delivery_number = 1
group by c.line_id
having sum(c.monthly_amount) <> any_value(r.monthly_amount)
