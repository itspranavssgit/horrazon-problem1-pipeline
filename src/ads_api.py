"""Tiny paginated ads API. Run with: python -m src.ads_api"""
import json, os, random
from pathlib import Path
from flask import Flask, jsonify, request

app = Flask(__name__)
DATA = Path(__file__).resolve().parents[1] / "sources" / "ads.json"
calls = 0

@app.get("/ads")
def ads():
    global calls
    calls += 1
    # Deterministic transient failures exercise the client's retry path.
    if calls == 3 or calls % 20 == 0:
        return jsonify(error="temporary upstream failure"), random.choice([429, 500])
    rows = json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else []
    since = request.args.get("updated_after")
    if since: rows = [r for r in rows if r["updated_at"] > since]
    page = max(1, request.args.get("page", 1, type=int))
    size = min(100, max(1, request.args.get("page_size", 100, type=int)))
    return jsonify(rows=rows[(page-1)*size:page*size], page=page, page_size=size,
                   has_more=page*size < len(rows))

if __name__ == "__main__": app.run(host="0.0.0.0", port=5001)
