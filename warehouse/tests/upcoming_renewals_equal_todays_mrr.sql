-- Every live contract must come up for renewal once, so open renewals equal today's MRR.
select r.mrr as open_renewals, m.mrr as current_mrr
from (select sum(mrr) as mrr from {{ ref('fct_renewals') }} where outcome = 'Upcoming') r
cross join (select sum(mrr) as mrr from {{ ref('fct_mrr') }} where month = date_trunc('month', date '{{ var("as_of") }}')) m
where r.mrr is distinct from m.mrr
