# -*- coding: utf-8 -*-
"""Phase 2 依赖：拉取主板个股行业归属区间历史（ths_stock_boards history=True）
- 每只股票一次调用拿全 [time_in, time_out) 区间
- 落盘 data/meta/board_members.parquet（长表：stock_code, plate_code, plate_name, time_in, time_out）
- 断点续传：data/meta/_board_progress.json
"""
import json
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from zz_client import ZzClient, DATA

stock_df = pd.read_parquet(DATA / "meta" / "stock_list.parquet")
codes = stock_df.loc[stock_df["is_main"], "ts_code"].tolist()

PROGRESS = DATA / "meta" / "_board_progress.json"
rows = []
if PROGRESS.exists():
    done = set(json.loads(PROGRESS.read_text(encoding="utf-8"))["done"])
else:
    done = set()
todo = [c for c in codes if c not in done]
print(f"main board: {len(codes)}, todo: {len(todo)}")

with ZzClient() as z:
    for i, code in enumerate(todo, 1):
        try:
            res = z.call("ths_stock_boards", stock_code=code,
                        kind="industry", date="2026-12-11", history=True)
            items = res["items"] if isinstance(res, dict) else res
            for it in items or []:
                rows.append({
                    "stock_code": code,
                    "plate_code": it.get("plate_code"),
                    "plate_name": it.get("plate_name"),
                    "time_in": it.get("time_in"),
                    "time_out": it.get("time_out"),
                    "membership_coverage_start": it.get("membership_coverage_start"),
                })
            done.add(code)
        except Exception as e:
            print(f"  FAIL {code}: {type(e).__name__}: {e}", flush=True)

        if i % 100 == 0:
            PROGRESS.parent.mkdir(parents=True, exist_ok=True)
            PROGRESS.write_text(json.dumps({"done": sorted(done)},
                                           ensure_ascii=False), encoding="utf-8")
            print(f"  ...{i}/{len(todo)}", flush=True)

bm = pd.DataFrame(rows)
out = DATA / "meta" / "board_members.parquet"
bm.to_parquet(out, index=False)
print(f"\n=== board membership intervals: {len(bm)} -> {out} ===")
print(f"unique stocks: {bm['stock_code'].nunique()}")
