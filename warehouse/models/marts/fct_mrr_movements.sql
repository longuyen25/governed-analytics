-- One row per account and month, from its first paying month on, explaining the change in MRR.
with months as (
    select cast(unnest(generate_series(
        date '{{ var("first_month") }}', date '{{ var("as_of") }}', interval 1 month
    )) as date) as month
),

monthly as (
    select account_id, month, sum(mrr) as mrr from {{ ref('fct_mrr') }} group by all
),

first_paid as (
    select account_id, min(month) as first_month from monthly group by all
),

balances as (
    select
        f.account_id,
        m.month,
        m.month = f.first_month as is_first_month,
        coalesce(lag(x.mrr) over w, 0) as opening_mrr,
        coalesce(x.mrr, 0) as closing_mrr
    from first_paid f
    join months m on m.month >= f.first_month
    left join monthly x on x.account_id = f.account_id and x.month = m.month
    window w as (partition by f.account_id order by m.month)
),

reasons as (
    select account_id, date_trunc('month', cancelled_from) as month, max(cancel_reason) as cancel_reason
    from {{ ref('clean_contracts') }}
    where cancelled_from is not null
    group by all
)

select
    b.month,
    b.account_id,
    a.account_name, a.segment, a.region, a.rep_id, a.rep_name, a.manager_id, a.manager_name,
    cast(b.opening_mrr as decimal(18, 2)) as opening_mrr,
    cast(b.closing_mrr - b.opening_mrr as decimal(18, 2)) as mrr_change,
    cast(b.closing_mrr as decimal(18, 2)) as closing_mrr,
    case
        when b.closing_mrr = b.opening_mrr then 'No change'
        when b.is_first_month then 'New'
        when b.opening_mrr = 0 then 'Reactivation'
        when b.closing_mrr = 0 then 'Churn'
        when b.closing_mrr > b.opening_mrr then 'Expansion'
        else 'Contraction'
    end as movement_type,
    case when b.opening_mrr > 0 and b.closing_mrr = 0
        then coalesce(r.cancel_reason, 'Not recorded') end as churn_reason
from balances b
join {{ ref('dim_account') }} a using (account_id)
left join reasons r on r.account_id = b.account_id and r.month = b.month
