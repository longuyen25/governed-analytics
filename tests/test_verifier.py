"""Is a made-up number blocked, however it is written?"""
from decimal import Decimal

import pytest

from app.verifier import month_phrases, unsupported_numbers

FACTS = [(Decimal("188206.54"), "usd"), (Decimal("-1058.15"), "usd"), (0.9061, "percent"), (205, "count"), (Decimal("1430000"), "usd")]
KNOWN = ["top 5", *month_phrases({"2025-03"})]


@pytest.mark.parametrize("text", [
    "MRR was $188,206.54.", "MRR was $188,207", "about $188.2K", "roughly $188 thousand", "Churn was -$1,058.15", "It fell by $1,058.15.",
    "Retention was 90.6%", "90.6 percent", "about 91%", "We have 205 customers.", "$1.43M", "In March 2025 the top 5 held", "Q1 2025", "No figures here.",
])
def test_true_figures_pass(text):
    assert unsupported_numbers(text, FACTS, KNOWN) == []


@pytest.mark.parametrize("text", [
    "MRR was $188,206.55.", "MRR was $190,000", "$188.3K", "$1M", "$2M", "Retention was 92%", "Retention was 0.9061",
    "We have 205% growth", "$205", "188206.54%", "206 customers", "In March 2024", "in 2025", "top 6", "top 50",
    "Revenue doubled", "a dozen accounts", "about twenty", "one hundred and five", "half of churn", "a threefold rise",
    "\uff11\uff12\uff13 accounts", "\u00bd of it", "\u0663\u0664 accounts", "1e6", "$188,206.54 and 7 more", "up 12bps", "\u2167 accounts", "\u4e94 accounts",
])
def test_made_up_figures_are_caught(text):
    assert unsupported_numbers(text, FACTS, KNOWN) != []
