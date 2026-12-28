-- One row per contract, with the date it really stopped.
with contracts as (
    select
        contract_id,
        account_id,
        cast(signed_on as date) as signed_on,
        cast(start_date as date) as start_date,
        cast(end_date as date) as term_end_date
    from {{ source('raw', 'contracts') }}
),

cancellations as (
    select
        contract_id,
        cast(cancelled_from as date) as cancelled_from,
        nullif(reason, '') as cancel_reason
    from {{ source('raw', 'cancellations') }}
),

joined as (
    select
        c.*,
        x.cancelled_from,
        x.cancel_reason,
        lead(c.start_date) over (partition by c.account_id order by c.start_date) as next_start_date
    from contracts c
    left join cancellations x using (contract_id)
)

select
    *,
    -- An early renewal overlaps the old term. The newer contract wins from its first day.
    least(
        term_end_date,
        coalesce(cancelled_from - 1, term_end_date),
        coalesce(next_start_date - 1, term_end_date)
    ) as effective_end_date
from joined
