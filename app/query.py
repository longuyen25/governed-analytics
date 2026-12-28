"""The only door to the data. Builds SQL from metric definitions and applies row permissions.

Callers pass names, never SQL. Names are looked up in the catalog, values are bound as
parameters, and every table is read through secured(), so there is no path to unfiltered rows.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from app.catalog import Catalog, Metric
from app.identity import User

MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_ROWS = 500


class QueryError(ValueError):
    """The request cannot be answered. The message is safe to show."""


@dataclass(frozen=True)
class MetricQuery:
    metric: str
    start: str  # first month, YYYY-MM
    end: str  # last month, YYYY-MM
    dimensions: tuple[str, ...] = ()
    filters: dict[str, tuple[str, ...]] = field(default_factory=dict)
    sort: str = "default"  # default | highest | lowest
    limit: int = MAX_ROWS
    nonzero: bool = False  # keep only the rows that have something to show, for "which customers..."


@dataclass(frozen=True)
class Result:
    query: MetricQuery
    label: str
    unit: str
    columns: tuple[str, ...]
    rows: list[tuple]
    sql: str

    @property
    def value(self):
        """The single number, for a query with no dimensions."""
        return self.rows[0][-1] if self.rows else None


def open_warehouse(path: Path):
    """Read-only, no file or network access, and none of that can be switched back on."""
    return duckdb.connect(str(path), read_only=True, config={"enable_external_access": "false", "lock_configuration": "true"})


class QueryLayer:
    def __init__(self, connection, catalog: Catalog):
        self.connection = connection
        self.catalog = catalog

    # --- permissions -------------------------------------------------------

    def secured(self, dataset: str, user: User) -> tuple[str, list]:
        """The rows of a dataset this user may read. Unknown roles read nothing."""
        table = self.catalog.datasets[dataset]["table"]
        if user.role == "executive":
            return f"(select * from {table})", []
        if user.role == "manager" and user.scope_id:
            return f"(select * from {table} where manager_id = ?)", [user.scope_id]
        if user.role == "rep" and user.scope_id:
            return f"(select * from {table} where rep_id = ?)", [user.scope_id]
        return f"(select * from {table} where false)", []

    # --- public ------------------------------------------------------------

    def run(self, user: User, query: MetricQuery) -> Result:
        metric = self._validate(query)
        self._check_scope(user, query)
        filters = {d: self._resolve(user, metric, d, values) for d, values in query.filters.items()}
        sql, params = self._build(user, metric, query, filters)
        columns = [self.catalog.dimensions[d]["column"] for d in query.dimensions]
        if query.sort == "default":
            order = ", ".join(columns) or "1"
        else:
            order = ", ".join([f"value {'desc' if query.sort == 'highest' else 'asc'} nulls last", *columns])
        # A rate of zero is a real answer. A count or amount of zero means "not this one".
        keep = "" if not query.nonzero else "\nwhere value is not null" if metric.unit == "percent" else "\nwhere value <> 0"
        sql = f"select {', '.join([*columns, 'value'])}\nfrom {sql}{keep}\norder by {order}\nlimit {int(query.limit)}"
        rows = self.connection.cursor().execute(sql, params).fetchall()
        if "month" in query.dimensions:
            i = query.dimensions.index("month")
            rows = [(*r[:i], r[i].strftime("%Y-%m"), *r[i + 1:]) for r in rows]
        return Result(query, metric.label, metric.unit, query.dimensions, rows, sql)

    def visible_values(self, user: User, dimension: str) -> list[str]:
        """Names this user may see. Used to recognise names in questions and to fill filters."""
        column = self.catalog.dimensions[dimension]["column"]
        found: set[str] = set()
        for name, dataset in self.catalog.datasets.items():
            if dimension in dataset["dimensions"]:
                source, params = self.secured(name, user)
                rows = self.connection.cursor().execute(
                    f"select distinct {column} from {source} s where {column} is not null", params).fetchall()
                found.update(r[0] for r in rows)
        return sorted(found)

    # --- building ----------------------------------------------------------

    def _validate(self, q: MetricQuery) -> Metric:
        metric = self.catalog.metrics.get(q.metric)
        if metric is None:
            raise QueryError(f"There is no metric called '{q.metric}'.")
        for d in (*q.dimensions, *q.filters):
            if d not in self.catalog.dimensions:
                raise QueryError(f"There is no dimension called '{d}'.")
            if d not in metric.dimensions:
                label = self.catalog.dimensions[d]["label"].lower()
                raise QueryError(f"{metric.label} is not defined by {label}.")
        if "month" in q.filters:
            raise QueryError("Use the period to choose months.")
        if len(set(q.dimensions)) != len(q.dimensions) or len(q.dimensions) > 3:
            raise QueryError("Use up to three different dimensions.")
        if not (MONTH.match(q.start) and MONTH.match(q.end)) or q.start > q.end:
            raise QueryError("The period must be two months, YYYY-MM, in order.")
        if q.start < metric.months[0] or q.end > metric.months[1]:
            raise QueryError(f"{metric.label} has data from {metric.months[0]} to {metric.months[1]}.")
        if q.sort not in ("default", "highest", "lowest") or not 1 <= q.limit <= MAX_ROWS:
            raise QueryError("Bad sort or limit.")
        return metric

    def _check_scope(self, user: User, q: MetricQuery) -> None:
        """Refuse questions whose honest answer needs rows outside the user's scope.

        The rows are already safe. This stops a partial total being shown as a full one, such
        as a rep's own accounts labelled with their manager's name.
        """
        above = {"rep": ("manager", "region"), "manager": ()}.get(user.role, ())
        if any(d in above for d in (*q.dimensions, *q.filters)):
            raise QueryError("You can only see your own accounts, so a team or region total would be incomplete.")
        own_level = {"rep": ("rep",), "manager": ("manager", "region")}.get(user.role, ())
        if q.sort != "default" and any(d in own_level for d in q.dimensions):
            raise QueryError("You can only see your own results at that level, so there is nothing to rank against.")

    def _leaves(self, metric: Metric) -> list[Metric]:
        if metric.kind == "simple":
            return [metric]
        refs = (*metric.add, *metric.subtract, *metric.numerator, *metric.denominator)
        return [leaf for r in refs for leaf in self._leaves(self.catalog.metrics[r])]

    def _resolve(self, user: User, metric: Metric, dimension: str, values: tuple[str, ...]) -> list[str]:
        """Match filter values to names the user can see.

        A name that exists but is off limits gets the same answer as one that does not
        exist, so the error cannot be used to discover who else is in the data.
        """
        if not values:
            raise QueryError("A filter needs at least one value.")
        column = self.catalog.dimensions[dimension]["column"]
        seen: dict[str, str] = {}
        for dataset in {leaf.dataset for leaf in self._leaves(metric)}:
            source, params = self.secured(dataset, user)
            marks = ", ".join("?" for _ in values)
            rows = self.connection.cursor().execute(
                f"select distinct {column} from {source} s where lower({column}) in ({marks})",
                [*params, *(v.lower() for v in values)]).fetchall()
            seen.update({r[0].lower(): r[0] for r in rows})
        for v in values:
            if v.lower() not in seen:
                label = self.catalog.dimensions[dimension]["label"].lower()
                raise QueryError(f"I can't find {'an' if label[0] in 'aeiou' else 'a'} {label} called '{v}' in the data you can see.")
        return [seen[v.lower()] for v in values]

    def _build(self, user, metric: Metric, q: MetricQuery, filters) -> tuple[str, list]:
        """SQL for one metric with columns (dimensions..., value), as a named subquery."""
        columns = [self.catalog.dimensions[d]["column"] for d in q.dimensions]
        if metric.kind == "simple":
            source, params = self.secured(metric.dataset, user)
            where, bound = [], []
            if metric.time == "sum" or "month" in q.dimensions:
                where.append("month between ? and ?")
                bound += [f"{q.start}-01", f"{q.end}-01"]
            else:
                where.append("month = ?")
                bound.append(f"{q.end if metric.time == 'end' else q.start}-01")
            for d, values in filters.items():
                where.append(f"{self.catalog.dimensions[d]['column']} in ({', '.join('?' for _ in values)})")
                bound += values
            group = f" group by {', '.join(columns)}" if columns else ""
            select = ", ".join([*columns, f"{metric.expression} as value"])
            return f"(select {select} from {source} s where {' and '.join(where)}{group}) {metric.name}", params + bound

        if metric.kind == "ratio":
            top, p1 = self._sum_of(user, [(n, 1) for n in metric.numerator], q, filters, columns)
            bottom, p2 = self._sum_of(user, [(n, 1) for n in metric.denominator], q, filters, columns)
            using = f"full join {bottom} b using ({', '.join(columns)})" if columns else f"cross join {bottom} b"
            select = ", ".join([*columns, "coalesce(a.value, 0) / nullif(b.value, 0) as value"])
            return f"(select {select} from {top} a {using}) {metric.name}", p1 + p2

        parts = [(n, 1) for n in metric.add] + [(n, -1) for n in metric.subtract]
        sql, params = self._sum_of(user, parts, q, filters, columns)
        return f"{sql} {metric.name}", params

    def _sum_of(self, user, parts, q, filters, columns) -> tuple[str, list]:
        pieces, params = [], []
        for name, sign in parts:
            sql, p = self._build(user, self.catalog.metrics[name], q, filters)
            pieces.append(f"select {', '.join([*columns, f'{sign} * value as value'])} from {sql}")
            params += p
        group = f" group by {', '.join(columns)}" if columns else ""
        select = ", ".join([*columns, "sum(value) as value"])
        return f"(select {select} from ({' union all '.join(pieces)}) u{group})", params
