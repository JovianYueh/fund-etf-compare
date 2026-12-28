import json
import os
import shutil
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PRICES_PATH = DATA_DIR / "prices.json"
FUNDS_PATH = DATA_DIR / "funds.json"

ETF_SYMBOLS = [
    "0050.TW", "006208.TW", "00692.TW", "00850.TW", "0056.TW", "00878.TW",
    "00919.TW", "00929.TW", "00940.TW", "00713.TW", "00881.TW", "00895.TW",
    "00679B.TW", "00937B.TW", "00980A.TW", "00981A.TW", "00982A.TW",
    "DIA", "VOO", "SPY", "IVV", "QQQ", "QQQM", "VTI", "SCHD", "VIG",
    "SPLG", "SMH", "SOXX", "XLV", "XLK", "TLT", "AGG", "BND", "GLD",
    "JEPI", "JEPQ",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json,text/plain,*/*",
}


def load_existing_json(path: Path) -> dict:
    if not path.exists():
        return {"updatedAt": None, "items": {}}
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        if isinstance(data, dict) and isinstance(data.get("items"), dict):
            return data
    except Exception as exc:
        print(f"[WARN] Existing {path.name} is invalid JSON ({exc}), starting empty fallback.")
    return {"updatedAt": None, "items": {}}


def atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        shutil.move(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)


def fetch_yahoo_series(symbol: str, retries: int = 3) -> dict | None:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {"range": "3y", "interval": "1d", "events": "div,splits"}

    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, params=params, headers=HEADERS, timeout=20)
            if resp.status_code in (429, 500, 502, 503, 504):
                wait = 2 * attempt
                print(f"[RETRY] {symbol} HTTP {resp.status_code}, sleep {wait}s...")
                time.sleep(wait)
                continue
            resp.raise_for_status()
            payload = resp.json()

            result = (payload.get("chart") or {}).get("result") or []
            if not result:
                return None
            r0 = result[0]
            timestamps = r0.get("timestamp") or []
            quote = ((r0.get("indicators") or {}).get("quote") or [{}])[0]
            adj_quote = ((r0.get("indicators") or {}).get("adjclose") or [{}])[0]

            closes = quote.get("close") or []
            adj_closes = adj_quote.get("adjclose") or closes

            series = []
            for ts, c, ac in zip(timestamps, closes, adj_closes):
                if c is None:
                    continue
                date_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
                series.append({
                    "date": date_str,
                    "close": round(float(c), 4),
                    "adjClose": round(float(ac if ac is not None else c), 4),
                })

            if len(series) < 5:
                print(f"[WARN] {symbol} too few points ({len(series)}), skipping.")
                return None

            return {
                "asOf": series[-1]["date"],
                "series": series,
            }
        except Exception as exc:
            wait = 2 * attempt
            print(f"[WARN] {symbol} attempt {attempt}/{retries} failed: {exc}")
            if attempt < retries:
                time.sleep(wait)
    return None


def validate_entry(entry: dict | None) -> bool:
    if not isinstance(entry, dict):
        return False
    series = entry.get("series")
    if not isinstance(series, list) or len(series) < 5:
        return False
    last = series[-1]
    return bool(last.get("date")) and last.get("close") is not None


def main() -> None:
    existing_prices = load_existing_json(PRICES_PATH)
    existing_items = existing_prices.get("items") or {}

    merged_items = dict(existing_items)
    success_count = 0
    fallback_count = 0

    for symbol in ETF_SYMBOLS:
        fetched = fetch_yahoo_series(symbol)
        if validate_entry(fetched):
            merged_items[symbol] = fetched
            success_count += 1
        else:
            fallback_count += 1
            if symbol in existing_items:
                print(f"[KEEP] {symbol} failed, keeping previous valid snapshot.")
            else:
                print(f"[MISS] {symbol} failed and no previous snapshot exists.")
        time.sleep(0.35)

    min_required = max(1, int(len(ETF_SYMBOLS) * 0.5))
    if success_count < min_required:
        print(
            f"[ABORT] Only {success_count}/{len(ETF_SYMBOLS)} symbols succeeded "
            f"(threshold {min_required}). Keeping {PRICES_PATH.name} untouched."
        )
        return

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    new_prices = {
        "updatedAt": now_iso,
        "items": merged_items,
    }
    atomic_write_json(PRICES_PATH, new_prices)

    existing_funds = load_existing_json(FUNDS_PATH)
    if FUNDS_PATH.exists() and not existing_funds.get("items"):
        print("[KEEP] funds.json appears empty/corrupted, leaving it untouched.")

    print(
        f"[DONE] Updated {success_count} symbols, kept {fallback_count} fallbacks. "
        f"updatedAt={now_iso}"
    )


if __name__ == "__main__":
    main()
