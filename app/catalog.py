"""Loads metrics.yml, the only place metrics are defined, and refuses to start if it is inconsistent."""
from dataclasses import dataclass
from pathlib import Path

import yaml

METRICS_FILE = Path(__file__).resolve().parent.parent / "metrics.yml"


@dataclass(frozen=True)
class Metric:
    name: str
    label: str
    description: str
    kind: str
    unit: str
    dataset: str | None
    expression: str | None
    time: str | None
    add: tuple[str, ...]
    subtract: tuple[str, ...]
    numerator: tuple[str, ...]
    denominator: tuple[str, ...]
    synonyms: tuple[str, ...]
    looks_ahead: bool
    dimensions: tuple[str, ...]
    months: tuple[str, str]


class Catalog:
    def __init__(self, path: Path = METRICS_FILE):
        raw = yaml.safe_load(path.read_text())
        self.data_through: str = raw["data_through"]
        self.dimensions: dict[str, dict] = raw["dimensions"]
        self.datasets: dict[str, dict] = raw["datasets"]
        self.metrics: dict[str, Metric] = {}
        self._raw = raw["metrics"]
        for name in self._raw:
            self._load(name)
        seen: dict[str, str] = {}
        for metric in self.metrics.values():
            for s in metric.synonyms:
                if s in seen:
                    raise ValueError(f"Synonym {s!r} is used by both {seen[s]} and {metric.name}")
                seen[s] = metric.name

    def _load(self, name: str, parents: tuple[str, ...] = ()) -> Metric:
        if name in self.metrics:
            return self.metrics[name]
        if name in parents:
            raise ValueError(f"Metric {name} refers to itself")
        if name not in self._raw:
            raise ValueError(f"Unknown metric {name}")
        m = self._raw[name]
        kind = m["kind"]
        if m["unit"] not in ("usd", "count", "percent"):
            raise ValueError(f"{name}: bad unit")
        if kind == "simple":
            if m["time"] not in ("start", "end", "sum"):
                raise ValueError(f"{name}: bad time")
            data = self.datasets[m["dataset"]]
            dims, months = tuple(data["dimensions"]), tuple(data["months"])
        elif kind in ("ratio", "combination"):
            refs = [*m.get("add", []), *m.get("subtract", []), *m.get("numerator", []), *m.get("denominator", [])]
            parts = [self._load(r, (*parents, name)) for r in refs]
            # A combined metric can only be cut by what all of its parts share.
            dims = tuple(d for d in parts[0].dimensions if all(d in p.dimensions for p in parts))
            months = (max(p.months[0] for p in parts), min(p.months[1] for p in parts))
        else:
            raise ValueError(f"{name}: bad kind {kind}")
        metric = Metric(
            name=name, label=m["label"], description=m["description"], kind=kind, unit=m["unit"],
            dataset=m.get("dataset"), expression=m.get("expression"), time=m.get("time"),
            add=tuple(m.get("add", ())), subtract=tuple(m.get("subtract", ())),
            numerator=tuple(m.get("numerator", ())), denominator=tuple(m.get("denominator", ())),
            synonyms=tuple(m.get("synonyms", ())), looks_ahead=m.get("looks_ahead", False),
            dimensions=dims, months=months,
        )
        self.metrics[name] = metric
        return metric

    def is_balance(self, name: str) -> bool:
        """True when the metric is a level at a point in time, not an amount over a period."""
        m = self.metrics[name]
        if m.kind == "simple":
            return m.time == "end"
        return all(self.is_balance(r) for r in (*m.add, *m.subtract, *m.numerator, *m.denominator))

    def public(self) -> dict:
        """What a browser or a planner may see: names and meanings, no SQL."""
        return {
            "data_through": self.data_through,
            "dimensions": {k: v["label"] for k, v in self.dimensions.items()},
            "metrics": {
                m.name: {"label": m.label, "description": m.description, "unit": m.unit,
                         "dimensions": list(m.dimensions), "months": list(m.months)}
                for m in self.metrics.values()
            },
        }
