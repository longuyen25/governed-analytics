"""One way to write each kind of value, shared by the pages, the assistant and the verifier."""
from decimal import ROUND_HALF_UP, Decimal

MONTHS = ("January February March April May June July August September October November December").split()


def round_to(value, places: int) -> Decimal:
    return Decimal(str(value)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def show(value, unit: str) -> str:
    if value is None:
        return "no data"
    if unit == "percent":
        return f"{round_to(Decimal(str(value)) * 100, 1):,}%"
    if unit == "count":
        return f"{int(value):,}"
    amount = round_to(value, 2)
    return f"{'-' if amount < 0 else ''}${abs(amount):,}"


def month_name(month: str) -> str:
    return f"{MONTHS[int(month[5:7]) - 1]} {month[:4]}"


def period_name(start: str, end: str) -> str:
    if start == end:
        return month_name(start)
    if start[:4] == end[:4]:
        return f"{MONTHS[int(start[5:7]) - 1]} to {month_name(end)}"
    return f"{month_name(start)} to {month_name(end)}"
