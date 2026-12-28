"""Do the numbers come out right? The truth file is worked out in Python before the data is
damaged, so it shares no code with the SQL that cleans it."""
import csv
from collections import defaultdict
from decimal import Decimal

from app.query import MetricQuery
from generator import generate
from tests.conftest import ROOT


def truth():
    with (ROOT / "data" / "truth" / "mrr_by_account_month.csv").open() as f:
        return {(r["account_id"], r["month"]): Decimal(r["mrr_cents"]) / 100 for r in csv.DictReader(f)}


def test_every_account_and_month_matches_the_truth(connection):
    rows = connection.cursor().execute(
        "select account_id, cast(month as varchar), sum(mrr) from fct_mrr group by all").fetchall()
    found = {(a, m): v for a, m, v in rows}
    assert len(found) > 3000
    assert found == truth()


def test_metric_layer_matches_the_truth_every_month(layer, users):
    want = defaultdict(Decimal)
    for (_, month), value in truth().items():
        want[month[:7]] += value
    got = dict(layer.run(users["X1"], MetricQuery("closing_mrr", "2023-01", "2025-12", ("month",))).rows)
    assert got == want


def test_tie_out_is_zero_for_everyone_every_month(layer, users):
    for user in users.values():
        rows = layer.run(user, MetricQuery("tie_out_gap", "2023-01", "2025-12", ("month",))).rows
        assert rows and all(gap == 0 for _, gap in rows), user


def test_tie_out_holds_over_longer_periods(layer, users):
    for start, end in (("2023-01", "2025-12"), ("2024-02", "2024-11"), ("2025-07", "2025-09")):
        assert layer.run(users["X1"], MetricQuery("tie_out_gap", start, end)).value == 0


def test_tie_out_metric_can_fail(connection, users):
    """A check that can only ever say zero proves nothing. Remove churn and it must not be zero."""
    from dataclasses import replace

    from app.catalog import Catalog
    from app.query import QueryLayer
    broken = Catalog()
    gap = broken.metrics["tie_out_gap"]
    broken.metrics["tie_out_gap"] = replace(gap, add=tuple(m for m in gap.add if m != "churn_mrr"))
    assert QueryLayer(connection, broken).run(users["X1"], MetricQuery("tie_out_gap", "2025-12", "2025-12")).value != 0


def test_reps_add_up_to_the_company(layer, users):
    for metric in ("closing_mrr", "churn_mrr", "sold_mrr", "target_mrr", "usage_revenue"):
        query = MetricQuery(metric, "2025-01", "2025-12")
        parts = sum(layer.run(u, query).value for u in users.values() if u.role == "rep")
        teams = sum(layer.run(u, query).value for u in users.values() if u.role == "manager")
        assert parts == teams == layer.run(users["X1"], query).value


def test_generator_is_repeatable(tmp_path, monkeypatch):
    monkeypatch.setattr(generate, "DATA", tmp_path)
    generate.main()
    files = sorted((tmp_path / "raw").glob("*.csv"))
    assert len(files) == 11
    for file in files:
        assert file.read_bytes() == (ROOT / "data" / "raw" / file.name).read_bytes(), file.name
