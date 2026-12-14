# -*- coding: utf-8 -*-
"""Cloud fetch for GitHub Actions using Tencent's public K-line API.

- Stocks without a cached parquet file fetch the last 70 days (full enough for MACD/MA20).
- Stocks with a cached parquet file fetch only the last 10 days (incremental).
- Requests run in a small thread pool so the first run finishes in minutes.

Note: baostock history queries return no rows from GitHub Actions runners,
so daily bars come from web.ifzq.gtimg.cn (the same source used for live K-line)
while the stock list still comes from baostock.
"""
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
    count = 10 if out.exists() else 70
    tcode = bs_code.replace(".", "")
    url = ("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param="
           f"{tcode},day,,,{count},qfq")

    rows = None
    for attempt in (1, 2):
        try:
            j = session().get(url, timeout=12).json()
            node = j.get("data", {}).get(tcode, {})
            src = node.get("qfqday") or node.get("day") or []
            rows = [list(r) for r in src if len(r) >= 6]
            break
        except Exception:
            if attempt == 1:
                time.sleep(1.5)
            else:
                return ("error", bs_code, "request failed")

    if not rows:
        return ("skip", bs_code, "")

    recs = []
    prev = None
    is_st = 1 if "ST" in STOCK_NAMES.get(bs_code, "").upper() else 0
    for r in rows:
        date, op, close, high, low, vol = r[:6]
        pre = prev if prev is not None else close
        try:
            pct = round((float(close) / float(pre) - 1) * 100, 2) if float(pre) else 0.0
        except Exception:
            pct = 0.0
        # Tencent kline volume is in lots (100 shares); amount in yuan.
        amount = float(vol) * 100.0 * float(close)
        recs.append([date, bs_code, float(op), float(high), float(low), float(close),
                     float(pre), float(vol), amount, 3, 0.0, pct, 1, is_st])
        prev = close

    new_df = pd.DataFrame(recs, columns=FIELDS)
    new_df["date"] = pd.to_datetime(new_df["date"])
    if out.exists():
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
