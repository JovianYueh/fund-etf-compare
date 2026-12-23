import datetime as dt
import json
import os
import urllib.parse
import urllib.request

SYMBOLS = [
    # 台股 ETF
    "0050.TW", "006208.TW", "00692.TW", "00850.TW",
    "0056.TW", "00878.TW", "00919.TW", "00929.TW", "00940.TW", "00713.TW",
    "00881.TW", "00895.TW", "00679B.TW", "00937B.TW",
    # 台股主動式 ETF（視 Yahoo Finance 支援度自動寫入或略過）
    "00980A.TW", "00981A.TW", "00982A.TW",
    # 美股 ETF（含 DIA）
    "DIA", "VOO", "SPY", "IVV", "QQQ", "QQQM", "VTI",
    "SCHD", "VIG", "SPLG", "SMH", "SOXX", "XLV", "XLK",
    "TLT", "AGG", "BND", "GLD", "JEPI", "JEPQ",
]

RANGE = "3y"
INTERVAL = "1d"
OUT_PATH = os.path.join("data", "prices.json")


def fetch_symbol(symbol: str) -> dict | None:
    encoded = urllib.parse.quote(symbol, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?range={RANGE}&interval={INTERVAL}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        print(f"[WARN] {symbol}: fetch failed ({exc})")
        return None

    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        print(f"[WARN] {symbol}: empty chart result")
        return None

    entry = result[0]
    timestamps = entry.get("timestamp") or []
    quote = ((entry.get("indicators") or {}).get("quote") or [{}])[0]
    adj_quote = ((entry.get("indicators") or {}).get("adjclose") or [{}])[0]

    closes = quote.get("close") or []
    adj_closes = adj_quote.get("adjclose") or closes

    series = []
    for ts, c, ac in zip(timestamps, closes, adj_closes):
        if c is None:
            continue
        date_str = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).strftime("%Y-%m-%d")
        series.append({
            "date": date_str,
            "close": round(float(c), 4),
            "adjClose": round(float(ac if ac is not None else c), 4),
        })

    if not series:
        print(f"[WARN] {symbol}: no valid series")
        return None

    return {
        "asOf": series[-1]["date"],
        "series": series,
    }


def main() -> None:
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    items = {}
    for sym in SYMBOLS:
        data = fetch_symbol(sym)
        if data:
            items[sym] = data
            print(f"[OK] {sym}: {len(data['series'])} rows (asOf {data['asOf']})")

    output = {
        "updatedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "items": items,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"[DONE] wrote {len(items)} symbols to {OUT_PATH}")


if __name__ == "__main__":
    main()
