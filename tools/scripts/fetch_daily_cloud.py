# -*- coding: utf-8 -*-
"""Cloud fetch for GitHub Actions using Eastmoney's public K-line API.

- 主数据源：东方财富 push2his 日线（前复权），同时返回交易所口径涨跌幅/换手率。
- 腾讯接口在部分网络环境会触发 WAF，仅作为备用。
- 成交量统一换算为"股"，与历史 baostock 数据一致；amount 单位为元。
- Requests run in a small thread pool so the first run finishes in minutes.
"""
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"
DAILY.mkdir(parents=True, exist_ok=True)

FIELDS = ["date", "code", "open", "high", "low", "close", "preclose", "volume",
          "amount", "adjustflag", "turn", "pctChg", "tradestatus", "isST"]

END = datetime.now().strftime("%Y-%m-%d")
_local = threading.local()
STOCK_NAMES = {}


def normalize_code(raw):
    """Accept 600000.SH / .SH600000 / sh.600000 and return sh.600000."""
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    if len(digits) != 6:
        return ""
    return ("sh." if digits[0] == "6" else "sz.") + digits


def session():
    if not hasattr(_local, "s"):
        s = requests.Session()
        s.headers.update({"User-Agent": "Mozilla/5.0"})
        _local.s = s
    return _local.s


def fetch_one(bs_code):
    """bs_code looks like sh.600000 or sz.000001."""
    out = DAILY / f"ts_code={bs_code}.parquet"
    count = 10 if (out.exists() and os.environ.get("QB_FORCE_FULL") != "1") else 70
    secid = ("1." if bs_code.startswith("sh.") else "0.") + bs_code.split(".")[1]
    url = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=" + secid +
           "&klt=101&fqt=1&fields1=f1,f2,f3&"
           "fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
           f"&end=20500101&lmt={count}"
           "&ut=fa5fd1943c7b386f172d6893dbfba10b")

    rows = None
    for attempt in (1, 2, 3):
        try:
            j = session().get(url, timeout=15).json()
            src = (j.get("data") or {}).get("klines") or []
            rows = [line.split(",") for line in src if line]
            break
        except Exception:
            if attempt < 3:
                time.sleep(1.0 * attempt)
            else:
                return ("error", bs_code, "request failed")

    if not rows:
        return ("skip", bs_code, "")

    recs = []
    is_st = 1 if "ST" in STOCK_NAMES.get(bs_code, "").upper() else 0
    for r in rows:
        if len(r) < 9:
            continue
        try:
            date, op, close, high, low = r[0], float(r[1]), float(r[2]), float(r[3]), float(r[4])
            vol_lots = float(r[5]) or 0.0
            amount = float(r[6]) if r[6] else vol_lots * 100.0 * close
            pct = float(r[8]) if r[8] else 0.0          # 交易所口径涨跌幅
            turn = float(r[10]) if len(r) > 10 and r[10] else 0.0
            pre = round(close / (1 + pct / 100.0), 2) if pct > -99 else close
        except Exception:
            continue
        recs.append([date, bs_code, op, high, low, close, pre,
                     vol_lots * 100.0, amount, 3, turn, pct, 1, is_st])

    if not recs:
        return ("skip", bs_code, "")

    new_df = pd.DataFrame(recs, columns=FIELDS)
    new_df["date"] = pd.to_datetime(new_df["date"])
    if out.exists() and os.environ.get("QB_FORCE_FULL") != "1":
        try:
            old_df = pd.read_parquet(out)
            old_df = old_df[old_df["date"] < new_df["date"].min()]
            new_df = pd.concat([old_df, new_df], ignore_index=True)
        except Exception:
            pass
    new_df.drop_duplicates(subset=["date"], keep="last").to_parquet(out, index=False)
    return ("ok", bs_code, "inc" if count == 10 else "full")


def main():
    stock_df = pd.read_parquet(ROOT / "data" / "meta" / "stock_list.parquet")
    codes = stock_df.loc[stock_df["is_main"], "ts_code"].tolist()
    bs_codes = [c for c in (normalize_code(x) for x in codes) if c]
    global STOCK_NAMES
    name_col = next((c for c in ("name", "code_name") if c in stock_df.columns), None)
    names = (stock_df[name_col].astype(str) if name_col
             else pd.Series([""] * len(stock_df)))
    STOCK_NAMES = dict(zip(
        [normalize_code(x) for x in stock_df["ts_code"]], names.tolist()))
    print(f"stocks: {len(bs_codes)}", flush=True)
    print(f"full: 70 bars | incremental: 10 bars | end: {END}", flush=True)

    updated = skipped = errors = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(fetch_one, code) for code in bs_codes]
        for i, fut in enumerate(as_completed(futures), 1):
            status, code, detail = fut.result()
            if status == "ok":
                updated += 1
            elif status == "skip":
                skipped += 1
            else:
                errors += 1
                print(f"  FAIL {code}: {detail}", flush=True)
            if i % 250 == 0:
                print(f"  ...{i}/{len(bs_codes)} updated={updated} "
                      f"skipped={skipped} err={errors}", flush=True)

    print(f"\n=== done: updated={updated} skipped={skipped} errors={errors} ===", flush=True)
    files = list(DAILY.glob("ts_code=*.parquet"))
    print(f"cached files: {len(files)}", flush=True)
    for f in files[:3]:
        df = pd.read_parquet(f)
        print(f"  {f.name}: {len(df)} rows, latest={df['date'].max().date()}", flush=True)


if __name__ == "__main__":
    main()
