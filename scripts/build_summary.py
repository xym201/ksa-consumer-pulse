"""
Build a one-row-per-sector/city summary of the latest week, for dashboard tables.

Reads data/pos_weekly.csv and writes data/summary_latest.csv with, for every
sector, sub-sector and city:
  - spending in the latest week, the week before, and the same week last year
  - % change vs last week and vs last year, with a ▲ / ▼ / ■ arrow
  - share of national spending and average spend per transaction

Usage:
  python scripts/build_summary.py data/pos_weekly.csv -o data/summary_latest.csv
"""

import argparse
import csv
from collections import defaultdict

FLAT = 0.005  # changes smaller than ±0.5% count as flat (■)


def arrow(change):
    if change is None:
        return ""
    if change > FLAT:
        return "▲"
    if change < -FLAT:
        return "▼"
    return "■"


def pct(a, b):
    return None if not b else a / b - 1


def r(x, n):
    return "" if x is None else round(x, n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("weekly_csv")
    ap.add_argument("-o", "--out", default="data/summary_latest.csv")
    args = ap.parse_args()

    # (dimension, parent, name) -> weeks_ago -> (value_sar_k, transactions_k)
    data = defaultdict(dict)
    week_end = {}
    with open(args.weekly_csv, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            w = int(row["weeks_ago"])
            if w in (0, 1, 52):
                key = (row["dimension"], row["parent"], row["name"])
                data[key][w] = (float(row["value_sar_k"]), float(row["transactions_k"]))
                week_end[w] = row["week_end"]

    national = data[("activity", "", "Total")].get(0, (None, None))[0]

    out = []
    for (dimension, parent, name), weeks in data.items():
        if 0 not in weeks:
            continue
        v0, t0 = weeks[0]
        v1 = weeks.get(1, (None, None))[0]
        v52, t52 = weeks.get(52, (None, None))
        wow = pct(v0, v1)
        yoy = pct(v0, v52)
        ticket = v0 / t0 if t0 else None
        ticket_ly = v52 / t52 if t52 else None
        level = "total" if name == "Total" else ("sub-sector" if parent else
                                                 ("sector" if dimension == "activity" else "city"))
        out.append({
            "level": level,
            "parent": parent,
            "name": name,
            "latest_week_end": week_end.get(0, ""),
            "latest_week_id": week_end.get(0, "").replace("-", ""),
            "spend_sar_m": r(v0 / 1000, 1),
            "prev_week_sar_m": r(v1 / 1000 if v1 is not None else None, 1),
            "wow_change": r(wow, 4),
            "wow_arrow": arrow(wow),
            "same_week_ly_sar_m": r(v52 / 1000 if v52 is not None else None, 1),
            "yoy_change": r(yoy, 4),
            "yoy_arrow": arrow(yoy),
            "share_of_national": r(v0 / national if national else None, 4),
            "avg_ticket_sar": r(ticket, 1),
            "avg_ticket_ly_sar": r(ticket_ly, 1),
            "avg_ticket_arrow": arrow(pct(ticket, ticket_ly) if ticket and ticket_ly else None),
        })

    order = {"total": 0, "sector": 1, "sub-sector": 2, "city": 3}
    out.sort(key=lambda x: (order[x["level"]], -x["spend_sar_m"]))
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    print(f"wrote {len(out)} rows to {args.out} (latest week ending {week_end.get(0)})")


if __name__ == "__main__":
    main()
