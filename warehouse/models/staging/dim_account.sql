-- One row per account with its current owner. Owner columns drive row permissions.
select
    a.account_id,
    a.account_name,
    a.segment,
    m.region,
    r.rep_id,
    r.rep_name,
    m.manager_id,
    m.manager_name
from {{ source('raw', 'accounts') }} a
join {{ source('raw', 'reps') }} r using (rep_id)
join {{ source('raw', 'managers') }} m using (manager_id)
