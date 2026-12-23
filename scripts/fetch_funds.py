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
    "FUND_AB_US_GROWTH_AP": (["B03,087", "B030870"], "USD"),
    "FUND_AB_MULTI_AI": (["A2UJZHX"], "USD"),
    "FUND_ALLIANZ_INC_AM": (["B20,073"], "USD"),
    "FUND_JPM_MULTI_USDH": (["B080291"], "USD"),
}

OUT_PATH = Path("data/funds.json")
WINDOW_YEARS = 3
MIN_VALID_POINTS = 30


def three_years_ago_start_at() -> tuple[int, str]:
    now_tw = datetime.now(timezone.utc).astimezone()
    try:
        start_dt = now_tw.replace(year=now_tw.year - WINDOW_YEARS)
    except ValueError:
        start_dt = now_tw.replace(year=now_tw.year - WINDOW_YEARS, day=28)
    start_dt = start_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    return int(start_dt.timestamp()), start_dt.strftime("%Y-%m-%d")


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


def main():
    existing = {}
    if OUT_PATH.exists():
        try:
            existing = json.loads(OUT_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    existing_items = existing.get("items") if isinstance(existing.get("items"), dict) else {}
    start_at, base_start_date = three_years_ago_start_at()

    new_items = {}
    ok_count = 0
    latest_dates = []

    for key, (id_candidates, currency) in FUNDS.items():
        prev_entry = existing_items.get(key) if isinstance(existing_items.get(key), dict) else {}
        prev_series = prev_entry.get("series") if isinstance(prev_entry.get("series"), list) else []
        prev_filtered = [row for row in prev_series if row.get("date", "") >= base_start_date] or prev_series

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
                if len(best_series) >= MIN_VALID_POINTS:
                    break
                time.sleep(0.25)
            if len(best_series) >= MIN_VALID_POINTS:
                break

        filtered_new = [row for row in best_series if row["date"] >= base_start_date] if best_series else []

        # 防覆蓋：新抓的點數太少且舊資料明顯更長時，保留舊序列，不讓 1 筆抽風把線圖洗掉
        if len(filtered_new) >= MIN_VALID_POINTS or (filtered_new and not prev_filtered):
            first_date = filtered_new[0]["date"]
            last_date = filtered_new[-1]["date"]
            new_items[key] = {
                "currency": currency,
                "baseStartDate": base_start_date,
                "inceptionFrom": first_date,
                "asOf": last_date,
                "series": filtered_new,
            }
            latest_dates.append(last_date)
            ok_count += 1
            print(f"[OK:{best_mode}] {key} ({best_id}): {len(filtered_new)} pts ({first_date} ~ {last_date})")
        elif prev_filtered:
            first_date = prev_filtered[0].get("date", "")
            last_date = prev_filtered[-1].get("date", "")
            new_items[key] = {
                "currency": prev_entry.get("currency") or currency,
                "baseStartDate": base_start_date,
                "inceptionFrom": first_date,
                "asOf": last_date,
                "series": prev_filtered,
            }
            if last_date:
                latest_dates.append(last_date)
            print(
                f"[KEEP_LONG] {key} ({best_id}): api={len(filtered_new)} pts, "
                f"keep={len(prev_filtered)} pts (asOf={last_date})"
            )
        else:
            new_items[key] = {
                "currency": currency,
                "baseStartDate": base_start_date,
                "inceptionFrom": None,
                "asOf": None,
                "series": [],
            }
            print(f"[EMPTY] {key}: no data")
        time.sleep(0.4)

    real_latest_date = max(latest_dates) if latest_dates else None

    output = {
        "mode": "original_currency_3y_base",
        "baseStartDate": base_start_date,
        "latestDataDate": real_latest_date,
        "updatedAt": real_latest_date,
        "items": new_items,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Done. Updated {ok_count}/{len(FUNDS)} funds | latestDataDate={real_latest_date}")


if __name__ == "__main__":
    main()
