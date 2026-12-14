# -*- coding: utf-8 -*-
"""Phase 2 前置：拉取主板全部股票近五年日线（baostock 主源），落盘 data/daily/ts_code=XXXX.parquet
- baostock：免费无 token，QPS 宽松，单请求可跨五年（不受 zzshare 1500 天限制）
- 字段：date,code,open,high,low,close,preclose,volume,amount,adjustflag,turn,pctChg,tradestatus,isST
- 停牌日tradestatus=0；isST 用于区分涨跌幅限制（主板 10%，ST 5%）
- 断点续传：data/daily/_daily_progress.json
"""
import json
import socket
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import baostock as bs
import pandas as pd

# baostock 无内置请求超时，网络挂起会永久阻塞——全局 socket 超时兜底
socket.setdefaulttimeout(90)

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"
PROGRESS = DAILY / "_daily_progress.json"

END = datetime.now().strftime("%Y-%m-%d")
START = (datetime.now() - timedelta(days=5 * 366)).strftime("%Y-%m-%d")

FIELDS = ("date,code,open,high,low,close,preclose,volume,amount,"
          "adjustflag,turn,pctChg,tradestatus,isST")

stock_df = pd.read_parquet(ROOT / "data" / "meta" / "stock_list.parquet")
codes = stock_df.loc[stock_df["is_main"], "ts_code"].tolist()
# ts_code 600193.SH -> baostock 代码 sh.600193
bs_codes = [("sh." if c.endswith(".SH") else "sz.") + c[:6] for c in codes]
print(f"main board stocks: {len(bs_codes)}, window={START}..{END}")

progress = {"done": []}
if PROGRESS.exists():
    progress = json.loads(PROGRESS.read_text(encoding="utf-8"))
todo = [c for c in bs_codes if c not in progress["done"]]
print(f"todo: {len(todo)}")

lg = bs.login()
try:
    for i, code in enumerate(todo, 1):
        rows = None
        for attempt in (1, 2):  # 超时/失败重试一次
            try:
                rs = bs.query_history_k_data_plus(
                    code, FIELDS, start_date=START, end_date=END,
                    frequency="d", adjustflag="3")  #不复权（价格口径与涨停判定一致）
                rows = []
                while (rs.error_code == "0") and rs.next():
                    rows.append(rs.get_row_data())
                break
            except Exception as e:
                print(f"  attempt {code} FAIL#{attempt}: {type(e).__name__}: {e}",
                      flush=True)
                time.sleep(3)
        if rows is not None:
            df = pd.DataFrame(rows, columns=FIELDS.split(","))
            out = DAILY / f"ts_code={code}.parquet"
            df.to_parquet(out, index=False)
            progress["done"].append(code)
        else:
            print(f"  GIVEUP {code}: 两次尝试均失败，留待下次重跑", flush=True)
        if i % 100 == 0:
            PROGRESS.write_text(json.dumps(progress, ensure_ascii=False),
                                encoding="utf-8")
            print(f"  ...{i}/{len(todo)} done", flush=True)
        time.sleep(0.3)  # baostock QPS 宽松，0.3s 足够稳
finally:
    bs.logout()

PROGRESS.write_text(json.dumps(progress, ensure_ascii=False), encoding="utf-8")
files = list(DAILY.glob("ts_code=*.parquet"))
total_rows = 0
for f in files[:50]:
    total_rows += len(pd.read_parquet(f))
print(f"\n=== saved {len(files)} stock files (sampled rows/50 files={total_rows}) ===")
