import json
import urllib.request
from datetime import datetime, timezone

SYMBOLS = ["00919.TW", "0050.TW"]
result = {
    "updatedAt": datetime.now(timezone.utc).isoformat(),
    "items": {},
}

for sym in SYMBOLS:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=6mo&interval=1d"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    chart = (payload.get("chart") or {}).get("result") or []
    if not chart:
        raise RuntimeError(f"Empty chart result for {sym}: {payload}")

    r0 = chart[0]
    timestamps = r0.get("timestamp") or []
    quote = ((r0.get("indicators") or {}).get("quote") or [{}])[0]
    closes = quote.get("close") or []
    adj_list = (r0.get("indicators") or {}).get("adjclose") or []
    adj_closes = adj_list[0].get("adjclose") if adj_list else closes

    series = []
    for ts, close, adj in zip(timestamps, closes, adj_closes):
        if close is None:
            continue
        dt = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
        series.append({"date": dt, "close": close, "adjClose": adj if adj is not None else close})

    if not series:
        raise RuntimeError(f"No valid series points for {sym}")

    result["items"][sym] = {
        "currency": (r0.get("meta") or {}).get("currency", "TWD"),
        "asOf": series[-1]["date"],
        "series": series,
    }

with open("data/prices.json", "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)
print(f"Wrote {len(result['items'])} symbols to data/prices.json")
