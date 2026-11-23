# Problem 1 assessment checklist

Track each item as not started, in progress, or complete. Do not mark work complete until it exists and has been independently checked.

## Inputs and source data

- [ ] Create synthetic assessment data at a manageable scale; use no real customer data or credentials.
- [ ] Ads API returns paginated JSON (page size 100) with campaign, platform, date, spend, impressions, clicks, and updated timestamp.
- [ ] Include corrected campaign/day records with newer timestamps, currency-formatted spend, mixed date formats, inconsistent campaign casing/whitespace, invalid clicks, and occasional 429/500 responses.
- [ ] CRM daily CSV includes repeated lead IDs, varied phone formats, invalid/uppercase emails, unmatched campaign tags, mixed timestamps, missing phones, Hindi/Malayalam names, and a UTF-8 BOM file.
- [ ] Store JSON includes repeated orders with later status, string quantities, paise values, both cancellation spellings, item-total mismatches, renamed phone field, and IST/UTC timestamps.

## Pipeline core

- [ ] Separate raw (unaltered source plus run ID and load time), staging (typed/cleaned), and final layers.
- [ ] Implement paginated API extraction, retries, and increasing wait between retries.
- [ ] Incremental ads/orders extraction using the last loaded update timestamp; process only unseen CRM files.
- [ ] Make reruns safe with keys/upserts; latest ad/order version wins and repeated lead IDs remain once.
- [ ] Standardize dates/time zones, money without floating point, phone numbers, campaign names, statuses, and renamed fields.
- [ ] Link leads to campaigns and leads/orders to customers by phone; retain unmatched records and count them.
- [ ] Define and apply at least 10 validation rules; send failures to `rejected_rows` with rule, reason, and original data.
- [ ] Include required final entities: `dim_campaign`, `fact_ad_spend_daily`, `dim_customer`, `fact_leads`, `fact_orders`, `fact_order_items`, and the two control tables `rejected_rows` and `pipeline_runs`.
- [ ] Record per-source rows read = loaded + rejected + duplicates removed, and before/after spend or order value; log each run.
- [ ] Verify two runs on the same inputs produce identical row counts and totals.

## Verification and delivery

- [ ] Write at least five unit tests for cleaning, deduplication, parsing, or validation behavior.
- [ ] Write a two-run idempotency test.
- [ ] Produce a control-totals report and rejected-row summary from an actual run.
- [ ] Write README overview, architecture diagram, layer descriptions, exact run/test commands, decisions, assumptions, known limits, and next steps.
- [ ] Record a video of at least 5 minutes: architecture, live run, rerun with unchanged counts, rejected row/control totals, and one improvement.
- [ ] Optional bonus only after the core works: date-range backfill, Docker Compose, schedule, freshness warning, or campaign-name history.
