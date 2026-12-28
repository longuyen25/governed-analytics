-- One row per contract, placed in the month its agreed term ends.
with last_value as (
    -- What the contract was worth on its last live day (or today, if still running).
    select l.contract_id, sum(l.monthly_amount) as mrr
    from {{ ref('clean_lines') }} l
    where least(l.effective_end_date, date '{{ var("as_of") }}')
        between l.effective_start_date and l.effective_end_date
    group by all
)

select
    cast(date_trunc('month', c.term_end_date) as date) as month,
    c.contract_id,
    c.account_id,
    a.account_name, a.segment, a.region, a.rep_id, a.rep_name, a.manager_id, a.manager_name,
    c.term_end_date,
    cast(v.mrr as decimal(18, 2)) as mrr,
    case
        when c.cancelled_from is not null then 'Lost'
        when c.next_start_date <= c.term_end_date + 1 then 'Renewed'
        when c.term_end_date >= date '{{ var("as_of") }}' then 'Upcoming'
        else 'Lost'
    end as outcome
from {{ ref('clean_contracts') }} c
join last_value v using (contract_id)
join {{ ref('dim_account') }} a using (account_id)
