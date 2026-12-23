import json
import time
from datetime import datetime, timezone
from pathlib import Path
import urllib.request

FUNDS = {
    "FUND_AB_TECH_A": (["B03,009"], "USD"),
    "FUND_AB_HEALTH_A": (["B03,044"], "USD"),
    "FUND_ALLIANZ_TW_TECH": (["A36004"], "TWD"),
    "FUND_ALLIANZ_TW_DAM": (["A36001"], "TWD"),
    "FUND_AB_US_GROWTH_A": (["B03,029"], "USD"),
    "FUND_ALLIANZ_INC_AT": (["B20,074"], "USD"),
    "FUND_AB_US_GROWTH_AP": (["B030870", "B03,087"], "USD"),
    "FUND_AB_MULTI_AI": (["A2UJZHX"], "USD"),
    "FUND_ALLIANZ_INC_AM": (["B20,073"], "USD"),
    "FUND_JPM_MULTI_USDH": (["B080291"], "USD"),
}

OUT_PATH = Path("data/funds.json")


def fetch_fund_history(cnyes_id: str, start_at: int, by: str = "d"):
    encoded_id = cnyes_id.replace(",", "%2C")
    url = (
        f"https://fund.api.cnyes.com/fund/api/v1/funds/{encoded_id}"
        f"/history/performance?by={by}&startAt={start_at}"
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Origin": "https://fund.cnyes.com",
            "Referer": "https://fund.cnyes.com/",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    items = payload.get("items") or {}
    perfs = items.get("performance") or []
    dates = items.get("tradeDate") or []
    if not perfs or not dates or len(perfs) != len(dates):
        return []

    by_date = {}
    for ts, perf in zip(dates, perfs):
        if perf is None:
            continue
        try:
            perf_val = float(perf)
            ts_int = int(ts)
        except (TypeError, ValueError):
            continue
        date_str = datetime.fromtimestamp(ts_int, tz=timezone.utc).strftime("%Y-%m-%d")
        idx_val = round(100.0 * (1.0 + perf_val / 100.0), 4)
        by_date[date_str] = {"date": date_str, "close": idx_val, "adjClose": idx_val}

    return [by_date[d] for d in sorted(by_date.keys())]


def merge_series(prev_series, new_series):
    merged = {}
    for row in prev_series or []:
        if isinstance(row, dict) and row.get("date"):
            merged[row["date"]] = row
    for row in new_series or []:
        if isinstance(row, dict) and row.get("date"):
            merged[row["date"]] = row
    return [merged[d] for d in sorted(merged.keys())]


def main():
    existing = {}
    if OUT_PATH.exists():
        existing = json.loads(OUT_PATH.read_text(encoding="utf-8"))

    existing_items = existing.get("items") if isinstance(existing.get("items"), dict) else {}
    now_tw = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    start_at = int(time.time()) - 6 * 365 * 86400
    new_items = dict(existing_items)
    ok_count = 0

    for key, (id_candidates, currency) in FUNDS.items():
        prev_entry = new_items.get(key) if isinstance(new_items.get(key), dict) else {}
        prev_series = prev_entry.get("series") if isinstance(prev_entry.get("series"), list) else []

        best_series = []
        best_mode = "d"
        best_id = id_candidates[0]

        for cid in id_candidates:
            for mode in ("d", "w", "m"):
                try:
                    series = fetch_fund_history(cid, start_at=start_at, by=mode)
                except Exception:
                    series = []
                if len(series) > len(best_series):
                    best_series = series
                    best_mode = mode
                    best_id = cid
                if len(best_series) >= 30:
                    break
                time.sleep(0.25)
            if len(best_series) >= 30:
                break

        if best_series:
            combined = merge_series(prev_series, best_series)
            if len(prev_series) >= 30 and len(best_series) < 10:
                print(
                    f"[KEEP_LONG] {key} ({best_id}): api={len(best_series)} pts, keep={len(prev_series)} pts"
                )
                continue

            new_items[key] = {
                "currency": prev_entry.get("currency") or currency,
                "inceptionFrom": combined[0]["date"],
                "asOf": combined[-1]["date"],
                "series": combined,
            }
            ok_count += 1
            tag = " [SHORT_HISTORY]" if len(combined) < 30 else ""
            print(
                f"[OK:{best_mode}] {key} ({best_id}): {len(combined)} pts "
                f"({combined[0]['date']} ~ {combined[-1]['date']}){tag}"
            )
        elif prev_series:
            new_items[key] = {
                "currency": prev_entry.get("currency") or currency,
                "inceptionFrom": prev_series[0].get("date", ""),
                "asOf": prev_series[-1].get("date", ""),
                "series": prev_series,
            }
            print(f"[KEEP] {key}: empty response, keep {len(prev_series)} pts")
        else:
            print(f"[EMPTY] {key}: no data")
        time.sleep(0.4)

    output = {
        "updatedAt": now_tw,
        "items": new_items,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Done. Updated {ok_count}/{len(FUNDS)} funds -> {OUT_PATH}")


if __name__ == "__main__":
    main()
