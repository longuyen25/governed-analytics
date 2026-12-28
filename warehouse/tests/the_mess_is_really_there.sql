-- Guards the demo itself: if the generator stopped producing a kind of mess,
-- the cleaning rules above would pass without being exercised.
with counts as (
    select
        count(*) filter (where delivery_number > 1) as duplicates,
        count(*) filter (where is_reversal) as reversals,
        count(*) filter (where is_late_entry) as late_entries,
        count(*) filter (where stated_monthly_total <> monthly_amount) as wrong_totals,
        (select count(*) from {{ ref('clean_contracts') }} where next_start_date <= term_end_date) as overlapping_terms
    from {{ ref('raw_lines') }}
)
select * from counts
where least(duplicates, reversals, late_entries, wrong_totals, overlapping_terms) = 0
