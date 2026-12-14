# -*- coding: utf-8 -*-
"""Cloud fetch: first run fetches 60 days, subsequent runs fetch last 7 days incrementally.
Designed for GitHub Actions with actions/cache.
"""
import socket
import time
from datetime import datetime, timedelta
from pathlib import Path

import baostock as bs
import pandas as pd

socket.setdefaulttimeout(90)
ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"
DAILY.mkdir(parents=True, exist_ok=True)

stock_df = pd.read_parquet(ROOT / "data" / "meta" / "stock_list.parquet")
codes = stock_df.loc[stock_df["is_main"], "ts_code"].tolist()
bs_codes = [("sh." if c.endswith(".SH") else "sz.") + c[:6] for c in codes]
print(f"stocks: {len(bs_codes)}")

# Check if we have cached data
has_cache = any(DAILY.glob("ts_code=*.parquet"))
if has_cache:
    # Incremental: fetch last 7 days
    END = datetime.now().strftime("%Y-%m-%d")
    START = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    print(f"incremental fetch: {START}..{END}")
else:
    # First run: fetch 60 days (enough for MACD EMA26)
    END = datetime.now().strftime("%Y-%m-%d")
    START = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")
    print(f"first run fetch: {START}..{END}")

FIELDS = ("date,code,open,high,low,close,preclose,volume,amount,"
          "adjustflag,turn,pctChg,tradestatus,isST")

lg = bs.login()
updated = 0
skipped = 0
errors = 0

try:
    for i, code in enumerate(bs_codes, 1):
        out = DAILY / f"ts_code={code}.parquet"
        rows = None
        for attempt in (1, 2):
            try:
                rs = bs.query_history_k_data_plus(
                    code, FIELDS, start_date=START, end_date=END,
                    frequency="d", adjustflag="3")
                rows = []
                while (rs.error_code == "0") and rs.next():
                    rows.append(rs.get_row_data())
                break
            except Exception as e:
                if attempt == 1:
                    time.sleep(3)
                else:
                    print(f"  FAIL {code}: {e}", flush=True)
                    errors += 1

        if rows is not None and len(rows) > 0:
            new_df = pd.DataFrame(rows, columns=FIELDS.split(","))
            new_df["date"] = pd.to_datetime(new_df["date"])
            num_cols = ["open", "high", "low", "close", "preclose",
                        "volume", "amount", "turn", "pctChg",
                        "adjustflag", "tradestatus", "isST"]
            for c in num_cols:
                if c in new_df.columns:
                    new_df[c] = pd.to_numeric(new_df[c], errors="coerce")
            if out.exists():
                old_df = pd.read_parquet(out)
                old_df = old_df[old_df["date"] < new_df["date"].min()]
                combined = pd.concat([old_df, new_df], ignore_index=True)
                combined.to_parquet(out, index=False)
            else:
                new_df.to_parquet(out, index=False)
            updated += 1
        elif rows is not None:
            skipped += 1

        if i % 200 == 0:
            print(f"  ...{i}/{len(bs_codes)} updated={updated} skipped={skipped} err={errors}", flush=True)
        time.sleep(0.2)
finally:
    bs.logout()

print(f"\n=== done: updated={updated} skipped={skipped} errors={errors} ===")

# Verify
sample_files = list(DAILY.glob("ts_code=*.parquet"))[:3]
for f in sample_files:
    df = pd.read_parquet(f)
    print(f"  {f.name}: {len(df)} rows, latest={df['date'].max().date()}")
