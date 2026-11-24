# Meridian Threads: Unified Marketing Pipeline

## 1. Overview

- This project builds a small ETL pipeline for fictional Indian clothing brand Meridian Threads.
- It ingests campaign performance from a paginated ads REST API, leads from daily CRM CSV files, and orders from a store JSON export.
- It preserves source records, cleans and validates them, and loads PostgreSQL tables for reporting and modeling.
- Its marts support campaign spend, leads, orders, revenue, CAC, and ROAS analysis.
- The repository includes deterministic synthetic data, Docker Compose, tests, backfill, freshness checks, a cron runner, and campaign-name history.

## 2. Architecture

```text
Synthetic ads JSON -> Flask paginated API --\
Daily CRM CSV files -------------------------> raw.* -> staging.* -> mart.* -> dashboards / model / Pogee
Store orders JSON --------------------------/
                                              rejected_rows + pipeline_runs
```

`raw` preserves each received record with `run_id` and `loaded_at`. `staging` holds typed and normalized records. `mart` contains the final dimensions, facts, campaign-name history, rejected rows, source state, and run log. Unmatched leads and orders remain in the marts with match flags or null foreign keys and are counted in `pipeline_runs.unmatched`.

## 3. How to run it

Requires Docker Desktop or Docker Engine with Docker Compose v2. Run commands from the repository root. All data is fictional. Compose uses disposable local-only credentials (`meridian` / `meridian`) and does not connect to an external service.

### One-command run

```sh
docker compose up --build pipeline
```

On a fresh database, this builds the images, starts PostgreSQL and the sample ads API, creates the schemas, and runs the ETL twice. The first pass should read 451 ads, 302 CRM rows, and 181 store snapshots; the second pass should read zero new rows. The pipeline container exits when both passes finish. PostgreSQL remains available as the `db` service.

### Date-range backfill

Backfill dates are inclusive. Ads use ad date; CRM and store events use their normalized UTC event date. Backfills bypass source watermarks and do not advance them.

```sh
docker compose run --rm pipeline python -m src.pipeline --backfill 2026-10-01 2026-10-15
```

### Freshness check

This checks the latest raw load for each source. Missing or stale sources are reported as warnings and cause a nonzero exit status.

```sh
docker compose run --rm pipeline python -m src.pipeline --check-freshness --max-age-hours 24
```

### Daily schedule

The repo includes `scripts/run_daily.sh` and `schedule/meridian-pipeline.cron.example`. Replace the placeholder repository path in the cron file, then install it with `crontab`. The example runs daily at 06:00 in the host's local timezone.

### Local execution

Use Python 3.10+ and a running PostgreSQL database. Start the ads API in another terminal after setting `DATABASE_URL` and `ADS_API_URL` for your local services.

```sh
pip install -r requirements.txt
python3 -m src.generate_data
python3 -m src.ads_api
python3 -m src.pipeline --init
python3 -m src.pipeline
```

## 4. How to run the tests

Fast unit and fixture tests:

```sh
pytest -q
```

The PostgreSQL integration test is skipped unless `TEST_DATABASE_URL` points to a disposable database. To run the complete suite in Compose, with the Compose services up:

```sh
docker compose run --rm -e TEST_DATABASE_URL=postgresql://meridian:meridian@db:5432/meridian pipeline python -m pytest -q
```

The integration test truncates and reloads tables in its test database. Use only the disposable assessment database. The verified Compose suite reports 9 passed; local unit/fixture tests report 8 passed and the database test skipped.

## 5. Design decisions

- **Money:** use Python `Decimal` and PostgreSQL `NUMERIC`. Rejected binary floating point because it can introduce rounding errors in rupee totals.
- **Reruns:** use stable primary keys, deduplication, and upserts. Rejected blind inserts because repeated runs would duplicate facts and totals.
- **Incremental loading:** use ads update timestamps, an order timestamp watermark, and a set of processed CRM filenames. Stream store JSON and read CRM CSVs in bounded batches rather than loading complete source files into memory.
- **Bad rows:** write failed validations to `rejected_rows` with their original payload, rule, and reason. Rejected silent dropping because it hides data-quality issues.
- **Attribution:** use the latest matched lead campaign for a phone at or before the order timestamp. The source has no order-to-lead key, so this explicit last-lead rule is more defensible than inventing a direct link.
- **Campaign names:** normalize case and whitespace, and keep dated name-change events. Historical UTM names remain valid aliases after a rebrand.
- **Order timestamps:** use `order_ts` as the incremental change timestamp because the supplied store schema has no separate `updated_at` field.

## 6. Assumptions

- Naive timestamps are IST; all timestamps are converted to UTC before comparisons.
- Large integer money values at or above 100,000 represent paise and are converted to rupees.
- An order is net revenue only if its status is neither cancelled nor returned.
- CAC uses ad spend divided by distinct customers with positive net revenue; ROAS uses net revenue divided by ad spend.
- A CRM lead with no valid phone can still be retained, but it cannot link to a customer. Orders without a valid phone are also retained as unmatched.
- Campaign matching is normalized exact matching against current and historical campaign names. Ambiguous name collisions resolve by campaign ID until a managed crosswalk exists.

## 7. Known limits and unfinished items

- The fixtures contain 15 campaigns, 302 CRM rows, and 181 order snapshots. The brief's larger figures are suggestions; performance at 8,000 leads and 5,000 orders has not been benchmarked.
- The order source has no true `updated_at`; a late update whose `order_ts` is older than the watermark could be missed.
- Phone-based attribution can misattribute shared phone numbers or customers with multiple campaign touches.
- The Flask ads endpoint and all records are synthetic; no production credentials or customer data are included.
- The cron schedule is a checked-in example and runner, not an active schedule on the reviewer's machine. The reviewer must install the cron entry locally.
- The five-minute video walkthrough is not included in the repository; it must be recorded separately if required for submission.

## 8. What I would do next

1. Ask the store source for a dedicated update timestamp and use it as the incremental cursor.
2. Benchmark the suggested data volume and tune chunk sizes and database indexes.
3. Replace phone-only attribution with a source-provided order-to-lead key or a governed attribution crosswalk.
4. Install the cron entry in the deployment environment and monitor its run status and freshness warnings.
5. Record the required five-minute video showing architecture, first run, idempotent rerun, one rejected row, control totals, and one improvement.

## Sample control totals and queries

The actual run totals and rejected-row summary are in [reports/README.md](reports/README.md). The checklist is in [docs/ASSESSMENT_CHECKLIST.md](docs/ASSESSMENT_CHECKLIST.md).

Campaign summary query:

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
