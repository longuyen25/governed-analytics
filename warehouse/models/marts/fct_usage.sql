-- Billed text-message receipts, including negative corrections. Never part of MRR.
select
    cast(u.usage_month as date) as month,
    u.usage_id,
    u.account_id,
    a.account_name, a.segment, a.region, a.rep_id, a.rep_name, a.manager_id, a.manager_name,
    cast(u.messages as integer) as messages,
    cast(cast(u.messages as integer) * cast(u.price_per_message as decimal(9, 4)) as decimal(18, 2)) as usage_amount
from {{ source('raw', 'usage_billing') }} u
join {{ ref('dim_account') }} a using (account_id)
