"""Can anyone see rows that are not theirs? Tested at the query layer and over HTTP."""
import pytest

from app.identity import User, make_token
from app.query import MetricQuery, QueryError

NOW = ("2025-12", "2025-12")


def names_by_owner(connection, column, owner):
    rows = connection.cursor().execute(f"select distinct account_name from fct_mrr_movements where {column} = ?", [owner]).fetchall()
    return {r[0] for r in rows}


def test_each_person_sees_exactly_their_accounts(layer, users, connection):
    query = MetricQuery("opening_mrr", "2025-12", "2025-12", ("account",))
    for user in users.values():
        seen = {r[0] for r in layer.run(user, query).rows}
        if user.role == "executive":
            assert len(seen) == 240
        else:
            assert seen == names_by_owner(connection, f"{user.role}_id", user.scope_id), user


def test_no_metric_leaks_another_rep(layer, users):
    """Every metric, by rep, for every rep: the only name that can come back is their own."""
    for user in (u for u in users.values() if u.role == "rep"):
        for name, metric in layer.catalog.metrics.items():
            start, end = metric.months
            rows = layer.run(user, MetricQuery(name, start, end, ("rep",))).rows
            assert {r[0] for r in rows} <= {user.name}, (user, name)


def test_filter_values_never_widen_scope(layer, users):
    for metric in ("closing_mrr", "attainment", "sold_mrr", "renewals_due_mrr"):
        with pytest.raises(QueryError):
            layer.run(users["R1"], MetricQuery(metric, *NOW, filters={"rep": ("Bram Oakes",)}))
        with pytest.raises(QueryError):  # mixing in a permitted name does not help
            layer.run(users["R1"], MetricQuery(metric, *NOW, filters={"rep": ("Ada Finch", "Bram Oakes")}))


def test_hidden_and_missing_names_get_the_same_answer(layer, users):
    def message(name):
        with pytest.raises(QueryError) as e:
            layer.run(users["R1"], MetricQuery("closing_mrr", *NOW, filters={"rep": (name,)}))
        return str(e.value).replace(name, "X")
    assert message("Bram Oakes") == message("Nobody Atall")


def test_unknown_role_or_missing_scope_reads_nothing(layer):
    for user in (User("Z", "Z", "admin", None), User("Z", "Z", "rep", None), User("Z", "Z", "manager", ""), User("Z", "Z", "", "R1")):
        assert layer.run(user, MetricQuery("closing_mrr", *NOW)).value is None
        assert layer.visible_values(user, "account") == []


@pytest.mark.parametrize("change", [
    {"metric": "sum(mrr) from fct_mrr --"}, {"dimensions": ["rep_name; drop table fct_mrr"]}, {"dimensions": ["rep_id"]},
    {"filters": {"1=1 or rep": ["x"]}}, {"filters": {"rep": ["x' or '1'='1"]}}, {"filters": {"rep": []}},
    {"start": "2025-12' or '1'='1"}, {"sort": "value; select 1"}, {"limit": 0}, {"limit": 10**9}, {"filters": {"month": ["2025-12"]}},
])
def test_hostile_queries_are_refused(signed_in, change):
    res = signed_in("R1").post("/api/query", json={"metric": "closing_mrr", "start": "2025-12", "end": "2025-12", **change})
    assert res.status_code in (400, 422)


@pytest.mark.parametrize("extra", [{"role": "executive"}, {"user_id": "X1"}, {"scope": None}, {"scope_id": "R2"}, {"persona": "executive"}])
def test_the_client_cannot_name_its_own_scope(signed_in, extra):
    client = signed_in("R1")
    query = {"metric": "closing_mrr", "start": "2025-12", "end": "2025-12"}
    mine = client.post("/api/query", json=query).json()["rows"]
    assert client.post("/api/query", json={**query, **extra}).status_code == 422
    assert client.post("/api/ask", json={"question": "What is our MRR?", **extra}).status_code == 422
    # Query strings and headers are not read at all.
    text = {k: str(v) for k, v in extra.items()}
    assert client.post("/api/query", json=query, params=text, headers={f"X-{k}": v for k, v in text.items()}).json()["rows"] == mine


def test_forged_sessions_are_refused(client, users):
    good = make_token(users["R1"])
    signature = good.split(".")[1]
    for token in (None, "", "X1", "X1.", f"X1.{signature}", good[:-1] + ("0" if good[-1] != "0" else "1"), f"R1.{'0' * 64}", "X1.\u00e9".encode()):
        client.cookies.clear()
        headers = {"Cookie": b"session=" + (token if isinstance(token, bytes) else token.encode())} if token is not None else {}
        for method, path in (("GET", "/api/me"), ("GET", "/api/catalog"), ("POST", "/api/query"), ("POST", "/api/ask")):
            assert client.request(method, path, headers=headers, json={} if method == "POST" else None).status_code == 401, (token, path)


def test_catalog_never_sends_sql(signed_in):
    body = signed_in("R1").get("/api/catalog").text
    assert "sum(" not in body and "fct_" not in body


def test_warehouse_is_read_only_and_cannot_reach_files(connection):
    for sql in ("delete from fct_mrr", "select * from read_csv('data/raw/accounts.csv')", "copy fct_mrr to 'x.csv'",
                "set enable_external_access = true"):
        with pytest.raises(Exception):
            connection.cursor().execute(sql).fetchall()


def test_partial_totals_are_not_passed_off_as_whole(layer, users):
    with pytest.raises(QueryError, match="incomplete"):
        layer.run(users["R1"], MetricQuery("closing_mrr", *NOW, filters={"manager": ("Imogen Vale",)}))
    with pytest.raises(QueryError, match="rank"):
        layer.run(users["M1"], MetricQuery("attainment", *NOW, ("manager",), sort="highest"))
