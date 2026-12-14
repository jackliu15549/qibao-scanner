# -*- coding: utf-8 -*-
"""分钟数据缓存：对全部龙头候选拉首板日+后7交易日 5min K 线，落盘 data/min5/min5_cache.parquet
- 一次网络拉取，之后所有参数扫描零网络开销
- 长表：ts_code, first_date, date, time, open, high, low, close, volume, amount
"""
import socket
import sys
import time
from pathlib import Path

import baostock as bs
import pandas as pd

socket.setdefaulttimeout(60)
ROOT = Path(__file__).resolve().parents[2]

cands = pd.read_parquet(ROOT / "data" / "events" / "candidates_filtered.parquet")
cands["date"] = pd.to_datetime(cands["date"])
keys = cands[["ts_code", "date"]].drop_duplicates()
print(f"candidates={len(cands)}, unique events={len(keys)}")

FIELDS = "date,time,code,open,high,low,close,volume,amount"
CACHE = ROOT / "data" / "min5" / "min5_cache.parquet"

lg = bs.login()
rows = []
fails = []
# 断点续传：已在缓存中的事件跳过
existing = set()
if CACHE.exists():
    old = pd.read_parquet(CACHE)
    existing = set(zip(old["ts_code"], old["first_date"]))
    print(f"resume: {len(existing)} events already cached")

for i, (_, row) in enumerate(keys.iterrows(), 1):
    if (row["ts_code"], row["date"]) in existing:
        continue
    code = ("sh." if row["ts_code"].endswith(".SH") else "sz.") + row["ts_code"][:6]
    d0 = row["date"]
    daily = pd.read_parquet(ROOT / "data" / f"daily/ts_code={code}.parquet")
    daily["date"] = pd.to_datetime(daily["date"])
    if "tradestatus" in daily.columns:
        daily = daily[pd.to_numeric(daily["tradestatus"], errors="coerce").fillna(1) == 1]
    idx = daily.index[daily["date"] == d0]
    if len(idx) == 0:
        fails.append((row["ts_code"], str(d0), "首板日不在日线面板"))
        continue
    pos = idx[0]
    window_dates = daily["date"].iloc[pos: pos + 8].tolist()
    mins = None
    for attempt in (1, 2, 3):  # 限流重试，指数退避
        try:
            rs = bs.query_history_k_data_plus(
                code, FIELDS,
                start_date=window_dates[0].strftime("%Y-%m-%d"),
                end_date=window_dates[-1].strftime("%Y-%m-%d"),
                frequency="5", adjustflag="3")
            mrows = []
            while (rs.error_code == "0") and rs.next():
                mrows.append(rs.get_row_data())
            if rs.error_code != "0":
                raise RuntimeError(f"baostock err {rs.error_code}: {rs.error_msg}")
            if mrows:
                mins = pd.DataFrame(mrows, columns=FIELDS.split(","))
                break
            if attempt < 3:
                time.sleep(2 * attempt)  # 退避 2s/4s
        except Exception as e:
            if attempt == 3:
                fails.append((row["ts_code"], str(d0), f"{type(e).__name__}: {e}"))
            time.sleep(2 * attempt)
    if mins is None:
        fails.append((row["ts_code"], str(d0), "三次尝试均空/失败"))
        continue
    mins["ts_code"] = row["ts_code"]
    mins["first_date"] = d0
    mins["date"] = pd.to_datetime(mins["date"])
    mins["volume"] = pd.to_numeric(mins["volume"])
    mins["low"] = pd.to_numeric(mins["low"])
    mins["close"] = pd.to_numeric(mins["close"])
    mins["open"] = pd.to_numeric(mins["open"])
    mins["high"] = pd.to_numeric(mins["high"])
    mins["amount"] = pd.to_numeric(mins["amount"])
    rows.append(mins)

    if i % 200 == 0:
        print(f"  ...{i}/{len(keys)}, cached_events={len(rows)}, fails={len(fails)}",
              flush=True)
    time.sleep(0.5)  # 防限流放慢
bs.logout()

cache = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
if CACHE.exists():
    old = pd.read_parquet(CACHE)
    cache = pd.concat([old, cache], ignore_index=True)
    cache = cache.drop_duplicates(subset=["ts_code", "date", "time"])
CACHE.parent.mkdir(parents=True, exist_ok=True)
cache.to_parquet(CACHE, index=False)
print(f"\n=== 分钟缓存累计 {len(cache)} 行, {cache['ts_code'].nunique()} 股, "
      f"{(cache['first_date'].dt.year.value_counts().sort_index().to_dict())} -> {CACHE} ===")
if fails:
    import json
    (ROOT / "data" / "trash").mkdir(exist_ok=True)
    (ROOT / "data" / "trash" / "min5_cache_failed.json").write_text(
        json.dumps(fails, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"失败 {len(fails)} 条已归档")
