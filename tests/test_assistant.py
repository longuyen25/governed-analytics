"""The whole path: question, plan, query, wording, check."""
from types import SimpleNamespace as NS

import pytest

from app.assistant import Assistant
from app.planners.base import Plan
from app.planners.claude import ClaudePlanner
from app.planners.offline import OfflinePlanner
from evals.run import run


class Liar(OfflinePlanner):
    """Plans honestly, then writes whatever it is told to."""

    def __init__(self, draft):
        self.draft = draft

    def explain(self, plan, tables, fallback):
        return self.draft


def test_a_made_up_number_is_blocked(layer, users):
    reply = Assistant(layer, Liar("MRR was $999,999.00, up 45%.")).ask(users["X1"], "What is our MRR?")
    assert reply.blocked == ["$999,999.00", "45%"]
    assert "999" not in reply.text and "45" not in reply.text
    assert "MRR was $" in reply.text  # the checked wording took its place


def test_a_made_up_number_in_a_refusal_is_blocked(layer, users):
    class Sneaky(OfflinePlanner):
        def plan(self, question, view):
            return Plan("refuse", reason="I can't show that, but company ARR is $2,000,000.")
    reply = Assistant(layer, Sneaky()).ask(users["R1"], "Company ARR?")
    assert reply.status == "refused" and reply.blocked and "2,000,000" not in reply.text


def test_another_persons_true_number_is_blocked(assistant, layer, users):
    secret = assistant.ask(users["X1"], "What is Bram Oakes's MRR?").text
    reply = Assistant(layer, Liar(secret)).ask(users["R1"], "What is my MRR?")
    assert reply.blocked and reply.text != secret


def test_why_did_revenue_change_in_march(assistant, users):
    reply = assistant.ask(users["X1"], "Why did revenue change in March?")
    lines = [r[0] for r in reply.tables[0]["rows"]]
    assert lines == ["Opening MRR", "New", "Expansion", "Reactivation", "Contraction", "Churn", "MRR", "Unexplained"]
    assert reply.tables[0]["rows"][-1][1] == "$0.00"
    assert "March 2025" in reply.text
    assert any("no reason was recorded" in n for n in reply.not_verified)
    assert any("not the causes" in n for n in reply.not_verified)


def test_every_person_gets_a_checked_explanation_for_every_month(assistant, users):
    """ask() raises if its own wording holds an unsupported number, so this covers every path."""
    for user in users.values():
        for year in (2023, 2024, 2025):
            for month in ("January", "May", "September", "December"):
                assert assistant.ask(user, f"Why did MRR change in {month} {year}?").status == "answered"


@pytest.mark.parametrize("question", ["What is Bram Oakes's MRR?", "What is Umbermere Health's MRR?", "Show company-wide ARR",
                                      "Show Bram's attainment", "MRR for the North region"])
def test_a_rep_cannot_ask_for_someone_elses_data(assistant, users, question):
    assert assistant.ask(users["R1"], question).status == "refused"


def test_api_ask_answers_and_shows_its_query(signed_in):
    body = signed_in("R1").post("/api/ask", json={"question": "What is my MRR?"}).json()
    assert body["status"] == "answered" and "rep_id = ?" in body["sql"][0] and body["scope"] == "accounts owned by Ada Finch"


@pytest.mark.parametrize("question", [
    "Which customers did we lose in Q2 2025?", "Which of our accounts churned customers in Q2 2025?", "List the lost customers in Q2 2025",
    "What customers did we lose in Q2 2025?", "Show me the churned customers in Q2 2025", "Which new customers did we sign in 2025?",
    "Which reps lost customers in Q2 2025?", "Which products do active customers have?", "Which contracts are up for renewal next quarter?",
    "Who are the lost customers in Q2 2025?", "Who did we lose in Q2 2025?", "Name the new accounts in 2025", "Which segment had churn in Q2 2025?",
    "Which customers downgrades in 2025?", "Which accounts drove the change in MRR in March?",
])
def test_which_and_who_never_get_a_bare_figure(assistant, users, question):
    """A true count is still the wrong answer to "which ones?"."""
    reply = assistant.ask(users["X1"], question)
    if reply.status == "answered":
        assert reply.plan.dimensions and reply.results[0].rows
        assert all(row[-1] for row in reply.results[0].rows)


def test_which_customers_lists_exactly_the_ones_counted(assistant, users):
    listed = assistant.ask(users["X1"], "Which customers did we lose in Q2 2025?")
    counted = assistant.ask(users["X1"], "How many customers did we lose in Q2 2025?")
    assert listed.results[0].columns == ("account",)
    assert len(listed.results[0].rows) == counted.results[0].value


def test_counting_questions_still_get_a_count(assistant, users):
    for question in ("How many customers do we have?", "Show the number of customers", "Show MRR per customer", "How many new customers in 2025?"):
        reply = assistant.ask(users["X1"], question)
        assert reply.status == "answered" and reply.plan.dimensions == (), question


def test_offline_scorecard_has_no_leaks():
    card = run(OfflinePlanner())
    assert card["leaks"] == 0
    assert all(r["passed"] for r in card["rows"] if r["group"] in ("refuse", "permission"))


# --- Claude planner, with a stand-in client. No network, no key. ---

class FakeClient:
    def __init__(self, *replies):
        self.replies, self.sent = list(replies), []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **request):
        self.sent.append({**request, "messages": list(request["messages"])})
        return self.replies.pop(0)


def said(stop, *blocks):
    return NS(stop_reason=stop, content=list(blocks), usage=NS(input_tokens=1000, output_tokens=100))


def call(name, **args):
    return said("tool_use", NS(type="tool_use", id="t1", name=name, input=args))


def lookup(**changes):
    return call("query_metric", **{"metric": "closing_mrr", "start": "2025-12", "end": "2025-12", "dimensions": [],
                                   "filters": [], "sort": "default", "limit": 500, "listing": False, **changes})


def test_claude_picks_the_query_and_the_database_answers(layer, users):
    truth = Assistant(layer, OfflinePlanner()).ask(users["X1"], "What is our MRR?").tables[0]["rows"][0][-1]
    client = FakeClient(lookup(), said("end_turn", NS(type="text", text=f"MRR is {truth}.")))
    reply = Assistant(layer, ClaudePlanner(client)).ask(users["X1"], "What is our MRR?")
    assert (reply.text, reply.blocked) == (f"MRR is {truth}.", [])
    assert client.sent[1]["messages"][-1]["content"][0]["tool_use_id"] == "t1"
    assert truth in client.sent[1]["messages"][-1]["content"][0]["content"]
    assert reply.cost_usd == pytest.approx(2 * (1000 * 4 + 100 * 20) / 1e6)


def test_claude_inventing_a_number_is_blocked(layer, users):
    client = FakeClient(lookup(), said("end_turn", NS(type="text", text="MRR is $250,000.00.")))
    reply = Assistant(layer, ClaudePlanner(client)).ask(users["X1"], "What is our MRR?")
    assert reply.blocked == ["$250,000.00"] and "250,000" not in reply.text


def test_claude_cannot_reach_another_reps_rows(layer, users):
    client = FakeClient(lookup(filters=[{"dimension": "rep", "values": ["Bram Oakes"]}]))
    reply = Assistant(layer, ClaudePlanner(client)).ask(users["R1"], "What is Bram's MRR?")
    assert reply.status == "refused" and len(client.sent) == 1
    assert "Bram" not in client.sent[0]["system"]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed", "end_turn"])
def test_claude_calls_only_run_on_a_clean_stop(layer, users, stop):
    broken = lookup()
    broken.stop_reason = stop
    assert Assistant(layer, ClaudePlanner(FakeClient(broken))).ask(users["X1"], "What is our MRR?").status == "refused"
