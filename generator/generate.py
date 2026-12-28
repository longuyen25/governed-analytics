"""Synthetic data for Northwind Cloud, a made-up subscription software company.

Two steps, kept apart on purpose:
  1. simulate() builds clean contract lines and works out the true monthly revenue
     from them, in whole cents, with no SQL involved.
  2. add_mess() damages those lines the way real source systems do.

dbt only ever sees the damaged files. The truth file is used by the tests alone,
to check that the dbt models recover the right answer to the cent.
"""
import calendar
import csv
import random
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

SEED = 8410
FIRST_DAY = date(2023, 1, 1)
AS_OF = date(2025, 12, 31)  # fixed, so the numbers never drift
DATA = Path(__file__).resolve().parent.parent / "data"

MANAGERS = [("M1", "Imogen Vale", "North"), ("M2", "Tobias Renner", "Central"), ("M3", "Saoirse Quill", "South")]
REPS = [
    ("R1", "Ada Finch", "M1"), ("R2", "Bram Oakes", "M1"), ("R3", "Celeste Moreau", "M1"),
    ("R4", "Dmitri Halloran", "M2"), ("R5", "Esme Thorne", "M2"), ("R6", "Farid Nasser", "M2"),
    ("R7", "Greta Lindqvist", "M3"), ("R8", "Hugo Penrose", "M3"), ("R9", "Ines Calder", "M3"),
]
EXECUTIVE = ("X1", "Rosalind Achterberg")

# Monthly list price per workspace, in cents.
PRICES = {"AUTOMATION": 8900, "ANALYTICS": 6400, "SECURITY": 4700, "INTEGRATIONS": 3500, "SUITE": 18900}
PRODUCTS = [
    ("AUTOMATION", "Automation", "single"), ("ANALYTICS", "Analytics", "single"),
    ("SECURITY", "Security", "single"), ("INTEGRATIONS", "Integrations", "single"),
    ("SUITE", "Full Suite", "bundle"),
]
BUNDLE = [("SUITE", "AUTOMATION", 40), ("SUITE", "ANALYTICS", 28), ("SUITE", "SECURITY", 19), ("SUITE", "INTEGRATIONS", 13)]
SINGLES = ["AUTOMATION", "ANALYTICS", "SECURITY", "INTEGRATIONS"]
SEGMENTS = {"Small business": (1, 2), "Mid-market": (3, 9), "Enterprise": (12, 45)}
REASONS = ["Closed the business", "Price", "Moved to another product", None, None]

FIRST = ("Alder Bracken Cinder Dune Ember Fern Gale Harbor Heron Juniper Kestrel Larch "
         "Marl Nettle Otter Pebble Rowan Sorrel Thistle Umber Vesper Wren").split()
SECOND = "brook crest dale field gate line mere point ridge stead wick wood".split()
SUFFIX = ["Health", "Logistics", "Bank", "Insurance", "Robotics"]


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def month_end(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def all_months():
    d = FIRST_DAY
    while d <= AS_OF:
        yield d
        d = add_months(d, 1)


def simulate(rng: random.Random):
    accounts, contracts, lines, cancellations = [], [], [], []
    names = [f"{a}{b} {rng.choice(SUFFIX)}" for a in FIRST for b in SECOND]
    rng.shuffle(names)

    def add_line(contract, product, qty, cents, start, kind):
        lines.append(dict(line_id=f"L{len(lines) + 1:05d}", contract_id=contract["contract_id"], product=product,
                          quantity=qty, unit_cents=cents, start=start, end=contract["end"], line_type=kind))

    for i in range(240):
        segment = rng.choices(list(SEGMENTS), [50, 37, 13])[0]
        rep = rng.choice(REPS)
        start = date(2023, 1, 2) + timedelta(days=int(rng.random() ** 0.8 * 1050))
        start = start.replace(day=min(max(start.day, 2), 28))
        account = dict(account_id=f"A{i + 1:04d}", account_name=names[i], segment=segment, rep_id=rep[0], created_on=start)
        accounts.append(account)

        # products held by the account: code -> [workspaces, price in cents]
        workspaces = rng.randint(*SEGMENTS[segment])
        chosen = ["SUITE"] if rng.random() < 0.3 else rng.sample(SINGLES, rng.randint(1, 3))
        held = {p: [workspaces, round(PRICES[p] * rng.uniform(0.82, 1.0))] for p in chosen}

        while start <= AS_OF:
            term = rng.choices([12, 24, 6], [75, 15, 10])[0]
            end = add_months(start, term) - timedelta(days=1)
            contract = dict(contract_id=f"C{len(contracts) + 1:04d}", account_id=account["account_id"],
                            signed_on=start - timedelta(days=rng.randint(0, 20)), start=start, end=end, effective_end=end)
            contracts.append(contract)
            for p, (qty, cents) in held.items():
                add_line(contract, p, qty, cents, start, "original")

            span = (end - start).days
            changes = rng.choices([0, 1, 2], [55, 33, 12])[0]
            # In date order, so workspaces are never removed before they were added.
            for on in sorted(start + timedelta(days=rng.randint(20, span - 20)) for _ in range(changes)):
                if on > AS_OF:
                    continue
                singles_missing = [p for p in SINGLES if p not in held and "SUITE" not in held]
                roll = rng.random()
                if roll < 0.35 and singles_missing:  # add a product
                    p = rng.choice(singles_missing)
                    held[p] = [max(q for q, _ in held.values()), round(PRICES[p] * rng.uniform(0.85, 1.0))]
                    add_line(contract, p, *held[p], on, "amendment")
                else:  # change the number of workspaces
                    p = rng.choice(list(held))
                    qty, cents = held[p]
                    if roll < 0.75 or qty < 3:
                        delta = rng.randint(1, max(1, qty // 3))
                    else:
                        delta = -rng.randint(1, max(1, qty // 3))
                    held[p][0] += delta
                    add_line(contract, p, delta, cents, on, "amendment")

            lost = False
            if rng.random() < 0.08:  # cancelled part way through
                on = start + timedelta(days=rng.randint(45, span - 10))
                last_change = max(l["start"] for l in lines if l["contract_id"] == contract["contract_id"])
                if last_change < on <= AS_OF:
                    contract["effective_end"] = on - timedelta(days=1)
                    cancellations.append(dict(contract_id=contract["contract_id"], cancelled_from=on, reason=rng.choice(REASONS)))
                    lost = True
            if end >= AS_OF and not lost:
                break
            if lost or rng.random() < 0.12:
                if rng.random() > 0.3:
                    break
                gone_from = contract["effective_end"] + timedelta(days=1)  # comes back later
                next_start = add_months(gone_from, rng.randint(2, 6))
            elif rng.random() < 0.18:  # renewed early, so the two terms overlap
                next_start = end - timedelta(days=rng.randint(8, 40))
                newest = max(l["start"] for l in lines if l["contract_id"] == contract["contract_id"])
                next_start = max(next_start, newest + timedelta(days=1))
            else:
                next_start = end + timedelta(days=1)
            next_start = next_start.replace(day=min(max(next_start.day, 2), 28))
            if next_start <= AS_OF:
                contract["effective_end"] = min(contract["effective_end"], next_start - timedelta(days=1))
            start = next_start
            uplift = rng.choice([1.0, 1.0, 1.03, 1.05, 1.07])
            held = {p: [q, round(c * uplift)] for p, (q, c) in held.items()}
    return accounts, contracts, lines, cancellations


def true_mrr(contracts, lines):
    """(account_id, month) -> cents live on the last day of the month."""
    by_id = {c["contract_id"]: c for c in contracts}
    out = defaultdict(int)
    for line in lines:
        c = by_id[line["contract_id"]]
        for m in all_months():
            if line["start"] <= month_end(m) <= c["effective_end"]:
                out[c["account_id"], m] += line["quantity"] * line["unit_cents"]
    return out


def money(cents: int) -> str:
    return f"{'-' if cents < 0 else ''}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def add_mess(rng, lines):
    """Duplicates, reversals, late entries, untidy codes and wrong stated totals."""
    rows = []
    for line in lines:
        entered = line["start"] - timedelta(days=rng.randint(0, 15))
        if rng.random() < 0.06:  # keyed in one to four months late
            entered = min(line["start"] + timedelta(days=rng.randint(32, 120)), AS_OF)
        code = line["product"]
        if rng.random() < 0.05:
            code = rng.choice([code.lower(), f" {code} ", code.title()])
        stated = line["quantity"] * line["unit_cents"]
        if rng.random() < 0.03:
            stated = round(stated * rng.choice([0.9, 1.1, 12]))
        row = dict(line_id=line["line_id"], contract_id=line["contract_id"], product_code=code, line_type=line["line_type"],
                   quantity=line["quantity"], unit_price=money(line["unit_cents"]), stated_monthly_total=money(stated),
                   start_date=line["start"], end_date=line["end"], reverses_line_id="", entered_on=entered)
        rows.append(row)
        if rng.random() < 0.02:  # the same row delivered twice
            rows.append(dict(row, entered_on=min(entered + timedelta(days=1), AS_OF)))
        if rng.random() < 0.03:  # keyed wrongly, then reversed
            wrong_id = f"E{len(rows):05d}"
            wrong = dict(row, line_id=wrong_id, quantity=abs(line["quantity"]) + rng.randint(1, 9))
            wrong["stated_monthly_total"] = money(wrong["quantity"] * line["unit_cents"])
            rows.append(wrong)
            rows.append(dict(wrong, line_id=f"{wrong_id}-REV", line_type="reversal", quantity=-wrong["quantity"],
                             stated_monthly_total=f"-{wrong['stated_monthly_total']}", reverses_line_id=wrong_id,
                             entered_on=min(entered + timedelta(days=rng.randint(1, 25)), AS_OF)))
    rng.shuffle(rows)
    return rows


def make_usage(rng, accounts, mrr):
    """Text-message alerts billed per message. Usage is not recurring revenue."""
    rows, volume = [], {"Small business": 400, "Mid-market": 2200, "Enterprise": 9000}
    for a in accounts:
        if rng.random() < 0.55:
            continue
        for m in all_months():
            if mrr.get((a["account_id"], m), 0) <= 0:
                continue
            row = dict(usage_id=f"U{len(rows) + 1:05d}", account_id=a["account_id"], usage_month=m,
                       messages=int(volume[a["segment"]] * rng.uniform(0.6, 1.5)), price_per_message="0.02")
            rows.append(row)
            if rng.random() < 0.02:  # billing correction
                rows.append(dict(row, usage_id=f"U{len(rows) + 1:05d}", messages=-(row["messages"] // 4)))
    return rows


def make_targets(rng, accounts, mrr):
    """Monthly sold-MRR target per rep, set near what each rep tends to sell."""
    sold = defaultdict(int)
    rep_of = {a["account_id"]: a["rep_id"] for a in accounts}
    for (account, m), cents in mrr.items():
        gain = cents - mrr.get((account, add_months(m, -1)), 0)
        if gain > 0:
            sold[rep_of[account], m.year] += gain
    rows = []
    for rep, _, _ in REPS:
        for year in (2024, 2025):
            monthly = sold[rep, year] / 12 / 100 * rng.uniform(0.85, 1.3)
            for month in range(1, 13):
                season = 1.15 if month in (3, 6, 9, 12) else 0.925
                rows.append(dict(rep_id=rep, target_month=date(year, month, 1), sold_mrr_target=round(monthly * season / 10) * 10))
    return rows


def write(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    rng = random.Random(SEED)
    accounts, contracts, lines, cancellations = simulate(rng)
    mrr = true_mrr(contracts, lines)
    raw = DATA / "raw"
    write(raw / "managers.csv", [dict(manager_id=i, manager_name=n, region=r) for i, n, r in MANAGERS])
    write(raw / "reps.csv", [dict(rep_id=i, rep_name=n, manager_id=m) for i, n, m in REPS])
    write(raw / "executives.csv", [dict(user_id=EXECUTIVE[0], user_name=EXECUTIVE[1])])
    write(raw / "products.csv", [dict(product_code=c, product_name=n, product_kind=k) for c, n, k in PRODUCTS])
    write(raw / "bundle_components.csv", [dict(bundle_code=b, component_code=c, share_pct=p) for b, c, p in BUNDLE])
    write(raw / "accounts.csv", accounts)
    write(raw / "contracts.csv", [dict(contract_id=c["contract_id"], account_id=c["account_id"], signed_on=c["signed_on"],
                                       start_date=c["start"], end_date=c["end"]) for c in contracts])
    write(raw / "cancellations.csv", cancellations)
    write(raw / "usage_billing.csv", make_usage(rng, accounts, mrr))
    write(raw / "targets.csv", make_targets(rng, accounts, mrr))
    write(raw / "contract_lines.csv", add_mess(rng, lines))
    write(DATA / "truth" / "mrr_by_account_month.csv",
          [dict(account_id=a, month=m, mrr_cents=c) for (a, m), c in sorted(mrr.items()) if c])
    print(f"Generated {len(accounts)} accounts, {len(contracts)} contracts, {len(lines)} clean lines into {DATA}")


if __name__ == "__main__":
    main()
