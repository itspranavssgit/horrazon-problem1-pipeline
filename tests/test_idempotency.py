"""Postgres integration idempotency test; enabled when TEST_DATABASE_URL is set."""
import os, pytest
from pathlib import Path

@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="set TEST_DATABASE_URL for Postgres integration")
def test_two_runs_are_idempotent(monkeypatch):
    import psycopg
    from src import pipeline
    db=os.environ["TEST_DATABASE_URL"]; monkeypatch.setattr(pipeline,"DB",db)
    with psycopg.connect(db) as conn: conn.execute((Path(__file__).parents[1]/"sql"/"schema.sql").read_text())
    with psycopg.connect(db) as conn:
        conn.execute("TRUNCATE mart.fact_order_items,mart.fact_orders,mart.fact_leads,mart.fact_ad_spend_daily,mart.dim_customer,mart.dim_campaign,staging.orders,staging.leads,staging.ads,mart.rejected_rows,mart.source_state,raw.ads,raw.crm,raw.orders CASCADE")
    pipeline.run_pipeline()
    query="SELECT (SELECT count(*) FROM mart.fact_ad_spend_daily),(SELECT count(*) FROM mart.fact_leads),(SELECT count(*) FROM mart.fact_orders),(SELECT coalesce(sum(spend),0) FROM mart.fact_ad_spend_daily),(SELECT coalesce(sum(net_revenue),0) FROM mart.fact_orders)"
    with psycopg.connect(db) as conn: first=conn.execute(query).fetchone()
    pipeline.run_pipeline()
    with psycopg.connect(db) as conn:
        second=conn.execute(query).fetchone()
        assert first == second
        assert conn.execute("SELECT count(*) FROM mart.pipeline_runs WHERE status='succeeded'").fetchone()[0] >= 2
