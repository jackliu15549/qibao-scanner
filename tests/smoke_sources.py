# -*- coding: utf-8 -*-
"""三数据源 smoke test：连通性 + 真实字段探测，结果落盘 data/meta/source_probe.json"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE_PATH = ROOT / "data" / "meta" / "source_probe.json"

probe = {"timestamp": datetime.now().isoformat(timespec="seconds"), "sources": {}}


def record(name, ok, detail):
    probe["sources"][name] = {"ok": bool(ok), "detail": detail}
    print(f"[{'OK' if ok else 'FAIL'}] {name}: {detail}")


# ---------- zzshare ----------
try:
    from zzshare.client import DataApi

    api = DataApi()
    try:
        # 1) 股票列表（全市场，含 list_status）
        basic = api.stock_basic(exchange="ALL", list_status="L",
                               fields="ts_code,name,exchange,list_status")
        basic_info = {"rows": len(basic), "columns": list(basic.columns)}
        record("zzshare.stock_basic", len(basic) > 0, str(basic_info))

        # 2) 日线（单股单日，全量字段）
        daily = api.daily(ts_code="000001.SZ", trade_date="20251211",
                          fields="all")
        daily_info = {"rows": len(daily), "columns": list(daily.columns)}
        record("zzshare.daily", len(daily) > 0, str(daily_info))

        # 3) 分钟线（5min，单日）
        mins = api.stk_mins(ts_code="000001.SZ", trade_date="20251211",
                            freq="5min")
        mins_info = {"rows": len(mins), "columns": list(mins.columns),
                     "trade_time_sample": str(mins["trade_time"].iloc[0])
                     if len(mins) else None}
        record("zzshare.stk_mins", len(mins) > 0, str(mins_info))

        # 4) 涨停事件（含连板描述字段）——注意：返回 list 不是 DataFrame
        import pandas as pd
        up_raw = api.uplimit_stocks(date1="20251211")
        up = pd.DataFrame(up_raw) if isinstance(up_raw, list) else up_raw
        up_info = {"type": type(up_raw).__name__,
                   "len": len(up_raw) if isinstance(up_raw, list) else len(up)}
        if hasattr(up, "columns"):
            up_info["columns"] = list(up.columns)
            up_info["sample_row"] = up.iloc[0].to_dict()
        record("zzshare.uplimit_stocks", up_info["len"] != 0, str(up_info))

        # 5) 分钟线数据质量核查：5min 全天应 48 根，对比 baostock 同日
        mins48 = api.stk_mins(ts_code="600000.SH", trade_date="20251211",
                              freq="5min")
        record("zzshare.stk_mins_quality_check",
               len(mins48) == 48,
               f"rows={len(mins48)} (期望48), "
               f"首根={mins48['trade_time'].iloc[0] if len(mins48) else None}, "
               f"末根={mins48['trade_time'].iloc[-1] if len(mins48) else None}")

        # 6) 交易日历
        days_raw = api.trade_days(days=10)
        days = pd.DataFrame(days_raw) if not hasattr(days_raw, "columns") else days_raw
        record("zzshare.trade_days", len(days) > 0,
               f"rows={len(days)}, sample={days.iloc[0].to_dict() if len(days) else None}")
    finally:
        api.close()
except Exception as e:
    record("zzshare", False, f"{type(e).__name__}: {e}")

# ---------- baostock ----------
try:
    import baostock as bs

    lg = bs.login()
    try:
        rs = bs.query_history_k_data_plus(
            "sh.600000", "date,code,open,high,low,close,volume,amount,pctChg",
            start_date="2025-12-01", end_date="2025-12-11", frequency="d")
        rows = []
        while (rs.error_code == "0") and rs.next():
            rows.append(rs.get_row_data())
        record("baostock.daily", len(rows) > 0,
               f"rows={len(rows)}, err={rs.error_code}, sample={rows[0] if rows else None}")

        rs5 = bs.query_history_k_data_plus(
            "sh.600000", "date,time,code,open,high,low,close,volume,amount",
            start_date="2025-12-11", end_date="2025-12-11", frequency="5")
        rows5 = []
        while (rs5.error_code == "0") and rs5.next():
            rows5.append(rs5.get_row_data())
        record("baostock.min5", len(rows5) > 0,
               f"rows={len(rows5)}, err={rs5.error_code}, sample={rows5[0] if rows5 else None}")
    finally:
        bs.logout()
except Exception as e:
    record("baostock", False, f"{type(e).__name__}: {e}")

# ---------- akshare ----------
try:
    import akshare as ak

    df = ak.stock_zh_a_hist_em(symbol="000001", period="daily",
                               start_date="20251201", end_date="20251211",
                               adjust="qfq")
    record("akshare.daily", len(df) > 0,
           f"rows={len(df)}, columns={list(df.columns)}")
except Exception as e:
    record("akshare", False, f"{type(e).__name__}: {e}")

# ---------- 落盘 ----------
PROBE_PATH.parent.mkdir(parents=True, exist_ok=True)
PROBE_PATH.write_text(json.dumps(probe, ensure_ascii=False, indent=2),
                      encoding="utf-8")
ok_count = sum(1 for v in probe["sources"].values() if v["ok"])
print(f"\n=== {ok_count}/{len(probe['sources'])} sources OK, probe saved to {PROBE_PATH} ===")
sys.exit(0 if ok_count == len(probe["sources"]) else 1)
