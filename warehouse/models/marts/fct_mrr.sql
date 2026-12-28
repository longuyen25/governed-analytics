-- Monthly recurring revenue: what is live on the last day of each month.
with months as (
    select cast(unnest(generate_series(
        date '{{ var("first_month") }}', date '{{ var("as_of") }}', interval 1 month
    )) as date) as month
)

select
    m.month,
    l.account_id,
    l.product_name,
    a.account_name, a.segment, a.region, a.rep_id, a.rep_name, a.manager_id, a.manager_name,
    cast(sum(l.monthly_amount) as decimal(18, 2)) as mrr
from {{ ref('clean_lines') }} l
join months m on last_day(m.month) between l.effective_start_date and l.effective_end_date
join {{ ref('dim_account') }} a using (account_id)
group by all
having sum(l.monthly_amount) <> 0
