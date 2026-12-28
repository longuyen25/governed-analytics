"""Rejects any number in a reply that no query returned.

It proves where a figure came from. It does not prove that the sentence around the figure
describes it correctly, which is why the query result is always shown beside the text.
"""
import re
import unicodedata
from decimal import Decimal, InvalidOperation

from app.formatting import MONTHS, round_to

NUMBER = re.compile(r"(?P<usd>\$\s?)?(?P<digits>\d[\d,]*(?:\.\d+)?|\.\d+)\s?(?P<scale>thousand|million|billion|bn|[kmb])?(?![a-z])\s?(?P<pct>%|percent\b)?", re.I)
SCALES = {"k": 3, "thousand": 3, "m": 6, "million": 6, "b": 9, "bn": 9, "billion": 9}
WORDS = re.compile(
    r"\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty|thirty|forty|fifty|sixty|seventy"
    r"|eighty|ninety|hundreds?|thousands?|millions?|billions?|dozens?|half|halved|thirds?|quarter of|double[ds]?|triple[ds]?"
    r"|twice|\w+fold)\b", re.I)


def _supported(match: re.Match, evidence: list[tuple[object, str]]) -> bool:
    try:
        shown = Decimal(match["digits"].replace(",", ""))
    except InvalidOperation:
        return False
    places = len(match["digits"].partition(".")[2])
    scale = SCALES.get((match["scale"] or "").lower(), 0)
    for value, unit in evidence:
        if value is None:
            continue
        if match["pct"] and unit != "percent" or match["usd"] and unit != "usd":
            continue
        if unit == "percent" and not match["pct"]:
            continue
        actual = abs(Decimal(str(value))) * (100 if unit == "percent" else 1)
        if round_to(actual.scaleb(-scale), places) != shown:
            continue
        # "$1M" for 1.4 million rounds correctly but misleads, so stay within one percent.
        if actual == 0 or abs(shown.scaleb(scale) - actual) / actual <= Decimal("0.01"):
            return True
    return False


def unsupported_numbers(text: str, evidence: list[tuple[object, str]], known_phrases: list[str]) -> list[str]:
    """Every number in the text that is not in the evidence.

    evidence       (value, unit) pairs returned by queries
    known_phrases  exact non-metric text that may hold digits, such as "March 2025" or "top 5"
    """
    # Numerals that are not plain digits, such as fractions and Roman numeral characters.
    odd = [ch for ch in text if ch.isnumeric() and not ch.isdecimal()]
    text = unicodedata.normalize("NFKC", text)
    for phrase in sorted(filter(None, known_phrases), key=len, reverse=True):
        text = re.sub(rf"(?<![\w$.,]){re.escape(phrase)}(?![\w%]|[.,]\d)", " ; ", text, flags=re.I)
    bad, spans = odd, []
    for m in NUMBER.finditer(text):
        spans.append(m.span())
        if not _supported(m, evidence):
            bad.append(m.group().strip())
    for m in WORDS.finditer(text):
        if not any(a <= m.start() < b for a, b in spans):
            bad.append(m.group())
    # Any digit the pattern above did not cover, such as "12bps".
    for i, ch in enumerate(text):
        if ch.isdecimal() and not any(a <= i < b for a, b in spans):
            bad.append(ch)
    return bad


def month_phrases(months: set[str]) -> list[str]:
    out = []
    for m in months:
        name, year = MONTHS[int(m[5:7]) - 1], m[:4]
        out += [m, f"{name} {year}", f"{name[:3]} {year}", f"Q{(int(m[5:7]) + 2) // 3} {year}"]
    return out
