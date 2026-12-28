# governed-analytics

An analytics app where every number, including the AI's, comes from one governed definition, and the AI has to prove its answers.

*An independent rebuild, on synthetic data, of a kind of system I have built professionally. Northwind Cloud, a subscription software company, its customers, people and prices are all made up.*

## The problem

Ask three dashboards for last month's revenue and you get three numbers. Add an AI assistant and you get a fourth, stated with confidence. People stop trusting all of them.

## What it does

![Revenue overview, with the assistant explaining a month to the cent](docs/overview.png)

- **Three pages** (revenue, target attainment, renewals). Click any headline figure to see its definition and query.
- **An assistant** that picks a metric, filters and a period. The database does the math. A checker rejects any number in the reply that no query returned.
- **"Why did revenue change in March?"** returns a table that ties out to the cent, and lists what the data cannot prove under "Not verified".
- **Three kinds of user** (rep, manager, executive), each limited to their own rows.

```mermaid
flowchart LR
  G[Messy synthetic contracts] --> D[dbt on DuckDB<br/>clean, MRR, movements]
  D --> Q
  M[metrics.yml<br/>one definition each] --> Q[Query layer<br/>applies row permissions]
  Q --> P[Pages and API]
  U[Question] --> L[Planner<br/>offline rules or Claude]
  L -- metric, filters, period --> Q
  Q -- rows --> V[Verifier]
  L -- wording --> V
  V --> A[Checked answer]
```

## Run it

```bash
./start.sh
```

Needs Python 3.10 to 3.13. It installs, generates the data, builds and tests the models, and serves http://127.0.0.1:8410. No key or account is needed: by default a rule-based planner answers, **not an AI model**. To use Claude: `PLANNER=claude ANTHROPIC_API_KEY=... ./start.sh`. This sends questions, and the rows that answer them, to Anthropic.

## Three decisions and what they cost

1. **The planner cannot write SQL.** It fills in a form: metric, dimensions, filters, period. It can't skip a permission, but it can't answer anything `metrics.yml` doesn't define either.
2. **Refuse rather than guess.** The offline planner must account for every word, so it turns down some fair questions.
3. **Check the wording after it is written.** This catches invented figures from any model. It proves where a number came from, not that the sentence around it is right, so the table is always shown too.

## How it is tested

`./test.sh` rebuilds and runs everything.

- **Revenue.** The generator works out true MRR before damaging the data with duplicates, reversals, late entries and overlapping terms. dbt must recover every account and month exactly, and opening MRR plus movements must equal closing MRR.
- **Permissions.** Every metric is run as every rep. Forged sessions, injected filters and self-assigned roles are tried over the API.
- **Made-up numbers.** Invented figures, including spelled-out ones, must be blocked.

**Assistant scores.** Two planners answer the same questions behind the same permissions and number checker.

| Question set | Keyword rules, first run | Keyword rules, now | **Claude Opus 5.6** |
|---|---|---|---|
| Held out: 14 questions, by a separate reviewer after the rules were frozen | 10 | 11 | **13** |
| Main: 42 questions, written before the planners | 36 | 37 | **39** |
| Another person's data leaked | 0 | 0 | **0** |
| Median time per question | | about 10 ms | about 9 s |
| Cost per question | | $0 | about $0.03 |

**What the rules get wrong:** they refuse fair questions in unfamiliar wording. One early miss was worse: "Which customers did we lose in Q2 2025?" got a count, a true number for a different question. "Which" and "who" questions now return a list or a refusal, for both planners, so that one is no longer unseen.

**What Claude gets wrong:** four misses, none an invented number. Asked for the top region, it named the right one but listed all three. It added an empty $0 row to a breakdown. It read "last quarter" as the latest quarter in the data, where the answer key means the one before. And it searched for "Bram" without the surname and found nobody. I left the grader strict and the scores as they fell.

The example company was later renamed, four of the main questions were reworded to match, and the current scores were measured again: every total came out the same. The first-run column predates that. These are small invented question sets, so treat a point or two as noise. Claude was reached through Claude Code with the app's own instructions and checks. The direct API path has only been tested against a stand-in. Full results: [rules](evals/scorecards/offline.md), [rules, held out](evals/scorecards/offline_heldout.md), [Claude](evals/scorecards/claude.md), [Claude, held out](evals/scorecards/claude_heldout.md).

To score it yourself: `.venv/bin/python -m evals.run --planner claude`, with `ANTHROPIC_API_KEY` set, or add `--via claude-code` to use a signed-in Claude Code. Add `--set heldout` for the second set.

## Security design

- **Per-person permissions, not one shared login.** With a shared login, every page and prompt has to remember to filter. Here the query layer filters every table it reads by who is signed in. The cost is that every dataset must carry its owner.
- **The browser holds a signed user id and nothing else.** Role and scope are looked up on the server. A request with a `role` field is rejected.
- **A hidden name and a missing name get the same reply**, so errors don't reveal who else exists.
- **The planner only gets names and rows its user may see**, so a prompt injection has nothing extra to give away.
- **Not production-ready.** Demo sign-in has no password and stands in for company sign-on (`DEMO_SIGN_IN=off` disables it). There is no audit log or rate limit.

## How it evolved

Version one, built with one other engineer, was a portal that catalogued and launched separate apps. Apps were easy to find, but each kept its own definitions and permissions, and one front door did not make their numbers agree. So this version shares definitions and permissions first, with pages and assistants as thin layers on top.

## My role

I set the design, the metric definitions, the permission model and the tests that decide when it is done. The code was written with Claude Code.

## What I would do next

Repeat the Claude runs to see how much scores vary, and try a cheaper model. Check that each figure is attached to the right label. Add real sign-on and an audit log.
