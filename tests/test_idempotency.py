"""Postgres integration idempotency test; enabled when TEST_DATABASE_URL is set."""
import os, pytest
from pathlib import Path
from datetime import date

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
    with psycopg.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM mart.fact_leads WHERE campaign_id='cmp001'").fetchone()[0] > 0
    pipeline.run_pipeline()
    with psycopg.connect(db) as conn:
        second=conn.execute(query).fetchone()
        assert first == second
        assert conn.execute("SELECT count(*) FROM mart.pipeline_runs WHERE status='succeeded'").fetchone()[0] >= 2
        state_before=conn.execute("SELECT source,watermark,loaded_files FROM mart.source_state ORDER BY source").fetchall()
    pipeline.run_pipeline(backfill_start=date(2026,10,1),backfill_end=date(2026,10,30))
    with psycopg.connect(db) as conn:
        assert conn.execute(query).fetchone() == first
        assert conn.execute("SELECT source,watermark,loaded_files FROM mart.source_state ORDER BY source").fetchall() == state_before
        history=conn.execute("SELECT campaign_id,clean_name FROM mart.campaign_name_history WHERE campaign_id='cmp001' ORDER BY source_updated_at").fetchall()
        assert len(history)==2
        assert history[0][1] != history[1][1]
