"""What every planner must do: turn a question into a Plan, then describe results in words.

A planner never sees the database. It gets metric names, meanings, and the names the
current user may see. It cannot return SQL, because a Plan has nowhere to put it.
"""
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol


@dataclass
class Plan:
    kind: str  # lookup | explain_change | refuse
    metric: str = ""
    start: str = ""
    end: str = ""
    dimensions: tuple[str, ...] = ()
    filters: dict[str, tuple[str, ...]] = field(default_factory=dict)
    sort: str = "default"
    limit: int = 500
    listing: bool = False  # asked which ones, so leave out those with nothing to show
    reason: str = ""  # why it refused
    assumption: str = ""  # anything the planner filled in for itself
    memory: Any = None  # private to the planner
    cost_usd: float = 0.0


@dataclass
class View:
    """What a planner is allowed to know about the person asking and the data."""
    catalog: Any
    scope_label: str
    sees_everything: bool
    visible_values: Callable[[str], list[str]]


class PlannerError(RuntimeError):
    """The planner is unavailable. The message is safe to show."""


class Planner(Protocol):
    name: str

    def plan(self, question: str, view: View) -> Plan: ...

    def explain(self, plan: Plan, tables: list[dict], fallback: str) -> str:
        """Describe the results. `fallback` is wording already built from them by code."""
        ...
