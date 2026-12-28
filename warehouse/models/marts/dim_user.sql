-- Who can sign in, and the scope each person has. The server reads this; the browser never sends it.
select rep_id as user_id, rep_name as user_name, 'rep' as role, rep_id as scope_id from {{ source('raw', 'reps') }}
union all
select manager_id, manager_name, 'manager', manager_id from {{ source('raw', 'managers') }}
union all
select user_id, user_name, 'executive', null from {{ source('raw', 'executives') }}
