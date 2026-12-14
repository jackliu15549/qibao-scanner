# -*- coding: utf-8 -*-
"""Phase 1b：拉取近五年逐交易日涨停事件（uplimit_stocks），落盘 data/events/uplimit_events.parquet
- 逐交易日调用，2 秒限速，预计 40 分钟级
- 断点续传：已拉日期记录在 data/events/_uplimit_progress.json
- 失败日期记入 trash，不中断整体流程
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from zz_client import ZzClient, DATA

EVENTS = DATA / "events"
PROGRESS = EVENTS / "_uplimit_progress.json"
OUT = EVENTS / "uplimit_events.parquet"
TRASH = DATA / "trash" / "uplimit_failed_dates.json"

# 回测窗口：近五年
END = datetime.now().strftime("%Y%m%d")
START = (datetime.now() - timedelta(days=5 * 366)).strftime("%Y%m%d")

progress = {"done": [], "failed": []}
if PROGRESS.exists():
    progress = json.loads(PROGRESS.read_text(encoding="utf-8"))

frames = []
fail_dates = []

with ZzClient() as z:
    days = z.call("trade_days", day_start=START, day_end=END)
    day_list = days["trade_date"].tolist() if hasattr(days, "columns") else days
    todo = [d for d in day_list if d not in progress["done"]]
    print(f"window={START}..{END}, total_days={len(day_list)}, todo={len(todo)}")

    for i, d in enumerate(todo, 1):
        try:
            raw = z.call("uplimit_stocks", date1=d)
            df = pd.DataFrame(raw) if isinstance(raw, list) else raw
            if len(df) > 0:
                frames.append(df)
            progress["done"].append(d)
        except Exception as e:
            fail_dates.append({"date": d, "error": f"{type(e).__name__}: {e}"})
            progress["failed"].append(d)
            print(f"  FAIL {d}: {e}", flush=True)

        if i % 50 == 0:
            PROGRESS.write_text(json.dumps(progress, ensure_ascii=False),
                                encoding="utf-8")
            print(f"  ...{i}/{len(todo)} done, events so far={sum(len(f) for f in frames)}",
                  flush=True)

if frames:
    all_events = pd.concat(frames, ignore_index=True)
    all_events.to_parquet(OUT, index=False)
    print(f"\n=== saved {len(all_events)} events -> {OUT} ===")
    print(all_events["date1"].str[:4].value_counts().sort_index().to_string())
else:
    print("\n=== no events fetched ===")

if fail_dates:
    TRASH.parent.mkdir(parents=True, exist_ok=True)
    existing = json.loads(TRASH.read_text(encoding="utf-8")) if TRASH.exists() else []
    existing.extend(fail_dates)
    TRASH.write_text(json.dumps(existing, ensure_ascii=False, indent=1),
                     encoding="utf-8")
    print(f"failed dates saved -> {TRASH}")

PROGRESS.write_text(json.dumps(progress, ensure_ascii=False), encoding="utf-8")
