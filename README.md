# Meridian Threads: Unified Marketing Pipeline

An executable synthetic-data ETL assessment project. It ingests a paginated ads REST API, daily CRM CSV exports and a store JSON export into PostgreSQL, preserves the source payloads, validates and standardizes them, then publishes campaign, customer, lead, order and order-item marts.

## Architecture

```text
Ads JSON fixture -> Flask paginated API --\
CRM daily CSV files -----------------------> raw.* -> staging.* -> mart.* -> dashboards / model / Pogee
Store orders JSON ------------------------/
                                            rejected_rows + pipeline_runs
```

`raw` stores each ingested JSON object as received, with `run_id` and `loaded_at`. `staging` has normalized typed records. `mart` contains the required dimensions/facts, rejected records, source state and run log. The raw and final schemas are separate so that rejected inputs remain auditable.

## Run with Docker Compose

Requires Docker Desktop (or Docker Engine) with Docker Compose v2. Run every command below from this repository's root directory. The dataset, database, and credentials are fictional; Compose uses disposable local-only credentials (`meridian`/`meridian`) and does not connect to an external service.

```sh
docker compose up --build pipeline
```

This single command builds the images, starts PostgreSQL and the sample ads API, initializes the schema, and runs the ETL twice. On a fresh database, the first pass should report 451 ads, 302 CRM rows, and 181 store snapshots; the second should report zero new source rows. If you rerun it against the existing database, both passes should read zero new rows. The pipeline container exits successfully when both passes finish. PostgreSQL remains available as the `db` service. You can inspect the API at `http://localhost:5001/ads?page=1&page_size=100`.

To run the complete suite, including the PostgreSQL idempotency test, while the Compose services are up:

```sh
docker compose run --rm -e TEST_DATABASE_URL=postgresql://meridian:meridian@db:5432/meridian pipeline python -m pytest -q
```

This integration test clears and reloads tables in the local Compose database. Use only the disposable assessment database for this command.

Check that all sources had a raw load in the last 24 hours (nonzero exit and a per-source warning if any source is missing or stale):

```sh
docker compose run --rm pipeline python -m src.pipeline --check-freshness --max-age-hours 24
```

Backfill an inclusive date range. Ads are selected by ad date; CRM and store events use their normalized UTC event date. Backfills bypass source watermarks and do not advance them; stable keys prevent duplicate facts.

```sh
docker compose run --rm pipeline python -m src.pipeline --backfill 2026-10-01 2026-10-15
```

Campaign display-name changes are recorded as dated events in `mart.campaign_name_history`; `dim_campaign` keeps the latest name. CRM UTM matching accepts historical normalized names so a rebrand does not break older campaign tags.

For a daily 06:00 local-time schedule, copy `schedule/meridian-pipeline.cron.example`, replace the placeholder paths, and install it with `crontab`. The entry calls `scripts/run_daily.sh`, which runs the ETL through Compose.

Regenerate deterministic source fixtures (optional):

```sh
python3 -m src.generate_data
```

For local execution, start PostgreSQL and the API in separate terminals, set `DATABASE_URL` and `ADS_API_URL`, then run:

```sh
pip install -r requirements.txt
python -m src.generate_data
python -m src.ads_api
python -m src.pipeline --init
python -m src.pipeline
```

Run the fast cleaning tests locally with `pytest -q`; the PostgreSQL test is skipped unless `TEST_DATABASE_URL` points to a disposable database.

## Incrementality, deduplication and quality

Ads extraction uses page size 100, retries transient 429/5xx responses with increasing delays, and sends the most recently loaded `updated_at` watermark. CRM CSVs are consumed in 500-row batches, and store JSON orders are streamed one object at a time with `ijson`; only the latest deduplicated order per key is retained for transformation. Orders use their timestamp as the source change timestamp. CRM only reads filenames not yet recorded in `mart.source_state`. Latest ad version per campaign/day and latest order snapshot per order win; CRM `lead_id` is unique. All facts use stable keys and upserts. A rerun with no new source records loads zero records and leaves fact totals unchanged.

Cleaning rules are centralized in `src/cleaning.py`: rupee/paise parsing uses `Decimal`, timestamps are normalized to UTC (naive timestamps are assumed IST), phone numbers are reduced to Indian 10-digit mobile numbers, campaign labels are whitespace/case normalized, and cancellation spellings are unified. Unmatched lead campaign tags remain in `fact_leads` with `campaign_id=NULL`; missing lead phones remain unlinked. Orders without a valid phone remain in `fact_orders` with a null customer and are counted as unmatched.

Validation rules include negative spend, negative impressions, negative clicks, clicks above impressions, invalid/missing email, malformed supplied lead phone, unknown order status, missing items, non-positive quantity, invalid monetary fields, and order total/item sum variance over ₹1. Failures are written to `mart.rejected_rows` with source payload, key, rule and reason. Missing or unnormalizable order phones are retained as unmatched, not discarded.

Each run records counts by source and batch input/accepted monetary totals in `mart.pipeline_runs`, plus unmatched customer/campaign counts. Duplicate counts are explicit. A duplicate source version counts as removed; rejected distinct rows count as rejected. The arithmetic reconciles against each run's extracted rows.

## Queries

Campaign ROAS and CAC (delivered/otherwise non-cancelled, non-returned revenue):

```sql
WITH ad AS (SELECT campaign_id, SUM(spend) spend FROM mart.fact_ad_spend_daily GROUP BY campaign_id),
lead AS (SELECT campaign_id, COUNT(*) leads FROM mart.fact_leads GROUP BY campaign_id),
ord AS (SELECT campaign_id, SUM(net_revenue) revenue,
        COUNT(DISTINCT customer_id) FILTER (WHERE net_revenue>0) customers
        FROM mart.fact_orders GROUP BY campaign_id)
SELECT c.campaign_id, c.clean_name, COALESCE(ad.spend,0) spend, COALESCE(lead.leads,0) leads,
       COALESCE(ord.revenue,0) net_revenue,
       ROUND(COALESCE(ord.revenue,0)/NULLIF(ad.spend,0),2) roas,
       ROUND(COALESCE(ad.spend,0)/NULLIF(ord.customers,0),2) cac
FROM mart.dim_campaign c LEFT JOIN ad USING(campaign_id)
LEFT JOIN lead USING(campaign_id) LEFT JOIN ord USING(campaign_id);
```

Orders link to customers by phone. Since the store does not provide an order-to-lead key, attribution uses the last known matched lead campaign for that phone at or before the order timestamp. Orders with no valid phone remain in the mart with `customer_id=NULL`; orders with no prior matched lead remain with `campaign_id=NULL`. Per-run unmatched customer and campaign counts are recorded in `pipeline_runs.unmatched`.

Useful controls:

```sql
SELECT * FROM mart.pipeline_runs ORDER BY started_at DESC;
SELECT source, rule_name, COUNT(*) FROM mart.rejected_rows GROUP BY source, rule_name ORDER BY source, rule_name;
SELECT * FROM mart.fact_ad_spend_daily ORDER BY ad_date, campaign_id;
```

## Design decisions and limits

- Source fixtures are deterministic and synthetic: 15 campaigns over 30 dates, 302 CRM rows, and 181 order snapshots. The brief's larger counts are suggestions; this fixture stays small enough for a quick reviewer run while including each listed data issue.
- Money is `NUMERIC` in PostgreSQL and `Decimal` in Python.
- Ads and order watermarks use source timestamps; the fixture treats `order_ts` as its update timestamp because no separate `updated_at` was specified. Production should require an explicit update timestamp and use a composite cursor for equal-time updates.
- Incremental order input is a complete JSON snapshot; the code filters by timestamp. A production source should expose a paginated change API or partitioned daily export.
- Campaign matching is normalized exact-name matching against current and historical campaign names. Ambiguous aliases still need a managed crosswalk.
- Attribution is a documented phone-based last-lead rule; shared phone numbers or repeat campaigns can still produce imperfect attribution.
- Ads and CRM fixtures retain compact assessment scale; performance at the suggested 8,000 leads/5,000 orders should be measured before production use.
- Implemented bonuses: one-command Docker Compose, freshness check, date-range backfill, cron example, and campaign-name history.
- What remains next: add a source-provided order `updated_at`, decide a production-grade campaign attribution model, and benchmark the suggested full data volume.

## Sample deliverables

The actual control totals and rejected-row summary from the verified run are in [reports/README.md](reports/README.md). Detailed requirements tracking is in [docs/ASSESSMENT_CHECKLIST.md](docs/ASSESSMENT_CHECKLIST.md).
