-- One row per rep and month.
select
    cast(t.target_month as date) as month,
    r.rep_id,
    r.rep_name,
    m.manager_id,
    m.manager_name,
    m.region,
    cast(t.sold_mrr_target as decimal(18, 2)) as sold_mrr_target
from {{ source('raw', 'targets') }} t
join {{ source('raw', 'reps') }} r using (rep_id)
join {{ source('raw', 'managers') }} m using (manager_id)
