"""Question in, checked answer out: plan, query, describe, verify."""
from dataclasses import dataclass, field

from app.formatting import month_name, period_name, show
from app.identity import User
from app.planners.base import Plan, Planner, View
from app.query import MetricQuery, QueryError, QueryLayer, Result
from app.verifier import month_phrases, unsupported_numbers

MOVEMENTS = ("new_mrr", "expansion_mrr", "reactivation_mrr", "contraction_mrr", "churn_mrr")
TIE_OUT = ("opening_mrr", *MOVEMENTS, "closing_mrr", "tie_out_gap")


@dataclass
class Reply:
    status: str  # answered | refused
    text: str
    scope: str = ""
    definition: str = ""
    tables: list[dict] = field(default_factory=list)
    not_verified: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)  # numbers the verifier threw out
    results: list[Result] = field(default_factory=list)
    plan: Plan | None = None
    cost_usd: float = 0.0


class Assistant:
    def __init__(self, layer: QueryLayer, planner: Planner):
        self.layer = layer
        self.planner = planner

    def ask(self, user: User, question: str) -> Reply:
        view = View(self.layer.catalog, user.scope_label, user.role == "executive",
                    lambda dimension: self.layer.visible_values(user, dimension))
        plan = self.planner.plan(question, view)
        if plan.kind == "refuse":
            # No query ran, so a refusal may hold no figures at all, only the asker's own quoted words.
            quoted = [f"'{w.strip('?.,!')}'" for w in question.lower().split()]
            blocked = unsupported_numbers(plan.reason, [], quoted)
            text = "I can't answer that from the data I have." if blocked else plan.reason
            return Reply("refused", text, user.scope_label, blocked=blocked, plan=plan, cost_usd=plan.cost_usd)
        try:
            build = self._explain_change if plan.kind == "explain_change" else self._lookup
            reply = build(user, plan)
        except QueryError as e:
            return Reply("refused", str(e), user.scope_label, plan=plan, cost_usd=plan.cost_usd)

        safe_text = reply.text
        draft = self.planner.explain(plan, reply.tables, safe_text)
        reply.blocked = self._check(plan, reply, draft)
        reply.text = safe_text if reply.blocked else draft
        # Our own wording gets no free pass.
        leaks = self._check(plan, reply, " ".join([reply.text, *reply.not_verified]))
        if leaks:
            raise AssertionError(f"Built-in wording holds unsupported numbers: {leaks}")
        if plan.assumption:
            reply.text += f" {plan.assumption}"
        reply.scope, reply.plan, reply.cost_usd = user.scope_label, plan, plan.cost_usd
        return reply

    def _check(self, plan: Plan, reply: Reply, text: str) -> list[str]:
        evidence = [(row[-1], r.unit) for r in reply.results for row in r.rows]
        months = {plan.start, plan.end}
        phrases = [period_name(plan.start, plan.end)]
        if (plan.start[5:], plan.end[5:], plan.start[:4]) == ("01", "12", plan.end[:4]):
            phrases += [f"in {plan.end[:4]}", f"for {plan.end[:4]}"]
        for r in reply.results:
            phrases.append(r.label)
            for i, dimension in enumerate(r.columns):
                values = {row[i] for row in r.rows if row[i]}
                if dimension == "month":
                    months |= values
                else:
                    phrases += values
        if plan.sort != "default":
            phrases += [f"top {plan.limit}", f"bottom {plan.limit}"]
        return unsupported_numbers(text, evidence, phrases + month_phrases(months))

    # --- one metric --------------------------------------------------------

    def _lookup(self, user: User, plan: Plan) -> Reply:
        catalog = self.layer.catalog
        result = self.layer.run(user, MetricQuery(plan.metric, plan.start, plan.end, plan.dimensions,
                                                  plan.filters, plan.sort, plan.limit, plan.listing))
        metric = catalog.metrics[plan.metric]
        when = (f"at the end of {month_name(plan.end)}" if catalog.is_balance(plan.metric)
                else f"for {period_name(plan.start, plan.end)}")
        names = ", ".join(v for d, values in plan.filters.items() if d != "movement" for v in values)
        what = f"{metric.label} for {names}" if names else metric.label
        rows = [r for r in result.rows if r[-1] is not None]
        if not rows:
            text = f"There is no {what} data {when}."
        elif not plan.dimensions:
            text = f"{what} was {show(result.value, result.unit)} {when}."
            if metric.looks_ahead:
                text = f"{what}: {show(result.value, result.unit)} {when}."
        else:
            by = " and ".join(catalog.dimensions[d]["label"].lower() for d in plan.dimensions)
            text = f"{what} by {by} {'for ' + period_name(plan.start, plan.end) if 'month' in plan.dimensions else when} is below."
            if plan.sort != "default":
                name = ", ".join(str(v or "None") for v in rows[0][:-1])
                text = f"{name} is {plan.sort}, at {show(rows[0][-1], result.unit)}. {text}"
        table = self._table(f"{what}, {period_name(plan.start, plan.end)}", result)
        return Reply("answered", text, definition=f"{metric.label}: {metric.description}", tables=[table], results=[result])

    def _table(self, title: str, *results: Result) -> dict:
        first = results[0]
        heads = [self.layer.catalog.dimensions[d]["label"] for d in first.columns]
        rows = []
        for r in results:
            for row in r.rows:
                cells = [month_name(v) if d == "month" else (v or "None") for d, v in zip(r.columns, row)]
                rows.append([*cells, show(row[-1], r.unit)])
        return {"title": title, "columns": [*heads, first.label], "rows": rows}

    # --- why did MRR change ------------------------------------------------

    def _explain_change(self, user: User, plan: Plan) -> Reply:
        def run(metric, dimensions=(), filters=None, **kw):
            return self.layer.run(user, MetricQuery(metric, plan.start, plan.end, dimensions,
                                                    {**plan.filters, **(filters or {})}, **kw))

        parts = {name: run(name) for name in TIE_OUT}
        value = {name: r.value or 0 for name, r in parts.items()}
        net = run("net_change_mrr")
        period = period_name(plan.start, plan.end)
        names = ", ".join(v for values in plan.filters.values() for v in values)
        subject = f"MRR for {names}" if names else "MRR"
        change = net.value or 0
        verb = "rose" if change > 0 else "fell" if change < 0 else "did not change"
        amount = f" by {show(abs(change), 'usd')}" if change else ""
        text = (f"{subject} {verb}{amount} in {period}, from {show(value['opening_mrr'], 'usd')} "
                f"to {show(value['closing_mrr'], 'usd')}.")

        moved = [n for n in MOVEMENTS if value[n]]
        if moved:
            biggest = max(moved, key=lambda n: abs(value[n]))
            text += f" The largest movement was {parts[biggest].label} ({show(value[biggest], 'usd')})."

        tables = [{"title": f"Tie-out, {period}", "columns": ["Line", "MRR"],
                   "rows": [[r.label, show(value[n], "usd")] for n, r in parts.items()]}]
        results = [*parts.values(), net]
        for title, sort, sign in (("Largest increases", "highest", 1), ("Largest decreases", "lowest", -1)):
            top = run("net_change_mrr", ("account", "movement"), sort=sort, limit=5)
            top = Result(top.query, top.label, top.unit, top.columns, [r for r in top.rows if (r[-1] or 0) * sign > 0], top.sql)
            if top.rows:
                tables.append(self._table(title, top))
                results.append(top)

        not_verified = []
        if value["tie_out_gap"]:
            not_verified.append(f"{show(value['tie_out_gap'], 'usd')} of the change is not explained by any movement.")
        if value["churn_mrr"]:
            reasons = run("churn_mrr", ("churn_reason",), {"movement": ("Churn",)})
            tables.append(self._table("Churn by recorded reason", reasons))
            results.append(reasons)
            for reason, lost in reasons.rows:
                if reason == "Not recorded":
                    not_verified.append(f"Why {show(lost, 'usd')} of churn happened: no reason was recorded.")
                else:
                    not_verified.append(f"That '{reason}' is the true cause of {show(lost, 'usd')} of churn: "
                                        "it is what was typed in at cancellation.")
        for name, wording in (("new_mrr", "What won the new accounts"), ("expansion_mrr", "Why existing accounts grew"),
                              ("reactivation_mrr", "Why former accounts came back"), ("contraction_mrr", "Why existing accounts shrank")):
            if value[name]:
                not_verified.append(f"{wording}: the data holds the amounts, not the causes.")
        return Reply("answered", text, definition=self.layer.catalog.metrics["closing_mrr"].description,
                     tables=tables, not_verified=not_verified, results=results)
