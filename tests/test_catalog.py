"""One definition per metric, and no metric SQL anywhere else."""
import re

from app.query import MetricQuery
from tests.conftest import ROOT

AGGREGATE = re.compile(r"\b(sum|count|avg|median)\s*\(\s*(distinct\b|case\b|\*|[a-z_]*(mrr|amount|messages|target))", re.I)


def test_no_metric_sql_outside_the_definitions_file():
    files = [p for p in (ROOT / "app").rglob("*") if p.suffix in (".py", ".js", ".html")] + list((ROOT / "evals").glob("*.py"))
    assert len(files) > 10
    assert [p.name for p in files if AGGREGATE.search(p.read_text())] == []


def test_the_browser_only_asks_for_real_metrics(layer):
    script = (ROOT / "app" / "static" / "app.js").read_text()
    asked = set(re.findall(r'"([a-z_]+_(?:mrr|gap|count|rate|retention|customers)|arr|attainment)"', script))
    assert len(asked) >= 15
    assert asked <= set(layer.catalog.metrics)


def test_every_metric_runs_for_every_person_and_dimension(layer, users):
    for name, metric in layer.catalog.metrics.items():
        start, end = ("2026-01", "2026-03") if metric.looks_ahead else ("2025-10", "2025-12")
        for user in (users["X1"], users["M1"]):
            layer.run(user, MetricQuery(name, start, end))
            for dimension in metric.dimensions:
                assert layer.run(user, MetricQuery(name, start, end, (dimension,))).rows, (name, dimension)


def test_every_dataset_can_be_filtered_by_owner(layer, connection):
    for dataset in layer.catalog.datasets.values():
        columns = {r[0] for r in connection.cursor().execute(f"describe {dataset['table']}").fetchall()}
        assert {"rep_id", "manager_id", "month"} <= columns
