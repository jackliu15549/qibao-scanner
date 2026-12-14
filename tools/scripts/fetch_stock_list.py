# -*- coding: utf-8 -*-
"""Phase 1a：拉取全市场股票列表（含退市 D / 暂停 P），落盘 data/meta/stock_list.parquet"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from zz_client import ZzClient, DATA

FIELDS = "ts_code,name,exchange,list_status,symbol,market"

with ZzClient() as z:
    # 分状态拉取：L 在市 / D 退市 / P 暂停（zzshare 文档说 P 可能返回空表，实测为准）
    frames = {}
    for status in ("L", "D", "P"):
        try:
            df = z.call("stock_basic", exchange="ALL", list_status=status,
                        fields=FIELDS)
            frames[status] = df
            print(f"status={status}: {len(df)} rows")
        except Exception as e:
            print(f"status={status}: FAIL {type(e).__name__}: {e}")
            frames[status] = pd.DataFrame()

all_df = pd.concat(frames.values(), ignore_index=True)
# 主板过滤：00 打头（深）/ 60 打头（沪）
all_df["is_main"] = all_df["ts_code"].str.match(r"^(00|60)\d{4}\.(SZ|SH)$")
main_df = all_df[all_df["is_main"]].copy()
main_df.to_parquet(DATA / "meta" / "stock_list.parquet", index=False)

print(f"\n=== total={len(all_df)}, main_board(00/60)={len(main_df)} ===")
print(main_df["list_status"].value_counts().to_string())
print(f"saved: {DATA / 'meta' / 'stock_list.parquet'}")
