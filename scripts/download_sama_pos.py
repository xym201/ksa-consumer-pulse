"""
Download SAMA "Weekly Points of Sale Transactions" PDF reports.

SAMA publishes one report per week, dated on the Saturday that ends the
latest week it covers. The file names are not consistent (for example
"..._Report_5th-Dec-2026.pdf", "..._As_of_14Nov2026.pdf",
"POS_Report_18_Oct_2025.pdf"), so for each Saturday this script tries the
known naming patterns until one returns a real PDF.

Reports that are found are saved as data/raw/sama_pos/pos_YYYY-MM-DD.pdf,
and the URL that worked is recorded in data/raw/sama_pos/manifest.csv.

If SAMA uses a new naming pattern, add the full URL to
data/raw/sama_pos/extra_urls.txt (one per line) and it will be downloaded.

Usage:
  python scripts/download_sama_pos.py --weeks 6     # last 6 Saturdays
  python scripts/download_sama_pos.py --weeks 56 --step 4   # a year of history, one report per 4 weeks
"""

import argparse
import csv
import hashlib
import itertools
import time
from datetime import date, timedelta
from pathlib import Path

import requests

RAW_DIR = Path("data/raw/sama_pos")
MANIFEST = RAW_DIR / "manifest.csv"
EXTRA_URLS = RAW_DIR / "extra_urls.txt"

BASES = [
    "https://www.sama.gov.sa/ar-sa/Statistics/Indices/POS/",
    "https://www.sama.gov.sa/en-US/Statistics/Indices/POS_EN/",
    "https://www.sama.gov.sa/en-US/Indices/POS_EN/",
    "https://www.sama.gov.sa/ar-sa/Indices/POS/",
]
PREFIXES = [
    "Weekly_Points_of_Sale_Transactions_Report_",
    "Weekly_Points_of_Sale_Transactions_As_of_",
    "POS_Report_",
]
HEADERS = {"User-Agent": "ksa-consumer-pulse (portfolio project; github.com/xym201/ksa-consumer-pulse)"}


def ordinal(n):
    suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def candidate_names(d):
    """All known file-name patterns for a report dated d, most common first."""
    days = [ordinal(d.day), f"{d.day:02d}", str(d.day)]
    mon = d.strftime("%b")
    months = [mon, mon.lower()]
    seps = ["-", "_", ""]
    seen = set()
    for prefix, sep, day, month in itertools.product(PREFIXES, seps, days, months):
        name = f"{prefix}{day}{sep}{month}{sep}{d.year}.pdf"
        if name not in seen:
            seen.add(name)
            yield name


class Unreachable(Exception):
    pass


FAILS = {"n": 0}


def fetch_pdf(session, url):
    """Return the PDF bytes if url serves a real PDF, else None."""
    try:
        r = session.get(url, timeout=20, allow_redirects=True)
    except requests.RequestException as e:
        FAILS["n"] += 1
        print(f"  network error: {type(e).__name__} for {url}", flush=True)
        if FAILS["n"] >= 5:
            raise Unreachable("SAMA's site did not respond to 5 requests; stopping.")
        return None
    FAILS["n"] = 0
    if r.status_code == 200 and r.content[:4] == b"%PDF":
        return r.content
    return None


def probe(session):
    """Check that SAMA's site answers at all, using a report we know exists."""
    url = BASES[0] + "Weekly_Points_of_Sale_Transactions_Report_5th-Dec-2026.pdf"
    t = time.time()
    try:
        r = session.get(url, timeout=20)
        print(f"probe: HTTP {r.status_code}, {len(r.content):,} bytes, "
              f"PDF={r.content[:4] == b'%PDF'}, {time.time() - t:.1f}s", flush=True)
    except requests.RequestException as e:
        raise Unreachable(f"SAMA's site is not reachable from here ({type(e).__name__}).")


def load_manifest():
    if not MANIFEST.exists():
        return {}
    with open(MANIFEST, newline="", encoding="utf-8") as f:
        return {row["report_date"]: row["url"] for row in csv.DictReader(f)}


def save_manifest(manifest):
    with open(MANIFEST, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["report_date", "url"])
        for k in sorted(manifest):
            w.writerow([k, manifest[k]])


def last_saturdays(n, today=None):
    today = today or date.today()
    last_sat = today - timedelta(days=(today.weekday() - 5) % 7)
    return [last_sat - timedelta(weeks=i) for i in range(n)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weeks", type=int, default=6, help="how many recent Saturdays to check")
    ap.add_argument("--step", type=int, default=1,
                    help="check every Nth Saturday; each report covers 4 weeks, so --step 4 is enough for backfills")
    ap.add_argument("--delay", type=float, default=0.2, help="seconds between requests")
    args = ap.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest()
    session = requests.Session()
    session.headers.update(HEADERS)
    new = 0
    probe(session)

    # 1. URLs added by hand.
    if EXTRA_URLS.exists():
        for url in EXTRA_URLS.read_text().split():
            if url in manifest.values():
                continue
            pdf = fetch_pdf(session, url)
            if pdf:
                tmp = RAW_DIR / f"manual_{hashlib.sha1(url.encode()).hexdigest()[:10]}.pdf"
                tmp.write_bytes(pdf)
                manifest[f"manual:{tmp.name}"] = url
                new += 1
                print(f"downloaded (manual) {url}")
            else:
                print(f"could not download manual URL {url}")

    # 2. Guess URLs for each recent Saturday.
    for d in last_saturdays(args.weeks)[::args.step]:
        out = RAW_DIR / f"pos_{d.isoformat()}.pdf"
        if out.exists():
            continue
        found = None
        for name, base in itertools.product(candidate_names(d), BASES):
            url = base + name
            pdf = fetch_pdf(session, url)
            time.sleep(args.delay)
            if pdf:
                out.write_bytes(pdf)
                manifest[d.isoformat()] = url
                found = url
                new += 1
                break
        print(f"{d}: {'downloaded ' + found if found else 'not found'}", flush=True)
        save_manifest(manifest)

    save_manifest(manifest)
    print(f"{new} new report(s)")


if __name__ == "__main__":
    main()
