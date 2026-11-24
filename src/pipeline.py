"""Incremental, idempotent ETL from ads API, CRM CSVs and store JSON to PostgreSQL."""
from __future__ import annotations
import argparse, csv, json, os, time, uuid
from itertools import islice
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import requests
import ijson
import psycopg
from psycopg.types.json import Jsonb
from .cleaning import ALLOWED_STATUSES, campaign_name, email_valid, is_fresh, latest, money, parse_timestamp, phone, status

ROOT=Path(__file__).resolve().parents[1]
DB=os.getenv("DATABASE_URL","postgresql://meridian:meridian@localhost:5432/meridian")
API=os.getenv("ADS_API_URL","http://localhost:5001/ads")

def extract_ads(since=None, session=requests):
    rows=[]; page=1
    while True:
        for attempt in range(5):
            try:
                response=session.get(API,params={"page":page,"page_size":100,"updated_after":since},timeout=10)
                if response.status_code in (429,500,502,503): raise requests.HTTPError(str(response.status_code))
                response.raise_for_status(); body=response.json(); break
            except Exception:
                if attempt==4: raise
                time.sleep(0.15*(attempt+1))
        rows.extend(body["rows"])
        if not body["has_more"]: return rows
        page+=1

def reject(cur, run, source, key, rule, reason, original):
    cur.execute("INSERT INTO mart.rejected_rows(run_id,source,record_key,rule_name,reason,original_data) VALUES(%s,%s,%s,%s,%s,%s)",
                (run,source,str(key) if key is not None else None,rule,reason,Jsonb(original)))

def money_total(values):
    total=Decimal("0")
    for value in values:
        try: total += money(value)
        except (ValueError, TypeError): pass
    return total

def batches(iterator, size=500):
    """Yield bounded CSV batches so source files are consumed incrementally."""
    while batch := list(islice(iterator, size)):
        yield batch

def ad_day(value):
    if len(value)==10 and value[4:5]=="-": return date.fromisoformat(value)
    return datetime.strptime(value,"%d/%m/%Y").date()

def run_pipeline(backfill_start=None, backfill_end=None):
    backfill=backfill_start is not None or backfill_end is not None
    if backfill and (backfill_start is None or backfill_end is None or backfill_start>backfill_end):
        raise ValueError("backfill requires a valid inclusive start and end date")
    run=uuid.uuid4(); started=time.time()
    with psycopg.connect(DB) as conn:
      with conn.cursor() as cur:
        cur.execute("SELECT source,watermark,loaded_files FROM mart.source_state")
        state={r[0]:r[1:] for r in cur.fetchall()}
        cur.execute("INSERT INTO mart.pipeline_runs(run_id,started_at,status) VALUES(%s,now(),'running')",(run,))
        try:
          ads=extract_ads(None if backfill else (state.get("ads",(None,[]))[0].isoformat() if state.get("ads",(None,))[0] else None))
          if backfill:
            ads=[row for row in ads if backfill_start<=ad_day(row["date"])<=backfill_end]
          files=sorted((ROOT/"sources"/"crm").glob("leads_*.csv")); done=set(state.get("crm",(None,[]))[1] or [])
          new_files=files if backfill else [f for f in files if f.name not in done]
          lastlead={}; crm_rows_read=0
          for f in new_files:
            with f.open(encoding="utf-8-sig",newline="") as stream:
              reader=csv.DictReader(stream)
              for batch in batches(reader):
                if backfill:
                  selected=[]
                  for row in batch:
                    try: event_day=parse_timestamp(row["created_at"]).date()
                    except Exception: selected.append(row); continue
                    if backfill_start<=event_day<=backfill_end: selected.append(row)
                  batch=selected
                  if not batch: continue
                for row in batch:
                  r=dict(row); lastlead[r["lead_id"]]=(r,f.name); crm_rows_read+=1
                cur.executemany("INSERT INTO raw.crm(run_id,source_file,payload) VALUES(%s,%s,%s)",
                                [(run,f.name,Jsonb(dict(row))) for row in batch])
          storefile=ROOT/"sources"/"store"/"orders.json"
          ordermap={}; order_rows_read=0; order_input_total=Decimal("0")
          watermark=None if backfill else state.get("orders",(None,))[0]
          # ijson streams one order object at a time; retain only the latest snapshot per key.
          if storefile.exists():
            with storefile.open("rb") as stream:
              for order in ijson.items(stream,"item"):
                try: stamp=parse_timestamp(order["order_ts"])
                except Exception: stamp=None
                if watermark and stamp and stamp<=watermark: continue
                if backfill and stamp and not (backfill_start<=stamp.date()<=backfill_end): continue
                order_rows_read+=1; order_input_total+=money_total([order.get("total_amount")])
                cur.execute("INSERT INTO raw.orders(run_id,payload) VALUES(%s,%s)",(run,Jsonb(order)))
                key=order["order_id"]
                previous=ordermap.get(key)
                if previous is None or (stamp is not None and stamp>parse_timestamp(previous["order_ts"])): ordermap[key]=order
          for r in ads: cur.execute("INSERT INTO raw.ads(run_id,payload) VALUES(%s,%s)",(run,Jsonb(r)))
          ads_latest=latest(ads,"campaign_id") if False else ads
          # Choose newest version per campaign and date.
          chosen={}
          for r in ads:
            key=(r["campaign_id"],ad_day(r["date"]))
            if key not in chosen or r["updated_at"]>chosen[key]["updated_at"]: chosen[key]=r
          ad_rejected=0; loaded_ads=0; ads_accepted=Decimal("0")
          for (cid,day),r in chosen.items():
            try:
              spend=money(r["spend"]); impressions=int(r["impressions"]); clicks=int(r["clicks"])
              if spend<0: raise ValueError("spend is negative")
              if impressions<0: raise ValueError("impressions is negative")
              if clicks<0: raise ValueError("clicks is negative")
              if clicks>impressions: raise ValueError("clicks exceed impressions")
              ts=parse_timestamp(r["updated_at"]); clean=campaign_name(r["campaign_name"])
              cur.execute("INSERT INTO staging.ads VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(campaign_id,date) DO UPDATE SET spend=excluded.spend,impressions=excluded.impressions,clicks=excluded.clicks,updated_at=excluded.updated_at,campaign_name=excluded.campaign_name,run_id=excluded.run_id WHERE excluded.updated_at>=staging.ads.updated_at",(cid,r["platform"],day,spend,impressions,clicks,ts,clean,run))
              cur.execute("INSERT INTO mart.dim_campaign(campaign_id,platform,clean_name,name_updated_at) VALUES(%s,%s,%s,%s) ON CONFLICT(campaign_id) DO UPDATE SET platform=excluded.platform,clean_name=excluded.clean_name,name_updated_at=excluded.name_updated_at WHERE mart.dim_campaign.name_updated_at IS NULL OR excluded.name_updated_at>=mart.dim_campaign.name_updated_at",(cid,r["platform"],clean,ts))
              cur.execute("SELECT clean_name FROM mart.campaign_name_history WHERE campaign_id=%s AND source_updated_at<%s ORDER BY source_updated_at DESC LIMIT 1",(cid,ts)); prior=cur.fetchone()
              if prior is None or prior[0]!=clean:
                cur.execute("INSERT INTO mart.campaign_name_history(campaign_id,source_updated_at,platform,clean_name,run_id) VALUES(%s,%s,%s,%s,%s) ON CONFLICT(campaign_id,source_updated_at) DO UPDATE SET platform=excluded.platform,clean_name=excluded.clean_name,run_id=excluded.run_id",(cid,ts,r["platform"],clean,run))
              cur.execute("INSERT INTO mart.fact_ad_spend_daily VALUES(%s,%s,%s,%s,%s) ON CONFLICT(campaign_id,ad_date) DO UPDATE SET spend=excluded.spend,impressions=excluded.impressions,clicks=excluded.clicks",(cid,day,spend,impressions,clicks)); loaded_ads+=1
              ads_accepted+=spend
            except Exception as e: reject(cur,run,"ads",cid,"ads_validity",str(e),r); ad_rejected+=1
          # Leads deduplicated by lead_id, then validated and linked. Unmatched valid leads remain in fact.
          lead_rejected=0; loaded_leads=0; dup_leads=crm_rows_read-len(lastlead)
          unmatched={"crm":{"customer":0,"campaign":0},"store":{"customer":0,"campaign":0}}
          for lid,(r,f) in lastlead.items():
            try:
              ph=phone(r.get("phone")); em=(r.get("email") or "").strip().lower(); created=parse_timestamp(r["created_at"])
              if r.get("phone") and ph is None: raise ValueError("phone_invalid")
              if not email_valid(em): raise ValueError("email_invalid")
              camp=campaign_name(r.get("utm_campaign")); cur.execute("SELECT campaign_id FROM (SELECT campaign_id FROM mart.dim_campaign WHERE clean_name=%s UNION SELECT campaign_id FROM mart.campaign_name_history WHERE clean_name=%s) matched ORDER BY campaign_id LIMIT 1",(camp,camp)); found=cur.fetchone(); cid=found[0] if found else None
              if not ph: unmatched["crm"]["customer"]+=1
              if cid is None: unmatched["crm"]["campaign"]+=1
              customer=None
              if ph:
                cur.execute("INSERT INTO mart.dim_customer(phone) VALUES(%s) ON CONFLICT(phone) DO NOTHING",(ph,)); cur.execute("SELECT customer_id FROM mart.dim_customer WHERE phone=%s",(ph,)); customer=cur.fetchone()[0]
              cur.execute("INSERT INTO staging.leads VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(lead_id) DO NOTHING",(lid,r.get("name"),ph,em,camp,created,f,run))
              cur.execute("INSERT INTO mart.fact_leads VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(lead_id) DO UPDATE SET customer_id=excluded.customer_id,campaign_id=excluded.campaign_id,created_at=excluded.created_at,name=excluded.name,email=excluded.email,campaign_matched=excluded.campaign_matched",(lid,customer,cid,created,r.get("name"),em,cid is not None)); loaded_leads+=1
            except Exception as e: reject(cur,run,"crm",lid,"lead_validity",str(e),r); lead_rejected+=1
          # Order snapshots deduplicate by id (latest timestamp); cancellation/return produce zero net revenue.
          order_rejected=0; loaded_orders=0; dup_orders=order_rows_read-len(ordermap); orders_accepted=Decimal("0")
          for oid,r in ordermap.items():
            try:
              ts=parse_timestamp(r["order_ts"]); st=status(r["status"]); ph=phone(r.get("customer_phone",r.get("phone_number")))
              cur.execute("SELECT order_ts FROM mart.fact_orders WHERE order_id=%s",(oid,)); prior_order=cur.fetchone()
              if prior_order and prior_order[0]>ts:
                dup_orders+=1
                continue
              if st not in ALLOWED_STATUSES: raise ValueError("status_not_allowed")
              if not r.get("items"): raise ValueError("items_missing")
              items=[]; item_total=Decimal("0")
              for item in r["items"]:
                qty=int(item["qty"]); unit=money(item["unit_price"])
                if qty<=0: raise ValueError("quantity_not_positive")
                items.append((item["sku"],qty,unit)); item_total+=qty*unit
              total=money(r["total_amount"])
              if abs(total-item_total)>Decimal("1"): raise ValueError("order_total_mismatch")
              customer=None
              if ph:
                cur.execute("INSERT INTO mart.dim_customer(phone) VALUES(%s) ON CONFLICT(phone) DO NOTHING",(ph,)); cur.execute("SELECT customer_id FROM mart.dim_customer WHERE phone=%s",(ph,)); customer=cur.fetchone()[0]
              else: unmatched["store"]["customer"]+=1
              cur.execute("SELECT campaign_id FROM mart.fact_leads WHERE customer_id=%s AND campaign_id IS NOT NULL AND created_at<=%s ORDER BY created_at DESC LIMIT 1",(customer,ts)); attributed=cur.fetchone(); campaign_id=attributed[0] if attributed else None
              if campaign_id is None: unmatched["store"]["campaign"]+=1
              net=Decimal("0.00") if st in ("CANCELLED","RETURNED") else total
              cur.execute("INSERT INTO staging.orders VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(order_id) DO UPDATE SET phone=excluded.phone,order_ts=excluded.order_ts,status=excluded.status,payment_mode=excluded.payment_mode,total_amount=excluded.total_amount,items=excluded.items,run_id=excluded.run_id",(oid,ph,ts,st,r.get("payment_mode"),total,Jsonb(r["items"]),run))
              cur.execute("INSERT INTO mart.fact_orders VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(order_id) DO UPDATE SET customer_id=excluded.customer_id,campaign_id=excluded.campaign_id,order_ts=excluded.order_ts,status=excluded.status,payment_mode=excluded.payment_mode,total_amount=excluded.total_amount,net_revenue=excluded.net_revenue,customer_matched=excluded.customer_matched",(oid,customer,campaign_id,ts,st,r.get("payment_mode"),total,net,customer is not None))
              cur.execute("DELETE FROM mart.fact_order_items WHERE order_id=%s",(oid,))
              for no,(sku,qty,unit) in enumerate(items,1): cur.execute("INSERT INTO mart.fact_order_items VALUES(%s,%s,%s,%s,%s)",(oid,no,sku,qty,unit))
              loaded_orders+=1; orders_accepted+=total
            except Exception as e: reject(cur,run,"store",oid,"order_validity",str(e),r); order_rejected+=1
          # State advances monotonically only after a successful transactional load.
          max_ad=max((parse_timestamp(r["updated_at"]) for r in ads),default=state.get("ads",(None,))[0])
          max_order=max((parse_timestamp(r["order_ts"]) for r in ordermap.values()),default=state.get("orders",(None,))[0])
          if not backfill:
            for source,wm,loaded in (("ads",max_ad,None),("crm",None,sorted(done|{f.name for f in new_files})),("orders",max_order,None)):
              cur.execute("INSERT INTO mart.source_state(source,watermark,loaded_files) VALUES(%s,%s,%s) ON CONFLICT(source) DO UPDATE SET watermark=COALESCE(excluded.watermark,mart.source_state.watermark),loaded_files=excluded.loaded_files",(source,wm,loaded or []))
          rows_read={"ads":len(ads),"crm":crm_rows_read,"store":order_rows_read}
          loaded={"ads":loaded_ads,"crm":loaded_leads,"store":loaded_orders}
          rejected={"ads":ad_rejected,"crm":lead_rejected,"store":order_rejected}
          dups={"ads":len(ads)-len(chosen),"crm":dup_leads,"store":dup_orders}
          # Batch-level control totals: raw incoming value versus deduplicated,
          # validated value accepted from this run (not the cumulative mart).
          totals={
            "ads": {"input_value":str(money_total(r.get("spend") for r in ads)),
                    "accepted_value":str(ads_accepted)},
            "store": {"input_value":str(order_input_total),
                      "accepted_value":str(orders_accepted)}
          }
          cur.execute("UPDATE mart.pipeline_runs SET ended_at=now(),rows_read=%s,rows_loaded=%s,rows_rejected=%s,duplicates_removed=%s,totals=%s,unmatched=%s,status='succeeded' WHERE run_id=%s",(Jsonb(rows_read),Jsonb(loaded),Jsonb(rejected),Jsonb(dups),Jsonb(totals),Jsonb(unmatched),run))
          print(json.dumps({"run_id":str(run),"rows_read":rows_read,"rows_loaded":loaded,"rows_rejected":rejected,"duplicates_removed":dups,"unmatched":unmatched,"totals":totals},indent=2))
        except Exception as exc:
          cur.execute("UPDATE mart.pipeline_runs SET ended_at=now(),status='failed',error=%s WHERE run_id=%s",(str(exc),run)); raise
    return str(run)

def check_freshness(max_age_hours=24):
    now=datetime.now(timezone.utc)
    table_by_source={"ads":"raw.ads","crm":"raw.crm","store":"raw.orders"}
    results=[]
    with psycopg.connect(DB) as conn:
      with conn.cursor() as cur:
        for source,table in table_by_source.items():
          cur.execute(f"SELECT max(loaded_at) FROM {table}")
          last_loaded=cur.fetchone()[0]
          fresh=is_fresh(last_loaded,now,max_age_hours)
          results.append({"source":source,"last_loaded_at":last_loaded.isoformat() if last_loaded else None,
                          "status":"fresh" if fresh else "stale","warning":None if fresh else
                          ("no rows have been loaded" if last_loaded is None else f"last load exceeds {max_age_hours} hours")})
    print(json.dumps({"checked_at":now.isoformat(),"max_age_hours":max_age_hours,"sources":results},indent=2))
    return all(item["status"]=="fresh" for item in results)

def main():
    parser=argparse.ArgumentParser(); parser.add_argument("--init",action="store_true",help="create schemas and tables")
    parser.add_argument("--check-freshness",action="store_true",help="warn if a source has not loaded recently")
    parser.add_argument("--max-age-hours",type=int,default=24,help="freshness threshold (default: 24 hours)")
    parser.add_argument("--backfill",nargs=2,type=date.fromisoformat,metavar=("START","END"),help="reload an inclusive ISO date range (YYYY-MM-DD)")
    args=parser.parse_args()
    if args.backfill and args.backfill[0]>args.backfill[1]: parser.error("backfill START must not be after END")
    if args.max_age_hours < 1: parser.error("--max-age-hours must be at least 1")
    if args.check_freshness:
      if not check_freshness(args.max_age_hours): raise SystemExit(1)
      return
    if args.init:
      with psycopg.connect(DB) as conn: conn.execute((ROOT/"sql"/"schema.sql").read_text())
    run_pipeline(*(args.backfill or (None,None)))
if __name__=="__main__": main()
