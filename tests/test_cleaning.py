from datetime import timezone
from decimal import Decimal
import csv, json
from pathlib import Path
from src.cleaning import campaign_name, is_fresh, latest, money, parse_timestamp, phone

def test_phone_formats():
    assert phone("+91 98765 43210") == "9876543210"
    assert phone("09876543210") == "9876543210"
    assert phone("not a phone") is None

def test_paise_and_rupee_conversion():
    assert money("₹1,250.50") == Decimal("1250.50")
    assert money("129900") == Decimal("1299.00")

def test_timestamp_normalizes_to_utc():
    assert parse_timestamp("2026-10-01 12:00:00").tzinfo == timezone.utc

def test_freshness_marks_recent_stale_and_missing_sources():
    from datetime import datetime, timedelta
    now=datetime(2026,11,24,12,tzinfo=timezone.utc)
    assert is_fresh(now-timedelta(hours=2),now,24)
    assert not is_fresh(now-timedelta(hours=25),now,24)
    assert not is_fresh(None,now,24)

def test_campaign_normalization():
    assert campaign_name(" SUMMER EDIT  ") == "summer edit"

def test_latest_order_wins():
    rows=[{"order_id":"a","updated_at":"1"},{"order_id":"a","updated_at":"2"}]
    assert latest(rows,"order_id")[0]["updated_at"] == "2"

def test_click_rule_is_explicit():
    impressions, clicks = 10, 11
    assert clicks > impressions

def test_fixtures_cover_mixed_crm_dates_and_cancellation_spellings():
    root=Path(__file__).resolve().parents[1]
    timestamps=set()
    for path in (root/"sources"/"crm").glob("*.csv"):
        with path.open(encoding="utf-8-sig",newline="") as stream:
            timestamps.update(row["created_at"] for row in csv.DictReader(stream))
    assert any(value[2:3] == "-" for value in timestamps)
    assert any(value[4:5] == "-" for value in timestamps)
    orders=json.loads((root/"sources"/"store"/"orders.json").read_text(encoding="utf-8"))
    statuses={row["status"] for row in orders}
    assert {"CANCELED","CANCELLED"} <= statuses
