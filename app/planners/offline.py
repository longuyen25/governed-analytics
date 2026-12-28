"""Rule-based planner. No key, no network, same answer every time.

Its one principle: every word of the question must be accounted for. If a word is left
over, it refuses and says which, because answering a slightly different question is worse.
"""
import re
import unicodedata

from app.formatting import MONTHS
from app.planners.base import Plan, View

NOUNS = {
    "rep": "reps?|sellers?", "manager": "managers?", "account": "accounts?|customers?|companies",
    "product": "products?", "region": "regions?", "segment": "segments?", "churn_reason": "recorded reasons?|reasons?",
    "month": "months?|monthly|trend|over time",
}
STOP = set("""a about all an and any are as at be been break broken by can current currently did do does doing down each
end for from get give had has have how i in is it list lose lost many me much my now of on our over please see show sign
signed bill billed tell than that the their there these this to today total us was we were what which who will with you your""".split())
WHY = re.compile(r"\b(why|explain|what (?:drove|caused|changed)|the reasons? for)\b")
CHANGE = re.compile(r"\b(change[ds]?|changing|grow|grew|growth|rise|rose|increased?|decreased?|drop(?:ped)?|declined?|fall|fell|go up|go down|went up|went down|move[ds]?|jump(?:ed)?)\b")
WIDE = re.compile(r"\b(company[- ]?wide|(?:the )?(?:whole |entire )?company|everyone|everybody)\b")
HIGH = re.compile(r"\b(?:top|highest|biggest|largest|best|most|leading)\b(?: (\d+))?")
LOW = re.compile(r"\b(?:bottom|lowest|smallest|worst|least)\b(?: (\d+))?")
# "Which customers did we lose" wants names. The metric's own words can swallow "customers",
# so what is being asked for is read from the untouched question first.
_ANY = "|".join(NOUNS.values())
_FILL = r"(?: of| my| our| the| all| me| us)*"
WHICH = re.compile(rf"\b(?:which|who|whose|whom|list|name){_FILL}(?: \w+){{0,2}}? ({_ANY})\b|\bwhat{_FILL}(?: \w+)? ({_ANY})\b")
SHOW = re.compile(rf"\b(?:show|give|tell|see){_FILL}(?: \w+)? ({_ANY})\b")
LISTER = re.compile(r"\b(?:which|who|whose|whom|list|name)\b")
COUNTING = re.compile(r"\b(?:how many|number of|count|total)\b")
MONTH = "|".join(f"{m.lower()}|{m[:3].lower()}" for m in MONTHS)


def _shift(month: str, n: int) -> str:
    y, m = divmod(int(month[:4]) * 12 + int(month[5:7]) - 1 + n, 12)
    return f"{y}-{m + 1:02d}"


def _number(name: str) -> int:
    return [m[:3].lower() for m in MONTHS].index(name[:3]) + 1


class _Text:
    """The question, with recognised parts removed as they are used."""

    def __init__(self, question: str):
        text = unicodedata.normalize("NFKC", question).lower().replace("\u2019", "'")
        self.left = re.sub(r"\s+", " ", re.sub(r"'s\b|s'(?=\s)", lambda m: "s" if m[0] == "s'" else "", text)).strip()

    def take(self, pattern) -> list[re.Match]:
        found = list(re.finditer(pattern, self.left))
        self.left = re.sub(pattern, " ~ ", self.left)
        return found

    def leftovers(self) -> list[str]:
        return [w for w in re.findall(r"[^\s~?.,!:;()\"']+", self.left) if w not in STOP]


class OfflinePlanner:
    name = "offline"

    def plan(self, question: str, view: View) -> Plan:
        text = _Text(question)
        listing, wanted = self._wants_names(text.left)
        if text.take(WIDE) and not view.sees_everything:
            return self._refuse(f"You can only see {view.scope_label}, so I can't give a company-wide figure.")

        filters = self._names(text, view)
        why, change = bool(text.take(WHY)), bool(text.take(CHANGE))
        metric, clash = self._metric(text, view)
        if clash:
            return self._refuse("I can only answer about one metric at a time.")
        if metric is None:
            return self._refuse("I couldn't match that to a metric I have a definition for.")
        if (why or change) and metric != "closing_mrr":
            return self._refuse("I can only explain changes in MRR.")

        periods = self._periods(text, view.catalog, metric)
        if len(periods) > 1:
            return self._refuse("I can only use one period at a time.")
        high, low = text.take(HIGH), text.take(LOW)
        text.take(r"\b(?:my|our) (?:whole |entire )?team\b")
        dimensions, singular = [], False
        for dimension, nouns in NOUNS.items():
            found = text.take(rf"\b(?:{nouns})\b")
            # "the South region" names a filter, it does not ask for a breakdown.
            if found and dimension not in filters:
                dimensions.append(dimension)
                singular = singular or not found[0][0].endswith("s")

        if wanted and wanted not in dimensions:
            if wanted in filters:
                return self._refuse("You named one already, so I'm not sure which others you want listed.")
            dimensions.append(wanted)
        if listing and not dimensions:
            return self._refuse("I can't tell what to list. Name it, such as which reps or which accounts.")

        unknown = text.leftovers()
        if unknown:
            words = ", ".join(f"'{w}'" for w in unknown[:4])
            return self._refuse(f"I don't recognise {words}. It is either a name that isn't in the data you can see, "
                                "or wording I don't understand, and I would rather not guess.")

        assumption = ""
        if periods:
            start, end = periods[0]
        elif view.catalog.metrics[metric].looks_ahead:
            now = view.catalog.data_through
            start, end = _shift(now, 1), _shift(now, 3)
            assumption = "No period was given, so this covers the next three months."
        else:
            start = end = view.catalog.data_through
            assumption = "No period was given, so this uses the latest month."

        if why or change:
            if dimensions or high or low:
                return self._refuse("I can explain a change in MRR, but not ranked or split at the same time.")
            return Plan("explain_change", "closing_mrr", start, end, filters=filters, assumption=assumption)

        if "churn_reason" in dimensions:
            filters["movement"] = ("Churn",)
        sort, limit = "default", 500
        if high or low:
            if not dimensions:
                return self._refuse("Tell me what to rank, such as reps or accounts.")
            asked = next((m[1] for m in (*high, *low) if m[1]), None)
            sort = "highest" if high else "lowest"
            limit = min(max(int(asked), 1), 50) if asked else 1 if singular else 5
        return Plan("lookup", metric, start, end, tuple(dimensions), filters, sort, limit,
                    listing=bool(wanted) and sort == "default", assumption=assumption)

    def explain(self, plan: Plan, tables: list[dict], fallback: str) -> str:
        return fallback

    # --- parts -------------------------------------------------------------

    @staticmethod
    def _refuse(reason: str) -> Plan:
        return Plan("refuse", reason=reason)

    @staticmethod
    def _wants_names(question: str) -> tuple[bool, str | None]:
        """Whether the question asks for a list, and of what."""
        found = WHICH.search(question)
        if not found and not COUNTING.search(question):
            found = SHOW.search(question)
        noun = next((g for g in found.groups() if g), None) if found else None
        wanted = next((d for d, nouns in NOUNS.items() if noun and re.fullmatch(nouns, noun)), None)
        return bool(LISTER.search(question)), wanted

    @staticmethod
    def _names(text: _Text, view: View) -> dict[str, tuple[str, ...]]:
        spoken: dict[str, set] = {}
        for dimension in ("account", "rep", "manager", "product", "segment", "region"):
            for value in view.visible_values(dimension):
                spoken.setdefault(value.lower(), set()).add((dimension, value))
                if dimension in ("rep", "manager"):
                    spoken.setdefault(value.split()[0].lower(), set()).add((dimension, value))
        filters: dict[str, tuple[str, ...]] = {}
        for name in sorted(spoken, key=len, reverse=True):
            if len(spoken[name]) == 1 and text.take(rf"\b{re.escape(name)}\b"):
                dimension, value = next(iter(spoken[name]))
                filters[dimension] = (*filters.get(dimension, ()), value)
        return filters

    @staticmethod
    def _metric(text: _Text, view: View) -> tuple[str | None, bool]:
        synonyms = {s: m.name for m in view.catalog.metrics.values() for s in m.synonyms}
        found = []
        for s in sorted(synonyms, key=len, reverse=True):
            if text.take(rf"\b{re.escape(s)}\b") and synonyms[s] not in found:
                found.append(synonyms[s])
        if len(found) > 1 and "closing_mrr" in found:  # "revenue lost to churn" is about churn
            found.remove("closing_mrr")
        return (found[0] if found else None), len(found) > 1

    @staticmethod
    def _periods(text: _Text, catalog, metric: str) -> list[tuple[str, str]]:
        now = catalog.data_through
        ahead = catalog.metrics[metric].looks_ahead
        year_now = int(now[:4])
        quarter_start = f"{year_now}-{(int(now[5:7]) - 1) // 3 * 3 + 1:02d}"

        def month(name: str, year: str | None) -> str:
            if year:
                return f"{year}-{_number(name):02d}"
            m = f"{year_now}-{_number(name):02d}"
            if ahead:
                return m if m > now else _shift(m, 12)
            return m if m <= now else _shift(m, -12)

        out = []
        for m in text.take(rf"\b(?:between|from) ({MONTH})\b(?: (\d{{4}}))? (?:and|to|through|until) ({MONTH})\b(?: (\d{{4}}))?"):
            end = month(m[3], m[4])
            start = month(m[1], m[2] or end[:4])
            out.append((start if start <= end or m[2] else _shift(start, -12), end))
        for m in text.take(r"\bnext (\d+) months\b"):
            out.append((_shift(now, 1), _shift(now, int(m[1]))))
        for m in text.take(r"\b(?:last|past) (\d+) months\b"):
            out.append((_shift(now, 1 - int(m[1])), now))
        for m in text.take(r"\b(this|last|next|previous) (month|quarter|year)\b"):
            size = {"month": 1, "quarter": 3, "year": 12}[m[2]]
            first = {"month": now, "quarter": quarter_start, "year": f"{year_now}-01"}[m[2]]
            first = _shift(first, {"this": 0, "next": size}.get(m[1], -size))
            out.append((first, _shift(first, size - 1)))
        for m in text.take(r"\bq([1-4])(?: (?:of )?(\d{4}))?\b"):
            first = f"{m[2] or year_now}-{int(m[1]) * 3 - 2:02d}"
            if not m[2]:
                first = _shift(first, 12) if ahead and first <= now else _shift(first, -12) if not ahead and first > now else first
            out.append((first, _shift(first, 2)))
        for m in text.take(rf"\bsince ({MONTH})\b(?: (\d{{4}}))?"):
            out.append((month(m[1], m[2]), now))
        for m in text.take(rf"\b({MONTH})\b(?: (\d{{4}}))?"):
            out.append((month(m[1], m[2]),) * 2)
        for m in text.take(r"\b((?:19|20)\d\d)\b"):
            out.append((f"{m[1]}-01", f"{m[1]}-12"))
        return out
