-- Accounts paying twelve months ago, and what the same accounts pay now.
select
    n.month,
    n.account_id,
    n.account_name, n.segment, n.region, n.rep_id, n.rep_name, n.manager_id, n.manager_name,
    t.closing_mrr as mrr_a_year_ago,
    n.closing_mrr as mrr_now,
    least(t.closing_mrr, n.closing_mrr) as mrr_kept
from {{ ref('fct_mrr_movements') }} n
join {{ ref('fct_mrr_movements') }} t
    on t.account_id = n.account_id and t.month = n.month - interval 12 month
where t.closing_mrr > 0
