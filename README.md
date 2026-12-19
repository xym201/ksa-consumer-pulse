# KSA Consumer Pulse

**Where Saudi Arabia spends, every week, from official data.**

This project turns the Saudi Central Bank's (SAMA) weekly *Points of Sale Transactions* reports, which are published only as PDFs, into a clean, tested dataset that refreshes itself every week. A live dashboard reads it directly.

> Built by **Edsel Reamico**, retail data analyst in Saudi Arabia · [Portfolio](https://edsel-reamico.netlify.app)

---

## Why this exists

SAMA publishes card-payment (POS) spending every week, by sector and by city. It's one of the fastest public signals of Saudi consumer demand, but it only comes out as PDF tables covering four weeks each. That makes trends hard to see and impossible to chart without retyping.

This pipeline:

1. **Finds** each new weekly report, even though SAMA's file names change from week to week
2. **Extracts** the sector and city tables from the PDF
3. **Checks** the numbers before saving anything (see below)
4. **Publishes** one tidy CSV that grows every week

## How it works

```
SAMA website (weekly PDF)
        │  scripts/download_sama_pos.py   – tries the known file-name patterns for each Saturday
        ▼
data/raw/sama_pos/*.pdf
        │  scripts/parse_sama_pos.py      – extracts tables, validates totals
        ▼
data/pos_weekly.csv  ──►  scripts/build_summary.py  ──►  data/summary_latest.csv
        │  ──►  Google Sheets (IMPORTDATA)  ──►  Looker Studio dashboard
```

A GitHub Actions workflow (`.github/workflows/update-sama-pos.yml`) runs this every Sunday to Tuesday and commits any new data. No server and no manual steps.

## Data quality checks

The parser refuses to save a report unless:

- the top-level sectors add up to SAMA's **Total** for every week
- sub-sectors (e.g. *Pharmacies* under *Health*) add up to their parent
- city rows are present

The 61 cities also add up to the national total, to within SAMA's own rounding of 1–4 thousand SAR. If SAMA changes its layout, the workflow fails loudly instead of publishing wrong numbers.

## The dataset: `data/pos_weekly.csv`

| Column | Description |
|---|---|
| `week_start`, `week_end` | The week covered (Sunday to Saturday) |
| `week_start_id`, `week_end_id` | The same dates as YYYYMMDD numbers, which Looker Studio reads as dates |
| `dimension` | `activity` (sector) or `city` |
| `parent` | For sub-sectors, the sector they belong to (e.g. `Health`) |
| `name` | Sector or city name, plus a `Total` row for the whole Kingdom |
| `transactions_k` | Number of POS transactions, in thousands |
| `value_sar_k` | Value of POS transactions, in thousand SAR |
| `source_file` | The PDF the row came from |
| `weeks_ago` | 0 = latest week in the data, 1 = the week before, 52 = the same week last year. Recalculated every update |

When reports overlap (each covers 4 weeks), the most recent report wins.

### `data/summary_latest.csv`

One row per sector, sub-sector and city for the **latest week**: spending (SAR m), change vs the previous week and vs the same week last year, each with a ▲ / ▼ / ■ arrow (■ = within ±0.5%), share of national spending, and average spend per transaction. It's rebuilt on every update and drives the dashboard's movers tables.

**Use it in Google Sheets:**

```
=IMPORTDATA("https://raw.githubusercontent.com/xym201/ksa-consumer-pulse/main/data/pos_weekly.csv")
```

## Run it yourself

```bash
pip install -r requirements.txt
python scripts/download_sama_pos.py --weeks 6
python scripts/parse_sama_pos.py data/raw/sama_pos/*.pdf -o data/pos_weekly.csv
```

If SAMA ever uses a file name the downloader can't guess, add the report URL to `data/raw/sama_pos/extra_urls.txt`.

## Roadmap

- [x] SAMA weekly POS: sectors and cities
- [ ] GASTAT average prices of goods (monthly household basket)
- [ ] CPI inflation context
- [ ] Looker Studio dashboard: spending vs prices, Ramadan and Eid effects

## Source and licence

Data © Saudi Central Bank (SAMA), from its public weekly reports. This repository is an independent project and isn't affiliated with SAMA. Code is MIT-licensed.
