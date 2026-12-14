# -*- coding: utf-8 -*-
"""权威首板事件表构建：日线反推涨停（权威口径）+ zzshare 封板信息 enrichment
- 涨停判定：主板非ST：close >= round(preclose*1.1, 2)；ST：close >= round(preclose*1.05, 2)
- 首板判定：当日涨停 且 前5个交易日无涨停（排除连板）
- zzshare uplimit 表 enrichment：封板时间/连板描述/题材（按 date+code 匹配，缺失留空）
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"

stock_df = pd.read_parquet(ROOT / "data" / "meta" / "stock_list.parquet")
main_codes = stock_df.loc[stock_df["is_main"], "ts_code"].tolist()
bs_prefix = {c: ("sh." if c.endswith(".SH") else "sz.") + c[:6] for c in main_codes}

# zzshare enrichment（去重后首板表 + 题材映射）
zz = pd.read_parquet(ROOT / "data" / "events" / "first_limit_with_plates.parquet")
zz["code6"] = zz["stock_code"].str.zfill(6)
zz_enrich = zz[["date1", "code6", "up_limit_time", "up_limit_desc",
                "up_limit_type", "plate_codes"]].copy()

all_rows = []
for i, (ts_code, bs_code) in enumerate(bs_prefix.items(), 1):
    f = DAILY / f"ts_code={bs_code}.parquet"
    if not f.exists():
        continue
    df = pd.read_parquet(f)
    df = df.dropna(subset=["close", "preclose"])
    # 排除停牌日（tradestatus 归一化后为 int64：1=交易 0=停牌）
    ts_num = pd.to_numeric(df["tradestatus"], errors="coerce").fillna(1)
    df = df[ts_num == 1]
    df["date"] = pd.to_datetime(df["date"])
    df["is_st"] = pd.to_numeric(df["isST"], errors="coerce").fillna(0).astype(int)
    close = pd.to_numeric(df["close"])
    preclose = pd.to_numeric(df["preclose"])
    # 涨停价：非ST 10%，ST 5%
    limit_px = (preclose * 1.1).round(2)
    limit_px = limit_px.where(df["is_st"] != 1, (preclose * 1.05).round(2))
    df["is_limit"] = close >= (limit_px - 0.011)

    # 首板：当日涨停 且 往前 5 个交易日无涨停
    is_limit_arr = df["is_limit"].to_numpy()
    first_arr = []
    for j in range(len(df)):
        if not is_limit_arr[j]:
            first_arr.append(False)
            continue
        prev = is_limit_arr[max(0, j - 5):j]
        first_arr.append(not prev.any())
    df["is_first"] = first_arr

    flt = df[df["is_first"]].copy()
    if len(flt) > 0:
        flt["ts_code"] = ts_code
        flt["code6"] = ts_code[:6]
        cols = ["ts_code", "code6", "date", "close", "preclose",
                "volume", "amount", "is_st"]
        all_rows.append(flt[cols])

    if i % 500 == 0:
        print(f"  ...{i}/{len(bs_prefix)}", flush=True)

events = pd.concat(all_rows, ignore_index=True)
events["date_str"] = events["date"].dt.strftime("%Y-%m-%d")
events = events.merge(zz_enrich, left_on=["date_str", "code6"], right_on=["date1", "code6"],
                      how="left")
events = events.drop(columns=["date1", "up_limit_desc"], errors="ignore")
events.rename(columns={"up_limit_time": "zz_up_limit_time",
                       "up_limit_type": "zz_up_limit_type",
                       "plate_codes": "zz_plate_codes"}, inplace=True)
events = events.sort_values(["date", "ts_code"]).reset_index(drop=True)

out = ROOT / "data" / "events" / "first_limit_authoritative.parquet"
events.to_parquet(out, index=False)
print(f"\n=== 权威首板事件 {len(events)} 条 -> {out} ===")
print(events["date"].dt.year.value_counts().sort_index().to_string())
enrich_hit = events["zz_up_limit_time"].notna().sum()
print(f"zzshare 封板信息命中率: {enrich_hit}/{len(events)} ({enrich_hit/len(events)*100:.0f}%)")
