CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS mart;
CREATE TABLE IF NOT EXISTS mart.pipeline_runs (
 run_id UUID PRIMARY KEY, started_at TIMESTAMPTZ NOT NULL, ended_at TIMESTAMPTZ,
 rows_read JSONB NOT NULL DEFAULT '{}', rows_loaded JSONB NOT NULL DEFAULT '{}',
 rows_rejected JSONB NOT NULL DEFAULT '{}', duplicates_removed JSONB NOT NULL DEFAULT '{}',
 totals JSONB NOT NULL DEFAULT '{}', unmatched JSONB NOT NULL DEFAULT '{}', status TEXT NOT NULL, error TEXT
);
ALTER TABLE mart.pipeline_runs ADD COLUMN IF NOT EXISTS unmatched JSONB NOT NULL DEFAULT '{}';
CREATE TABLE IF NOT EXISTS raw.ads (id BIGSERIAL PRIMARY KEY, run_id UUID, loaded_at TIMESTAMPTZ DEFAULT now(), payload JSONB NOT NULL);
CREATE TABLE IF NOT EXISTS raw.crm (id BIGSERIAL PRIMARY KEY, run_id UUID, loaded_at TIMESTAMPTZ DEFAULT now(), source_file TEXT, payload JSONB NOT NULL);
CREATE TABLE IF NOT EXISTS raw.orders (id BIGSERIAL PRIMARY KEY, run_id UUID, loaded_at TIMESTAMPTZ DEFAULT now(), payload JSONB NOT NULL);
CREATE TABLE IF NOT EXISTS staging.ads (campaign_id TEXT, platform TEXT, date DATE, spend NUMERIC(14,2), impressions BIGINT, clicks BIGINT, updated_at TIMESTAMPTZ, campaign_name TEXT, run_id UUID, PRIMARY KEY(campaign_id,date));
CREATE TABLE IF NOT EXISTS staging.leads (lead_id TEXT PRIMARY KEY, name TEXT, phone TEXT, email TEXT, utm_campaign TEXT, created_at TIMESTAMPTZ, source_file TEXT, run_id UUID);
CREATE TABLE IF NOT EXISTS staging.orders (order_id TEXT PRIMARY KEY, phone TEXT, order_ts TIMESTAMPTZ, status TEXT, payment_mode TEXT, total_amount NUMERIC(14,2), items JSONB, run_id UUID);
CREATE TABLE IF NOT EXISTS mart.dim_campaign (campaign_id TEXT PRIMARY KEY, platform TEXT NOT NULL, clean_name TEXT NOT NULL, name_updated_at TIMESTAMPTZ);
ALTER TABLE mart.dim_campaign ADD COLUMN IF NOT EXISTS name_updated_at TIMESTAMPTZ;
CREATE TABLE IF NOT EXISTS mart.campaign_name_history (
 campaign_id TEXT NOT NULL REFERENCES mart.dim_campaign, source_updated_at TIMESTAMPTZ NOT NULL,
 platform TEXT NOT NULL, clean_name TEXT NOT NULL, run_id UUID NOT NULL,
 PRIMARY KEY(campaign_id,source_updated_at)
);
CREATE TABLE IF NOT EXISTS mart.fact_ad_spend_daily (campaign_id TEXT REFERENCES mart.dim_campaign, ad_date DATE, spend NUMERIC(14,2), impressions BIGINT, clicks BIGINT, PRIMARY KEY(campaign_id,ad_date));
CREATE TABLE IF NOT EXISTS mart.dim_customer (customer_id BIGSERIAL PRIMARY KEY, phone TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS mart.fact_leads (lead_id TEXT PRIMARY KEY, customer_id BIGINT REFERENCES mart.dim_customer, campaign_id TEXT REFERENCES mart.dim_campaign, created_at TIMESTAMPTZ NOT NULL, name TEXT, email TEXT, campaign_matched BOOLEAN NOT NULL);
CREATE TABLE IF NOT EXISTS mart.fact_orders (order_id TEXT PRIMARY KEY, customer_id BIGINT REFERENCES mart.dim_customer, campaign_id TEXT REFERENCES mart.dim_campaign, order_ts TIMESTAMPTZ NOT NULL, status TEXT NOT NULL, payment_mode TEXT, total_amount NUMERIC(14,2) NOT NULL, net_revenue NUMERIC(14,2) NOT NULL, customer_matched BOOLEAN NOT NULL);
CREATE TABLE IF NOT EXISTS mart.fact_order_items (order_id TEXT REFERENCES mart.fact_orders ON DELETE CASCADE, item_no INT, sku TEXT, qty INT, unit_price NUMERIC(14,2), PRIMARY KEY(order_id,item_no));
CREATE TABLE IF NOT EXISTS mart.rejected_rows (id BIGSERIAL PRIMARY KEY, run_id UUID, source TEXT NOT NULL, record_key TEXT, rule_name TEXT NOT NULL, reason TEXT NOT NULL, original_data JSONB NOT NULL, created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE IF NOT EXISTS mart.source_state (source TEXT PRIMARY KEY, watermark TIMESTAMPTZ, loaded_files TEXT[] NOT NULL DEFAULT '{}');
