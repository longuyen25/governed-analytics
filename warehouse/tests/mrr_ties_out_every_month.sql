-- Opening MRR + movements = closing MRR, to the cent, for every month.
-- Opening and closing come from fct_mrr. Movements come from fct_mrr_movements.
with months as (
    select cast(unnest(generate_series(
        date '{{ var("first_month") }}', date '{{ var("as_of") }}', interval 1 month
    )) as date) as month
),

closing as (select month, sum(mrr) as mrr from {{ ref('fct_mrr') }} group by all),

moved as (
    select month, sum(mrr_change) as change
    from {{ ref('fct_mrr_movements') }}
    where movement_type in ('New', 'Expansion', 'Contraction', 'Churn', 'Reactivation')
    group by all
)

select m.month, o.mrr as opening, v.change, c.mrr as closing
from months m
left join closing c on c.month = m.month
left join closing o on o.month = m.month - interval 1 month
left join moved v on v.month = m.month
where coalesce(o.mrr, 0) + coalesce(v.change, 0) <> coalesce(c.mrr, 0)
    or c.mrr is null
