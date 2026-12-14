# -*- coding: utf-8 -*-
"""Cloud fetch for GitHub Actions.

- Stocks without a cached parquet file fetch the last 60 days (full enough for MACD/MA20).
- Stocks with a cached parquet file fetch only the last 7 days (incremental).
- Fetching is parallelised with a small process pool so the first run finishes in minutes.
"""
import socket
import time
from datetime import datetime, timedelta
from multiprocessing import Pool
from pathlib import Path

import baostock as bs
import pandas as pd

socket.setdefaulttimeout(90)
ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"
DAILY.mkdir(parents=True, exist_ok=True)

FIELDS = ("date,code,open,high,low,close,preclose,volume,amount,"
          "adjustflag,turn,pctChg,tradestatus,isST")
NUM_COLS = ["open", "high", "low", "close", "preclose", "volume", "amount",
            "turn", "pctChg", "adjustflag", "tradestatus", "isST"]

END = datetime.now().strftime("%Y-%m-%d")
START_FULL = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")
START_INC = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")


def init_worker():
    """Each process owns its own baostock connection."""
    socket.setdefaulttimeout(90)
    bs.login()


def fetch_one(code):
    out = DAILY / f"ts_code={code}.parquet"
    start = START_INC if out.exists() else START_FULL
    rows = None
    for attempt in (1, 2):
        try:
            rs = bs.query_history_k_data_plus(
                code, FIELDS, start_date=start, end_date=END,
                frequency="d", adjustflag="3")
            rows = []
            while (rs.error_code == "0") and rs.next():
                rows.append(rs.get_row_data())
            break
        except Exception as e:
            if attempt == 1:
                time.sleep(2)
            else:
                return ("error", code, str(e))

    if not rows:
        return ("skip", code, "")

    new_df = pd.DataFrame(rows, columns=FIELDS.split(","))
    new_df["date"] = pd.to_datetime(new_df["date"])
    for c in NUM_COLS:
        if c in new_df.columns:
            new_df[c] = pd.to_numeric(new_df[c], errors="coerce")

    if out.exists():
        try:
            old_df = pd.read_parquet(out)
            old_df = old_df[old_df["date"] < new_df["date"].min()]
            new_df = pd.concat([old_df, new_df], ignore_index=True)
        except Exception:
            pass
    new_df.drop_duplicates(subset=["date"], keep="last").to_parquet(out, index=False)
    return ("ok", code, start)


def main():
    stock_df = pd.read_parquet(ROOT / "data" / "meta" / "stock_list.parquet")
    codes = stock_df.loc[stock_df["is_main"], "ts_code"].tolist()
    bs_codes = [("sh." if c.endswith(".SH") else "sz.") + c[:6] for c in codes]
    print(f"stocks: {len(bs_codes)}", flush=True)
    print(f"full: {START_FULL}..{END} | incremental: {START_INC}..{END}", flush=True)

    updated = skipped = errors = 0
    with Pool(processes=6, initializer=init_worker) as pool:
        for i, (status, code, detail) in enumerate(
                pool.imap_unordered(fetch_one, bs_codes, chunksize=4), 1):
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
