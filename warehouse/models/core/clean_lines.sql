-- Valid contract lines, one row per line and product. Bundles are split into their products.
with valid as (
    select
        l.line_id,
        l.contract_id,
        c.account_id,
        l.product_code,
        l.line_type,
        l.quantity,
        l.monthly_amount,
        l.start_date as effective_start_date,
        c.effective_end_date
    from {{ ref('raw_lines') }} l
    join {{ ref('clean_contracts') }} c using (contract_id)
    where l.delivery_number = 1
        and not l.is_reversal
        and not l.is_reversed
        and l.start_date <= c.effective_end_date
),

split as (
    select
        v.*,
        coalesce(b.component_code, v.product_code) as component_code,
        cast(round(v.monthly_amount * coalesce(cast(b.share_pct as integer), 100) / 100, 2) as decimal(18, 2)) as share_amount,
        row_number() over (
            partition by v.line_id
            order by cast(b.share_pct as integer) desc, b.component_code
        ) as share_rank
    from valid v
    left join {{ source('raw', 'bundle_components') }} b on v.product_code = b.bundle_code
)

select
    s.line_id,
    s.contract_id,
    s.account_id,
    p.product_name,
    s.component_code <> s.product_code as is_from_bundle,
    s.line_type,
    s.quantity,
    -- Rounding cents go to the largest share, so the split always adds back to the line.
    cast(
        s.share_amount
        + case when s.share_rank = 1
            then s.monthly_amount - sum(s.share_amount) over (partition by s.line_id)
            else 0 end
        as decimal(18, 2)
    ) as monthly_amount,
    s.effective_start_date,
    s.effective_end_date
from split s
join {{ source('raw', 'products') }} p on s.component_code = p.product_code
