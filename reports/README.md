# Run report

## Fixture generation

Generated with `python3 -m src.generate_data` (seed 731):

| Source | Records/files |
| --- | ---: |
| Ads API fixture | 451 rows across 15 campaigns and 30 dates |
| CRM | 302 rows across 30 daily CSV files |
| Store | 181 order snapshots |

## PostgreSQL control totals

Executed with Docker Compose on 2026-11-24. The first successful batch reconciled exactly:

| Source | Read | Loaded | Rejected | Duplicates removed | Check |
| --- | ---: | ---: | ---: | ---: | --- |
| Ads | 451 | 449 | 1 | 1 | 451 = 449 + 1 + 1 |
| CRM | 302 | 283 | 17 | 2 | 302 = 283 + 17 + 2 |
| Store | 181 | 175 | 5 | 1 | 181 = 175 + 5 + 1 |

The second pipeline pass read zero new rows from all sources. The PostgreSQL idempotency integration test independently reran the pipeline and confirmed the final counts and totals remained unchanged.

| Monetary control | Input batch | Accepted batch | Final mart total |
| --- | ---: | ---: | ---: |
| Ads spend (₹) | 1,255,323.50 | 1,249,801.50 | 1,249,801.50 |
| Store order value (₹) | 291,455.00 | 282,362.00 | 282,362.00 |
| Store net revenue (₹) | — | — | 263,585.00 |

| Final table | Rows |
| --- | ---: |
| `dim_campaign` | 15 |
| `fact_ad_spend_daily` | 449 |
| `dim_customer` | 284 |
| `fact_leads` | 283 |
| `fact_orders` | 175 |
| `fact_order_items` | 175 |

Rejected-row summary:

| Source | Rule | Reason | Rows |
| --- | --- | --- | ---: |
| Ads | `ads_validity` | Clicks exceed impressions | 1 |
| CRM | `lead_validity` | Invalid email | 17 |
| Store | `order_validity` | Order total differs from item sum by more than ₹1 | 5 |

Unmatched records were retained and counted: CRM had 22 without a customer match and 32 without a campaign match; store orders had 41 without a prior matched lead campaign and 0 without a customer match.

Tests: `pytest -q` in the local environment reports **8 passed and 1 skipped** (the PostgreSQL test needs a database); running the suite in the Compose container reports **9 passed**, including the two-run PostgreSQL idempotency test.

The raw store fixture has both cancellation variants (`CANCELED`: 4 rows; `CANCELLED`: 3 rows), and the CRM timestamp fixture contains both `YYYY-MM-DD` and `DD-MM-YYYY` formats. Both are asserted by the fixture test.

The freshness bonus was run against the test database with a 24-hour threshold; ads, CRM, and store were all reported fresh.

The date-range backfill CLI was run for `2026-10-01` through `2026-10-15`: it read 226 ads, 152 CRM rows, and 91 store snapshots. The final mart counts and spend/net-revenue totals remained unchanged, and the ads/order watermarks plus CRM file state were unchanged. The campaign history check recorded the `cmp001` rename from `festive finds 01` to `festive finds 01 rebranded`; a CRM lead using the old UTM name still matched `cmp001`.

The scheduled-run script `sh scripts/run_daily.sh` was executed against the Compose services and exited successfully with zero new source rows, as expected for an already-loaded fixture.
