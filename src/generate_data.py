"""Create deterministic, synthetic API/CRM/store inputs with assessment defects."""
from __future__ import annotations
import csv, json, random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "sources"
CAMPAIGN_THEMES = ("Summer Edit", "Festive Finds", "Everyday Essentials")
CAMPAIGNS = [(f"cmp{i:03}", f"{CAMPAIGN_THEMES[i % len(CAMPAIGN_THEMES)]} {i:02}",
              ["meta", "google"][i % 2]) for i in range(1, 16)]


def generate(seed=731, days=30):
    rng = random.Random(seed)
    (SOURCES / "crm").mkdir(parents=True, exist_ok=True)
    (SOURCES / "store").mkdir(parents=True, exist_ok=True)
    ads = []
    start = date(2026, 10, 1)
    for d in range(days):
        day = start + timedelta(days=d)
        for n, (cid, name, platform) in enumerate(CAMPAIGNS):
            updated = datetime.combine(day, datetime.min.time(), timezone.utc) + timedelta(hours=23)
            display_name=(name+" Rebranded") if cid=="cmp001" and d>=15 else (name.upper()+" " if d%4==0 else name)
            row = dict(campaign_id=cid, campaign_name=display_name,
                       platform=platform, date=day.strftime("%d/%m/%Y") if d % 2 else day.isoformat(),
                       spend=f"₹{rng.randint(500, 5000):,}.50" if (d+n)%31 == 0 else str(rng.randint(500, 5000)),
                       impressions=rng.randint(1000, 9000), clicks=rng.randint(30, 700),
                       updated_at=updated.isoformat())
            ads.append(row)
            if d == 5 and n == 0:
                corrected = row.copy(); corrected["spend"] = "₹1,250.50"
                corrected["updated_at"] = (updated + timedelta(hours=2)).isoformat()
                ads.append(corrected)
            if d == 7 and n == 1: row["clicks"] = row["impressions"] + 2

    leads = []
    names = ["Aarav Sharma", "மீனா", "अनन्या", "Rahul Nair", "രാധ"]
    for i in range(1, 301):
        cid, name, _ = CAMPAIGNS[(i-1) % len(CAMPAIGNS)]
        rawphone = f"+91 {rng.randint(6000000000, 9999999999)}"
        if i % 5 == 0: rawphone = "0" + rawphone[-10:]
        if i % 13 == 0: rawphone = ""  # missing phone
        email = f"lead{i}@example.com" if i % 17 else "INVALID EMAIL"
        campaign = name if i % 9 else "Unknown Campaign"
        created=datetime(2026,10,1)+timedelta(days=i%days)
        created_text=created.strftime("%d-%m-%Y %H:%M:%S") if i%2 else created.strftime("%Y-%m-%d %H:%M:%S")
        leads.append([f"lead{i:04}", names[i % len(names)], rawphone, email, campaign, created_text])
    # Duplicate ID in a second daily file.
    leads.append(leads[0].copy())
    crm_written=0
    for day in range(days):
        rows = [x for x in leads if int(x[0][4:]) % days == day]
        if day == 0: rows.append(leads[-1])
        path = SOURCES / "crm" / f"leads_2026{10+(day>=31):02d}{(day%31)+1:02d}.csv"
        with path.open("w", encoding="utf-8-sig" if day == 0 else "utf-8", newline="") as f:
            w = csv.writer(f); w.writerow(["lead_id","name","phone","email","utm_campaign","created_at"]); w.writerows(rows)
            crm_written += len(rows)

    orders = []
    for i in range(1, 181):
        ph = leads[(i-1) % len(leads)][2] or f"+91 {rng.randint(6000000000, 9999999999)}"
        qty = rng.randint(1, 3); unit = rng.choice([499, 799, 1299])
        total = qty * unit
        if i % 29 == 0: total = 129900
        base_ts = datetime(2026,10,1,tzinfo=timezone.utc)+timedelta(days=i%days)
        if i % 2 == 0: base_ts = base_ts.astimezone(__import__("zoneinfo").ZoneInfo("Asia/Kolkata"))
        order_status=("CANCELED" if (i//23)%2 else "CANCELLED") if i%23==0 else ("RETURNED" if i%31==0 else "DELIVERED")
        record = {"order_id":f"ord{i:05}", "customer_phone":ph, "order_ts":base_ts.isoformat(),
                  "status":order_status,
                  "payment_mode":["UPI","CARD","COD"][i%3], "total_amount":total,
                  "items":[{"sku":f"SKU-{i%20:02}","qty":str(qty),"unit_price":unit}]}
        if i%11==0: record["phone_number"] = record.pop("customer_phone")
        orders.append(record)
        if i == 2:
            later=record.copy(); later["status"]="RETURNED"; later["order_ts"]=(datetime.fromisoformat(record["order_ts"])+timedelta(days=2)).isoformat(); orders.append(later)
    (SOURCES / "ads.json").write_text(json.dumps(ads, ensure_ascii=False, indent=2), encoding="utf-8")
    (SOURCES / "store" / "orders.json").write_text(json.dumps(orders, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ads":len(ads),"leads":crm_written,"orders":len(orders)}

if __name__ == "__main__": print(json.dumps(generate(), indent=2))
