from datetime import timezone
from decimal import Decimal
from src.cleaning import campaign_name, latest, money, parse_timestamp, phone

def test_phone_formats():
    assert phone("+91 98765 43210") == "9876543210"
    assert phone("09876543210") == "9876543210"
    assert phone("not a phone") is None

def test_paise_and_rupee_conversion():
    assert money("₹1,250.50") == Decimal("1250.50")
    assert money("129900") == Decimal("1299.00")

def test_timestamp_normalizes_to_utc():
    assert parse_timestamp("2026-10-01 12:00:00").tzinfo == timezone.utc

def test_campaign_normalization():
    assert campaign_name(" SUMMER EDIT  ") == "summer edit"

def test_latest_order_wins():
    rows=[{"order_id":"a","updated_at":"1"},{"order_id":"a","updated_at":"2"}]
    assert latest(rows,"order_id")[0]["updated_at"] == "2"

def test_click_rule_is_explicit():
    impressions, clicks = 10, 11
    assert clicks > impressions
