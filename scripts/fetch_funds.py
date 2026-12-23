import json
import time
from datetime import datetime, timezone
from pathlib import Path
import urllib.request

FUNDS = {
    "FUND_AB_TECH_A": "B03,009",
    "FUND_AB_HEALTH_A": "B03,044",
    "FUND_ALLIANZ_TW_TECH": "A36004",
    "FUND_ALLIANZ_TW_DAM": "A36001",
    "FUND_AB_US_GROWTH_A": "B03,029",
    "FUND_ALLIANZ_INC_AT": "B20,074",
    "FUND_AB_US_GROWTH_AP": "B030870",
    "FUND_AB_MULTI_AI": "A2UJZHX",
    "FUND_ALLIANZ_INC_AM": "B20,073",
    "FUND_JPM_MULTI_USDH": "B080291",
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

    series = []
    for ts, perf in zip(dates, perfs):
        if perf is None:
            continue
        date_str = datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d")
        idx_val = round(100.0 * (1.0 + float(perf) / 100.0), 4)
        series.append({"date": date_str, "close": idx_val, "adjClose": idx_val})
    return series


def main():
    existing = {}
    if OUT_PATH.exists():
        existing = json.loads(OUT_PATH.read_text(encoding="utf-8"))

    # 約 3 年前起算；若某檔較短或無日線，會自動 fallback 週線
    start_at = int(time.time()) - 3 * 365 * 86400
    result = dict(existing)
    ok_count = 0

    for key, cnyes_id in FUNDS.items():
        try:
            series = fetch_fund_history(cnyes_id, start_at=start_at, by="d")
            mode = "d"
            if not series:
                series = fetch_fund_history(cnyes_id, start_at=start_at, by="w")
                mode = "w"
            if series:
                result[key] = series
                ok_count += 1
                print(f"[OK:{mode}] {key} ({cnyes_id}): {len(series)} pts")
            else:
                print(f"[SKIP] {key} ({cnyes_id}): empty response, keep existing")
        except Exception as e:
            print(f"[ERR] {key} ({cnyes_id}): {e}, keep existing")
        time.sleep(0.5)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Done. Updated {ok_count}/{len(FUNDS)} funds -> {OUT_PATH}")


if __name__ == "__main__":
    main()
