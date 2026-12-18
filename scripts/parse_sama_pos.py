"""
Parse SAMA "Weekly Points of Sale Transactions" PDF reports into tidy rows.

Each report holds 4 weeks of data:
  Table 1   - by activity (sector), with sub-activities
  Table 2.x - by city

Output columns (one row per week x activity/city):
  week_start, week_end, week_start_id, week_end_id, dimension, parent, name,
  transactions_k, value_sar_k, source_file, weeks_ago

Units: SAMA reports both measures in thousands
(transactions in thousand operations, value in thousand SAR).

Usage:
  python parse_sama_pos.py report1.pdf [report2.pdf ...] -o pos_weekly.csv
"""

import argparse
import csv
import re
import sys
from datetime import datetime
from pathlib import Path

import pdfplumber

NUM = r"-?[\d,]+(?:\.\d+)?"
ROW_NUMS = re.compile(rf"^((?:{NUM}\s+){{9}}{NUM})$")
CITY_ROW = re.compile(rf"^([A-Za-z][A-Za-z'\- ]*?)\s+[^\x00-\x7F].*?\s((?:{NUM}\s+){{9}}{NUM})$")
WEEK = re.compile(r"(\d{1,2}\s+[A-Za-z]{3},\s*\d{2})\s*-\s*(\d{1,2}\s+[A-Za-z]{3},\s*\d{2})")

# Sub-activities listed under a parent in Table 1 (parent -> number of children).
PARENTS = {
    "Transportation": 6,
    "Health": 3,
    "Recreation & Culture": 2,
}


def to_num(s):
    return float(s.replace(",", ""))


def parse_date(s):
    s = re.sub(r"\s+", " ", s.replace(",", ", ")).replace(" ,", ",")
    return datetime.strptime(s.replace(", ", ","), "%d %b,%y").date()


def parse_weeks(text):
    weeks = [(parse_date(a), parse_date(b)) for a, b in WEEK.findall(text)]
    if len(weeks) < 4:
        raise ValueError("could not find the 4 week headers")
    return weeks[:4]


def split_values(nums):
    """10 numbers -> [(transactions, value) x 4 weeks]; the last 2 are % changes."""
    vals = [to_num(x) for x in nums.split()]
    return [(vals[i * 2], vals[i * 2 + 1]) for i in range(4)]


def parse_activities(page_text):
    """Table 1: a line of 10 numbers, followed by the English activity name."""
    lines = [l.strip() for l in page_text.splitlines() if l.strip()]
    rows = []
    for i, line in enumerate(lines):
        if ROW_NUMS.match(line) and i + 1 < len(lines):
            name = lines[i + 1].strip()
            if re.match(r"^[A-Za-z]", name):
                rows.append((name, split_values(line)))
    # Attach parents to sub-activities.
    out, remaining, current = [], 0, None
    for name, vals in rows:
        if remaining > 0:
            out.append((current, name, vals))
            remaining -= 1
            continue
        parent_children = PARENTS.get(name)
        out.append((None, name, vals))
        if parent_children:
            current, remaining = name, parent_children
    return out


def parse_cities(page_text):
    rows = []
    for line in page_text.splitlines():
        m = CITY_ROW.match(line.strip())
        if m:
            rows.append((m.group(1).strip(), split_values(m.group(2))))
    return rows


def check_activity_totals(acts, weeks, src):
    """Top-level activities must add up to Total; children must add up to their parent."""
    problems = []
    top = [a for a in acts if a[0] is None and a[1] != "Total"]
    total = next((a for a in acts if a[1] == "Total"), None)
    if total is None:
        return ["Total row not found"]
    for w in range(4):
        for k, label in ((0, "transactions"), (1, "value")):
            s = sum(a[2][w][k] for a in top)
            if abs(s - total[2][w][k]) > max(5, total[2][w][k] * 0.001):
                problems.append(f"week {weeks[w][1]} {label}: activities sum {s:,.0f} != total {total[2][w][k]:,.0f}")
    for parent in PARENTS:
        p = next((a for a in acts if a[0] is None and a[1] == parent), None)
        kids = [a for a in acts if a[0] == parent]
        if p is None or not kids:
            problems.append(f"{parent}: parent or children missing")
            continue
        for w in range(4):
            s = sum(k[2][w][1] for k in kids)
            if abs(s - p[2][w][1]) > max(5, p[2][w][1] * 0.001):
                problems.append(f"{parent} week {weeks[w][1]}: children {s:,.0f} != parent {p[2][w][1]:,.0f}")
    return problems


def week_cols(week):
    """ISO dates for people, plus YYYYMMDD numbers that BI tools (Looker Studio,
    Google Sheets) read as dates without converting them to serial numbers."""
    start, end = week
    return {
        "week_start": start.isoformat(), "week_end": end.isoformat(),
        "week_start_id": int(start.strftime("%Y%m%d")), "week_end_id": int(end.strftime("%Y%m%d")),
    }


def parse_report(path):
    path = Path(path)
    with pdfplumber.open(path) as pdf:
        texts = [p.extract_text() or "" for p in pdf.pages]

    weeks = parse_weeks(texts[0])
    acts = parse_activities(texts[0])
    cities = []
    for t in texts[1:]:
        cities.extend(parse_cities(t))

    problems = check_activity_totals(acts, weeks, path.name)
    if not cities:
        problems.append("no city rows found")

    rows = []
    for parent, name, vals in acts:
        for w, (n, v) in enumerate(vals):
            rows.append({
                **week_cols(weeks[w]),
                "dimension": "activity", "parent": parent or "", "name": name,
                "transactions_k": n, "value_sar_k": v, "source_file": path.name,
            })
    for name, vals in cities:
        for w, (n, v) in enumerate(vals):
            rows.append({
                **week_cols(weeks[w]),
                "dimension": "city", "parent": "", "name": name,
                "transactions_k": n, "value_sar_k": v, "source_file": path.name,
            })
    return rows, problems, weeks, len(acts), len(cities)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdfs", nargs="+")
    ap.add_argument("-o", "--out", default="pos_weekly.csv")
    args = ap.parse_args()

    all_rows, failed = {}, False
    for pdf in args.pdfs:
        rows, problems, weeks, n_act, n_city = parse_report(pdf)
        print(f"{Path(pdf).name}: weeks {weeks[0][0]} to {weeks[-1][1]}, "
              f"{n_act} activities, {n_city} cities, {len(rows)} rows")
        for p in problems:
            print(f"  CHECK FAILED: {p}")
            failed = True
        for r in rows:  # later files win if weeks overlap
            all_rows[(r["week_end"], r["dimension"], r["parent"], r["name"])] = r

    rows = sorted(all_rows.values(), key=lambda r: (r["week_end"], r["dimension"], r["parent"], r["name"]))
    # weeks_ago: 0 = latest week in the data, 1 = the week before, 52 = same week last year.
    latest = max(datetime.fromisoformat(r["week_end"]) for r in rows)
    for r in rows:
        r["weeks_ago"] = (latest - datetime.fromisoformat(r["week_end"])).days // 7
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {args.out}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
